"""Agent-facing workflow from stock and real solids to immutable model revisions."""
from __future__ import annotations

from pathlib import Path
import tempfile

from . import color_geometry, colors, core, ingest, revisions, timeline


def _parts(project, state, build, split):
    folder = project/'Exports'/state['revision']
    return color_geometry.parts(folder/'model.glb', folder/'model.stl', build,
                                up=build.get('model_up', state['up']), split=split)


def _palette():
    # Stock is the default. Offline charts remain explicitly non-printable references.
    palette = colors.palette()
    stock = [s for s in palette if s['source'] == 'stock' and s.get('material')]
    return stock or [s for s in palette if s['source'] in ('reference', 'chart')]


def _token(state, build, split):
    return colors._hash([state['token'], build, split])


def inspect(pid, revision=None, split=False):
    project = core.project_path(pid)
    state, *_ = colors._state(project, revision)
    build = revisions.source(project, state['revision'])
    solids = _parts(project, state, build, split)
    swatches = _palette()
    return dict(project_id=pid, revision=state['revision'], model_sha256=state['model_sha256'],
                token=_token(state, build, split), split=split, parts=[part for part, _ in solids],
                palette=swatches, reference_only=not any(s['source'] == 'stock' for s in swatches),
                print_authorized=False)


def _assign(solids, assignments, names, palette):
    parts = [p for p, _ in solids]
    keys = {p['id'] for p in parts}
    if set(assignments) != keys or not set(names) <= keys:
        raise core.WorkflowError('每个独立实体必须使用对应的部件 ID。单个实体不支持局部涂色，请先由 Agent 准备独立的 CAD 几何。')
    lookup = {item['id']: item for item in palette}
    if any(value not in lookup for value in assignments.values()):
        raise core.WorkflowError('库存或色卡已变化，请重新读取可用耗材 ID。')
    paint = colors._paint(parts, {}, assignments, palette)
    rows, filaments = [], {}
    for i, part in enumerate(parts, 1):
        key = part['id']
        swatch = paint[key]
        label = colors._label(names.get(key, part['name']), 120)
        if label == 'world' or any(ord(c) < 32 for c in label) or any(row['name'] == label for row in rows):
            raise core.WorkflowError('Use unique printable part names before rendering.')
        fid = filaments.setdefault(swatch['id'], len(filaments)+1)
        rows.append(dict(source_part=key, name=label, object_id=i, filament_id=fid, swatch=swatch))
    return rows


def render(pid, *, token, name, assignments, revision=None, names=None, split=False, note=''):
    """Only a fully rendered model enters the timeline. No change to the current print target."""
    name = colors._label(name, 40)
    note = colors._label(note, 240) if note else name
    project = core.project_path(pid)
    palette = _palette()
    with core.project_write_lock(project):
        metadata = core.read_json(project/'project.json')
        state, *_ = colors._state(project, revision)
        parent = state['revision']
        manifest = revisions.source(project, parent)
        if _token(state, manifest, split) != token:
            raise colors.Conflict('配色、部件或模型已有更新，请重新查看后再操作。')
        solids = _parts(project, state, manifest, split)
        rows = _assign(solids, assignments, names or {}, palette)
        reference = any(row['swatch']['source'] != 'stock' for row in rows)
        key = colors._hash([parent, state['model_sha256'], name, note, rows])
        for existing in timeline.revisions(project):
            earlier = timeline._read(project, f'Exports/{existing}/build.json')
            if earlier.get('revision_kind') == 'color' and earlier.get('color_design', {}).get('render_key') == key:
                return _result(metadata, revisions.source(project, existing))
        with tempfile.TemporaryDirectory(dir=project, prefix='.rendering-') as temp:
            root = Path(temp)
            build = revisions._stage(root, project, parent, manifest, 'color', note)
            new = build['revision']
            out = root/'Exports'/new
            preview = root/'Preview'/new
            color_geometry.export_glb(out/'model.glb', solids, rows)
            build.update(model_up='y', units={**build.get('units', {}), 'glb': 'm', 'stl': 'mm'})
            # Check the exported scene again, not merely the source or a swatch list.
            readback = color_geometry.parts(out/'model.glb', out/'model.stl', build)
            if [p['name'] for p, _ in readback] != [row['name'] for row in rows]:
                raise core.WorkflowError('Exported part order or names changed.')
            for (_, source), (_, exported) in zip(solids, readback):
                color_geometry._match(source, [exported])
            if not reference:
                color_geometry.export_input(out/'parts.3mf', solids, rows)
            ingest._render(out, preview, keep_materials=True)
            build['color_design'] = dict(name=name, render_key=key, parts=rows, reference_only=reference,
                                         source_model_sha256=state['model_sha256'],
                                         input_3mf=None if reference else 'parts.3mf')
            revisions._seal(root, project, build)
            # Printer reconciliation can update project.json while Blender runs.
            # Hold its lock only for publication and merge into the latest metadata.
            with core.lock('printer'):
                metadata = core.read_json(project/'project.json')
                metadata['updated_at'] = core.now()
                revisions._publish(root, project, build, metadata)
            return _result(metadata, build)


def _result(metadata, build):
    pid, rev = metadata['id'], build['revision']
    return dict(project_id=pid, revision=rev, current_revision=metadata.get('current_revision'),
                geometry_revision=build['geometry_revision'], source_revision=build['source_revision'],
                model_url=core.file_url(pid, f'Exports/{rev}/model.glb'),
                cover_url=core.file_url(pid, f'Preview/{rev}/cover.png'), studio_path=f'#/projects/{pid}/{rev}',
                parts=build['color_design']['parts'], reference_only=build['color_design']['reference_only'],
                print_authorized=False)
