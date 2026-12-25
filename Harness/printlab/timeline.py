"""Read the existing revision folders. Browsing never selects a print target."""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
import math
import re

from . import core

REVISION = re.compile(r'v[0-9]{3,}')
CATEGORIES = ('Design', 'Exports', 'Preview')


def revisions(project, categories=CATEGORIES):
    names = set()
    for category in categories:
        root = core.safe_path(project, category, require_file=False)
        if root.is_dir():
            names.update(f.name for f in root.iterdir()
                         if REVISION.fullmatch(f.name) and not f.is_symlink() and f.is_dir())
    return names


def next_revision(project):
    numbers = []
    for category in (*CATEGORIES, 'Review'):
        root = core.safe_path(project, category, require_file=False)
        if root.is_dir():
            numbers.extend(int(f.name[1:]) for f in root.iterdir() if REVISION.fullmatch(f.name))
    # Do not recycle an ID left behind in a job or in the color decision log.
    book = _read(project, 'Review/colors.json').get('versions')
    if isinstance(book, dict):
        for key in book:
            revision = key.split('-', 1)[0]
            if REVISION.fullmatch(revision):
                numbers.append(int(revision[1:]))
    for job in jobs(project, include_receipts=False):
        numbers.append(int(job['revision'][1:]))
    current = core.read_json(project/'project.json', {}).get('current_revision')
    if isinstance(current, str) and REVISION.fullmatch(current):
        numbers.append(int(current[1:]))
    return f'v{max(numbers, default=0)+1:03d}'


def _read(project, relative):
    try:
        value = core.read_json(core.safe_path(project, relative, require_file=False), {})
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def receipt_matches(job, receipt):
    return bool(receipt and receipt.get('job_id') == job.get('id') and
                all(receipt.get(k, job.get(k)) == job.get(k)
                    for k in ('project_id', 'revision', 'artifact_sha256')))


@lru_cache(maxsize=512)
def _display_hash(file, inode, size, modified, changed):
    # Only used for read-only presentation. Safety gates always hash actual bytes again.
    return core.digest(file)


def _matches(file, expected):
    info = file.stat()
    return _display_hash(file, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) == expected


def artifact_matches(project, job, *, display=False):
    try:
        directory = core.safe_path(project, f"Print/{job['id']}", require_file=False)
        file = core.safe_path(directory, job['artifact'])
        expected = job['artifact_sha256']
        return _matches(file, expected) if display else core.digest(file) == expected
    except (KeyError, TypeError, OSError, ValueError):
        return False


def jobs(project, *, include_receipts=True):
    """Never join an unbound legacy job, foreign receipt or redirected directory."""
    pid = project.name.split('-', 1)[0]
    rows = []
    for file in (project/'Print').glob('J*/job.json'):
        jid = file.parent.name
        if not re.fullmatch(r'J[\w-]+', jid):
            continue
        job = _read(project, f'Print/{jid}/job.json')
        if (job.get('id') != jid or job.get('project_id') != pid
                or not REVISION.fullmatch(str(job.get('revision')))):
            continue
        if not include_receipts:
            rows.append(job)
            continue
        receipt = _read(project, f'Print/{jid}/dispatch.json')
        bound = receipt_matches(job, receipt)
        job['receipt_conflict'] = not bound and (file.parent/'dispatch.json').exists()
        job['has_dispatch_receipt'] = bound
        job['receipt_state'] = receipt.get('state') if bound else None
        job['receipt_unresolved'] = False
        if bound and job['receipt_state'] in ('unknown', 'dispatch_unknown'):
            try:
                job['receipt_unresolved'] = not core.has_terminal_observation(file.parent, receipt)
            except (ValueError, AttributeError, OSError):
                job['receipt_unresolved'] = True
        rows.append(job)
    return sorted(rows, key=lambda j: (str(j.get('created_at') or ''), j['id']), reverse=True)


def _reviews(project, revision, attempts):
    records = []
    by_id = {j['id']: j for j in attempts}
    for file in (project/'Review'/revision).glob('physical-*.json'):
        record = _read(project, file.relative_to(project).as_posix())
        job = by_id.get(record.get('job_id')) if isinstance(record.get('job_id'), str) else None
        if (not job or job.get('receipt_conflict') or job.get('receipt_unresolved')
                or record.get('project_id') != job['project_id'] or record.get('revision') != revision
                or record.get('outcome') not in ('passed', 'failed', 'needs_changes')
                or not job.get('artifact_sha256') or record.get('artifact_sha256') != job['artifact_sha256']
                or not re.fullmatch(r'Review/[0-9]{8}-[0-9]{6}-[a-f0-9]+\.md', str(record.get('note_path')))):
            continue
        try:
            path = core.safe_path(project, record['note_path'])
            if core.digest(path) != record.get('note_sha256') or not artifact_matches(project, job, display=True):
                continue
            model = f'Exports/{revision}/model.glb'
            expected = job.get('source_hashes', {}).get(model)
            if (record.get('model_sha256') != expected
                    or (expected and not _matches(core.safe_path(project, model), expected))):
                continue
            records.append({**record, 'text': path.read_text(encoding='utf-8')[:50000]})
        except (OSError, ValueError):
            continue
    return sorted(records, key=lambda r: str(r.get('at', '')), reverse=True)


def _date(value):
    try:
        parsed = dt.datetime.fromisoformat(value)
        if parsed.tzinfo:
            return parsed.astimezone(dt.timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _asset(project, pid, rel, hashes):
    try:
        file = core.safe_path(project, rel)
        if file.stat().st_size and (rel not in hashes or _matches(file, hashes[rel])):
            return core.file_url(pid, rel)
    except (core.WorkflowError, OSError):
        return None


def _row(project, data, revision, attempts, *, catalogue=False):
    pid = data['id']
    manifest = _read(project, f'Exports/{revision}/build.json')
    conflict = manifest.get('revision', revision) != revision
    if conflict:
        manifest = {}
    current = revision == data.get('current_revision')
    attempt = core.current_attempt(project, data, attempts) if current else next(iter(attempts), None)
    reviews = [] if catalogue else _reviews(project, revision, attempts)
    review = next((r for r in reviews if attempt and r['job_id'] == attempt['id']), None)
    model = f'Exports/{revision}/model.glb'
    cover = f'Preview/{revision}/cover.png'
    hashes = manifest.get('artifacts')
    hashes = hashes if isinstance(hashes, dict) else {}
    model_url = None if conflict else _asset(project, pid, model, hashes)
    cover_url = None if conflict else _asset(project, pid, cover, hashes)
    checks = manifest.get('checks')
    verified = bool(manifest.get('verified') is True and isinstance(checks, dict) and checks
                    and all(v is True for v in checks.values()) and model_url and cover_url)
    if review:
        status = 'accepted' if review['outcome'] == 'passed' else 'needs_changes'
    elif attempt:
        status = attempt.get('state') or 'unknown'
        if attempt.get('receipt_unresolved'):
            status = 'dispatch_unknown'
        elif not current and status == 'approved':
            status = 'approval_stale'
    elif not model_url or not cover_url:
        status = 'missing_preview'
    elif not verified:
        status = 'unverified'
    else:
        status = 'awaiting_review'
    color = manifest.get('color_design')
    color = color if isinstance(color, dict) else {}
    parts = color.get('parts', [])
    if color and (not isinstance(parts, list) or not parts or any(
            not isinstance(part, dict) or not isinstance(part.get('swatch'), dict)
            or not isinstance(part.get('name'), str) or not isinstance(part.get('id'), str)
            for part in parts)):
        parts = []
        verified = False
        status = 'unverified'
    label = manifest.get('note') or manifest.get('summary') or ''
    kind = manifest.get('revision_kind', 'geometry')
    return {
        'revision': revision, 'kind': kind, 'is_current': current,
        'source_revision': manifest.get('source_revision'),
        'geometry_revision': manifest.get('geometry_revision', revision),
        'built_at': _date(manifest.get('built_at')), 'summary': str(label)[:240],
        'dimensions_mm': manifest.get('dimensions_mm'), 'model_url': model_url,
        'cover_url': cover_url, 'up': manifest.get('model_up', data.get('model_up', 'y')),
        'status': status, 'verified': verified, 'attempt_id': attempt['id'] if attempt else None,
        'job_ids': [job['id'] for job in attempts], 'physical_review': review, 'reviews': reviews,
        'color_name': color.get('name'), 'parts': parts,
        'reference_only': bool(color.get('reference_only')),
        'can_prepare': bool(not current and verified and model_url and cover_url
                            and data.get('status') != 'archived' and not color.get('reference_only')
                            and hashes.get(cover) and hashes.get(model)
                            and hashes.get(f'Exports/{revision}/model.stl')),
        'build_sha256': core.digest(core.safe_path(project, f'Exports/{revision}/build.json')) if manifest and not catalogue else None,
    }


def _dimension_summary(before, after):
    def valid(values):
        return (isinstance(values, list) and len(values) == 3 and
                all(type(n) in (float, int) and math.isfinite(n) for n in values))
    if not valid(before) or not valid(after):
        return '调整模型尺寸'
    changes = [f'{axis} {old:g}→{new:g}' for axis, old, new in zip('宽深高', before, after)
               if round(old, 2) != round(new, 2)]
    return ' · '.join(changes) + ' mm' if changes else '调整模型尺寸'


def timeline(project, data, prints, *, catalogue=False):
    grouped = {}
    for job in prints:
        grouped.setdefault(job['revision'], []).append(job)
    versions = revisions(project, ("Exports", "Preview") if catalogue else CATEGORIES) | set(grouped)
    current = data.get('current_revision')
    if isinstance(current, str) and REVISION.fullmatch(current):
        versions.add(current)
    rows = [_row(project, data, rev, grouped.get(rev, []), catalogue=catalogue) for rev in versions]
    rows.sort(key=lambda row: int(row['revision'][1:]))
    # Timestamped revisions follow real build order, including backfilled imports.
    # Undated legacy entries keep their numeric position, never an invented time.
    dated = iter(sorted((r for r in rows if r['built_at']), key=lambda r: r['built_at']))
    rows = [next(dated) if row['built_at'] else row for row in rows]
    previous = None
    for row in rows:
        if not row['summary']:
            dims = row['dimensions_mm']
            if row['color_name']:
                row['summary'] = row['color_name']
            elif previous and dims and previous['dimensions_mm'] and previous['dimensions_mm'] != dims:
                row['summary'] = _dimension_summary(previous['dimensions_mm'], dims)
            elif not previous and row['model_url']:
                row['summary'] = '初版模型'
            else:
                row['summary'] = '未记录改动摘要'
        previous = row
    return rows
