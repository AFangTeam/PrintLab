"""Stage derived versions in the same project. Publish complete immutable folders under its lock."""
from __future__ import annotations

import shutil
import tempfile
import uuid
import datetime as dt
from pathlib import Path

from . import core, ingest, timeline


def source(project, revision):
    if not timeline.REVISION.fullmatch(str(revision)):
        raise core.WorkflowError('Choose a vNNN model revision first.')
    for category in timeline.CATEGORIES:
        core.safe_path(project, f'{category}/{revision}', require_file=False)
    manifest = core.read_json(core.safe_path(project, f'Exports/{revision}/build.json'))
    if (not isinstance(manifest, dict) or manifest.get('revision') != revision or manifest.get('verified') is not True
            or not isinstance(manifest.get('checks'), dict) or not manifest['checks'] or any(v is not True for v in manifest['checks'].values())):
        raise core.WorkflowError('A verified build of the selected revision is required.')
    core.validate_build_lineage(project, revision, manifest)
    for rel in (f'Exports/{revision}/model.glb', f'Exports/{revision}/model.stl', f'Preview/{revision}/cover.png'):
        if rel not in manifest['artifacts'] or not core.safe_path(project, rel).stat().st_size:
            raise core.WorkflowError('Model and cover must be bound to the same verified build.')
    return manifest


def _stage(root, project, parent, manifest, kind, note):
    revision = timeline.next_revision(project)
    for category in timeline.CATEGORIES:
        (root/category/revision).mkdir(parents=True)
    design = root/'Design'/revision/'lineage.json'
    dependencies = core.revision_files(project, parent)
    core.write_json(design, dict(source_revision=parent, source_hashes=dependencies, note=note))
    build = {k: manifest[k] for k in ('dimensions_mm', 'volume_mm3', 'units', 'tools',
             'target_build_envelope', 'checks', 'verification_limits', 'model_up', 'color_design') if k in manifest}
    build.update(engine='derived', revision=revision, revision_kind=kind, note=note,
                 source_revision=parent, geometry_revision=manifest.get('geometry_revision', parent),
                 verified=True, preview_required=True, source_sha256={design.relative_to(root).as_posix(): core.digest(design)})
    if kind == 'reprint':
        # Ingest also writes a geometry-only 3MF as a convenience. Its verified
        # manufacturing input is the STL. Never discard an assigned multipart input.
        if manifest.get('engine') == 'derived':
            build['requires_input_3mf'] = bool(manifest.get('requires_input_3mf') or manifest.get('color_design'))
        else:
            build['requires_input_3mf'] = any(
                f.lower().endswith('.3mf') and not (manifest.get('engine') == 'ingest'
                                                    and f == f'Exports/{parent}/model.3mf')
                for f in manifest['artifacts'])
    for rel in manifest['artifacts']:
        category, _, name = rel.split('/', 2)
        if kind == 'color' and (category != 'Exports' or name not in ('model.stl', 'model.step', 'model.stp')):
            continue
        dest = core.safe_path(root, f'{category}/{revision}/{name}', require_file=False)
        if category not in ('Exports', 'Preview') or not dest.is_relative_to(root/category/revision):
            raise core.WorkflowError('Artifact crosses its revision boundary.')
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(core.safe_path(project, rel), dest)
        if core.digest(dest) != manifest['artifacts'][rel]:
            raise core.WorkflowError('Source changed while copying the selected model.')
    return build


def _seal(root, project, build):
    revision, parent = build['revision'], build['source_revision']
    lineage = core.read_json(root/'Design'/revision/'lineage.json')
    if core.revision_files(project, parent) != lineage['source_hashes']:
        raise core.WorkflowError('The source changed while preparing the new version. Reread the project.')
    build['artifacts'] = {f.relative_to(root).as_posix(): core.digest(f)
                          for category in ('Exports', 'Preview')
                          for f in sorted((root/category/revision).rglob('*')) if f.is_file()}
    build['built_at'] = core.now()
    core.write_json(root/'Exports'/revision/'build.json', build)
    core.validate_build_lineage(root, revision, build)
    ingest.require_preview(root, revision)


def _publish(root, project, build, metadata, job=None):
    """Move only new folders. Roll back our own directories on a failed final write."""
    revision = build['revision']
    destinations = [f'{category}/{revision}' for category in timeline.CATEGORIES]
    if job:
        destinations.append(f"Print/{job['id']}")
    book_path = core.safe_path(project, 'Review/colors.json', require_file=False)
    original = core.read_json(book_path)
    book = None
    if color := build.get('color_design'):
        digest = core.digest(root/'Exports'/revision/'model.glb')
        binding = f'{revision}-{digest}'
        book = core.read_json(book_path, {'schema': 1, 'versions': {}})
        if book.get('schema') != 1 or binding in book['versions']:
            raise core.WorkflowError('Conflicting color record. Inspect the project before publishing.')
        parts = [{'id': r['id'], 'name': r['name']} for r in color['parts']]
        assignments = {r['id']: r['swatch'] for r in color['parts']}
        # Rendering is a design suggestion. Only an explicit workbench selection records the choice.
        confirmed = dict(assignments=assignments, at=build['built_at'], model_sha256=digest) if job else None
        book['versions'][binding] = dict(revision=revision, parts=parts, assignments=assignments,
            confirmed=confirmed, proposals=[], history=[dict(action='select' if job else 'render',
            actor='studio' if job else 'agent', at=build['built_at'], note=build['note'])])
        if job:
            book['last'] = binding
    installed = []
    saved_book = False
    try:
        for rel in destinations:
            dest = core.safe_path(project, rel, require_file=False)
            if dest.exists():
                raise core.WorkflowError('A revision or job already occupies this path.')
            dest.parent.mkdir(parents=True, exist_ok=True)
            (root/rel).rename(dest)
            installed.append(rel)
        if book is not None:
            core.write_json(book_path, book)
            saved_book = True
        core.write_json(project/'project.json', metadata)
    except Exception:
        if saved_book:
            if original is None:
                book_path.unlink()
            else:
                core.write_json(book_path, original)
        for rel in reversed(installed):
            (project/rel).rename(root/rel)
        raise


def _safe_to_select(project, metadata):
    from . import bambuddy, project_delete
    if metadata.get('status') == 'archived' or metadata.get('status') in bambuddy.ACTIVE_JOB_STATES:
        raise core.WorkflowError('项目已归档、正在打印或结果待核对，暂时不能换版。')
    if any(j.get('receipt_conflict') for j in timeline.jobs(project)):
        raise core.WorkflowError('存在与作业不匹配的回执，请核对后再换版。')
    try:
        states = project_delete._job_states(project)
        project_delete._workbench_files(metadata['id'], states)
    except core.WorkflowError as exc:
        raise core.WorkflowError('存在活动任务或发送结果待核对，请先完成对账。') from exc
    if 'slicing' in states.values():
        raise core.WorkflowError('已有切片进行中，请结束后再选择。')


def prepare(pid, revision, *, expected_current, expected_job_id, build_sha256, request_id):
    """Explicit selection creates a fresh current revision + unsliced J. Never reuse authorization."""
    project = core.project_path(pid)
    with core.project_write_lock(project), core.lock('workbench-start'), core.lock('studio-bridge'), core.lock('printer'):
        metadata = core.read_json(project/'project.json')
        request = dict(id=request_id, source_revision=revision, expected_current=expected_current,
                       expected_job_id=expected_job_id, build_sha256=build_sha256)
        for existing in timeline.jobs(project):
            previous = existing.get('preparation') or {}
            if previous.get('id') == request_id:
                if previous != request:
                    raise core.WorkflowError('此请求编号已用于其他版本。')
                return _result(existing)
        if metadata.get('current_revision') != expected_current or revision == expected_current:
            raise core.WorkflowError('当前版本已变化，请刷新后重新选择。')
        current = core.current_attempt(project, metadata)
        if (current or {}).get('id') != expected_job_id:
            raise core.WorkflowError('当前任务已变化，请刷新后核对。')
        _safe_to_select(project, metadata)
        manifest = source(project, revision)
        if core.digest(project/'Exports'/revision/'build.json') != build_sha256:
            raise core.WorkflowError('选定版本已有变化，请先重新查看模型。')
        if (manifest.get('color_design') or {}).get('reference_only'):
            raise core.WorkflowError('参考配色需要先按真实库存重新生成。')
        with tempfile.TemporaryDirectory(dir=project, prefix='.preparing-') as temp:
            root = Path(temp)
            build = _stage(root, project, revision, manifest, 'reprint', f'从 {revision} 重新准备打印')
            _seal(root, project, build)
            new = build['revision']
            jid = 'J' + dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]
            job = dict(project_id=metadata['id'], id=jid, revision=new, state='awaiting_slice',
                       preparation=request, created_at=build['built_at'], mapping={}, trial_only=True,
                       source_hashes=core.revision_files(root, new), configuration_issues=[
                           '需重新核对设备、耗材、打印板和切片预览。尚未授权打印。'])
            core.write_json(root/'Print'/jid/'job.json', job)
            metadata.update(current_revision=new, current_job_id=jid, status='awaiting_slice', updated_at=core.now())
            _publish(root, project, build, metadata, job)
            return _result(job)


def _result(job):
    return dict(project_id=job['project_id'], revision=job['revision'], job_id=job['id'],
                state=job['state'], print_authorized=False, submitted=False)
