"""Read-only part, filament and live spool checks for a selected color revision."""
from __future__ import annotations

import json
import zipfile
import xml.etree.ElementTree as ET

from . import colors, core, materials, three_mf


def _settings(archive, object_ids=None):
    """Use explicit object/part names and extruders, never order or the set of colors."""
    path = 'Metadata/model_settings.config'
    if archive.namelist().count(path) != 1 or archive.getinfo(path).file_size > 16*1024*1024:
        raise core.WorkflowError('缺失唯一的部件耗材配置。')
    root = three_mf._xml(archive.read(path))
    result = {}
    for obj in root.findall('object'):
        if len(obj.findall('part')) > 1:
            raise core.WorkflowError('多子件对象需要单独的制造核验。')
        values = {}
        for entry in [obj, *obj.findall('part')]:
            local = {}
            for m in entry.findall('metadata'):
                key = m.get('key')
                if key in ('name', 'extruder'):
                    if key in local:
                        raise core.WorkflowError('部件的名称或耗材映射重复。')
                    local[key] = m.get('value')
            if entry is not obj and 'name' in values:
                local.pop('name', None)
            values.update(local)
        name = values.get('name')
        if not name or name in result or not (values.get('extruder') or '').isdigit():
            raise core.WorkflowError('部件缺少唯一名称或明确的耗材序号。')
        if object_ids is not None and str(object_ids.get(name)) != obj.get('id'):
            raise core.WorkflowError('无法确认部件名称与原始对象编号的对应关系。')
        result[name] = int(values['extruder'])
    if not result or any(x < 1 for x in result.values()):
        raise core.WorkflowError('部件耗材关系不明确。')
    return result


def compare(archive, expected, settings, ids=None, object_ids=None):
    """Return a separate part-level verdict. Missing evidence can never match."""
    try:
        actual = _settings(archive, object_ids)
        if set(actual) != set(expected):
            return 'unknown'
        table = settings.get('filament_colour')
        if not isinstance(table, list) or not all(1 <= fid <= len(table) for fid in actual.values()):
            return 'unknown'
        for name, fid in actual.items():
            value = table[fid-1].lstrip('#').upper()
            if len(value) == 8 and value.endswith('FF'):
                value = value[:6]
            if '#' + value != expected[name].upper() or (ids and ids[name] != fid):
                return 'mismatch'
        return 'match'
    except (ValueError, KeyError, AttributeError, TypeError, ET.ParseError, zipfile.BadZipFile):
        return 'unknown'


def require_input(project, revision, manifest, relative, count):
    color = manifest.get('color_design')
    if not color:
        if manifest.get('requires_input_3mf') and relative is None:
            raise core.WorkflowError('源版本含受控 3MF，请显式核对新版的 --input-3mf，不能自动降为 STL。')
        return
    if (color.get('reference_only') or color.get('input_3mf') != 'parts.3mf'
            or str(relative) != f'Exports/{revision}/parts.3mf'):
        raise core.WorkflowError('配色版必须使用本版受控 parts.3mf 和真实库存，不能退回无色 STL。')
    if core.read_json(project/'project.json')['current_revision'] != revision:
        raise core.WorkflowError('请先在模型历史中明确选择此版准备打印。')
    rows = color['parts']
    bound = {str(r['object_id']): r['filament_id'] for r in rows}
    path = core.safe_path(project, str(relative))
    if (core.digest(path) != manifest['artifacts'].get(str(relative))
            or three_mf.inspect(path, count)['object_filament_assignments'] != bound):
        raise core.WorkflowError('受控输入与已选版本的部件映射不符。')
    with zipfile.ZipFile(path) as archive:
        by_name = {r['name']: r['object_id'] for r in rows}
        if _settings(archive, by_name) != {r['name']: r['filament_id'] for r in rows}:
            raise core.WorkflowError('受控输入的部件名称或耗材序号不符。')
    state = colors.get(project.name.split('-', 1)[0], with_palette=False)
    confirmed = state.get('confirmed') or {}
    if (confirmed.get('model_sha256') != state.get('model_sha256')
            or confirmed.get('assignments') != {r['id']: r['swatch'] for r in rows}):
        raise core.WorkflowError('确认配色已变更，请从对应模型版本重新准备。')


def _require_settings(archive, config, rows):
    expected = {r['name']: r['swatch']['hex'] for r in rows}
    ids = {r['name']: r['filament_id'] for r in rows}
    objects = {r['name']: r['object_id'] for r in rows}
    if compare(archive, expected, config, ids, objects) != 'match':
        raise core.WorkflowError('逐件配色与模型不符或缺乏证据，不能只凭颜色集合放行。')
    for row in rows:
        family = config['filament_type'][row['filament_id']-1]
        if family.upper() != row['swatch']['material'].upper():
            raise core.WorkflowError('耗材类型与部件库存记录不一致。')


def require_editable(path, manifest):
    if not manifest.get('color_design'):
        return
    try:
        with zipfile.ZipFile(path) as archive:
            if len(set(archive.namelist())) != len(archive.namelist()):
                raise core.WorkflowError('可编辑工程存在重名文件。')
            settings = json.loads(archive.read('Metadata/project_settings.config'))
            _require_settings(archive, settings, manifest['color_design']['parts'])
    except core.WorkflowError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, zipfile.BadZipFile) as exc:
        raise core.WorkflowError('无法证明可编辑工程中的逐件用料。') from exc


def require_output(artifact, manifest, plate):
    color = manifest.get('color_design')
    if not color:
        return
    from . import color_check
    rows = color['parts']
    expected = {r['name']: r['swatch']['hex'] for r in rows}
    ids = {r['name']: r['filament_id'] for r in rows}
    three_mf.validate_slice_output(artifact, {'object_filament_assignments': ids}, plate)
    try:
        with zipfile.ZipFile(artifact) as archive:
            selected, config, multiple = color_check._metadata(archive, plate)
            used, _ = color_check._used_colors(selected, config)
            if multiple or set(used) != set(expected.values()):
                raise core.WorkflowError('本盘模型用料与所选版本不符，或分盘证据不足。')
            _require_settings(archive, config, rows)
    except core.WorkflowError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, ET.ParseError, zipfile.BadZipFile) as exc:
        raise core.WorkflowError('无法证明切片的部件与耗材对应关系。') from exc


def validate_ready(project, directory, job, manifest):
    """Recheck the preview, immutable input and slice at fingerprint/approval time."""
    if manifest.get('revision_kind') not in ('color', 'reprint'):
        return
    from . import ingest
    revision = job['revision']
    core.validate_build_lineage(project, revision, manifest)
    ingest.require_preview(project, revision)
    if not manifest.get('color_design'):
        if manifest.get('requires_input_3mf'):
            selected = job.get('slice_input') or {}
            relative = str(selected.get('source') or '')
            expected = manifest['artifacts'].get(relative)
            if (not expected or not relative.startswith(f'Exports/{revision}/') or not relative.lower().endswith('.3mf')
                    or selected.get('sha256') != expected
                    or job.get('input_hashes', {}).get('Input/model.3mf') != expected):
                raise core.WorkflowError('核验失败，切片未绑定所选版本的受控 3MF。')
            inspection = three_mf.inspect(core.safe_path(project, relative), len(job['sliced_filament_types']))
            three_mf.validate_slice_output(core.safe_path(directory, job['artifact']), inspection, job['plate'])
        return
    relative = f'Exports/{revision}/parts.3mf'
    expected = manifest['artifacts'].get(relative)
    if (not expected or job.get('slice_input', {}).get('source') != relative
            or job.get('input_hashes', {}).get('Input/model.3mf') != expected
            or job.get('slice_input', {}).get('sha256') != expected):
        raise core.WorkflowError('切片输入未绑定所选版本的受控多部件文件。')
    require_input(project, revision, manifest, relative, len(job['sliced_filament_types']))
    require_output(core.safe_path(directory, job['artifact']), manifest, job['plate'])


def require_loaded(project, job, status, client):
    """A matching RGB is insufficient. Bind the original inventory ID to a fresh live slot."""
    manifest = core.read_json(project/'Exports'/job['revision']/'build.json', {})
    color = manifest.get('color_design')
    if not color:
        return
    spools = client.get('inventory/spools')
    slots = materials.slot_overview(status, client.get('inventory/assignments'), spools,
                                    observed_at=core.now(), printer_model=job.get('sliced_printer_model'))
    lookup = {row['id']: colors._swatch(row, 'stock') for row in spools
              if materials.quantity(row)['estimated_remaining_weight'] != 0}
    if len({row['id'] for row in spools}) != len(spools):
        raise core.WorkflowError('库存中有重复卷号，请核对后再准备打印。')
    mapping = job['mapping']
    routes = mapping['ams_mapping']
    indexed = dict(zip(mapping.get('project_filament_ids', range(1, len(routes)+1)), routes))
    loaded = {slot['diagnostics']['ams_id']*4 + slot['diagnostics']['tray_id']: slot['spool_id']
              for module in slots['modules'] for slot in module['slots']
              if slot['fresh'] and slot['assignment_matches'] and slot['state'] == 'loaded'}
    for row in color['parts']:
        swatch = row['swatch']
        spool = loaded.get(indexed.get(row['filament_id']))
        actual = lookup.get(spool)
        if not actual or actual['id'] != swatch['id'] or spool != swatch['spool_id']:
            raise core.WorkflowError('当前槽位、库存卷或新鲜装料证据与配色版不符。')
