"""Two printable solids for an isolated Studio browser smoke test. No device configuration."""

MODEL = '''import bpy
import math


def build(params):
    def vessel(name, x, y, z, w, d, height, radius, wall, floor, segments):
        # Follow the bottom, outer wall, rim and inner wall as one closed shell.
        points, faces = [], []
        for inset, h in [(0, 0), (0, height), (wall, height), (wall, floor)]:
            for corner in range(4):
                a = corner * math.pi / 2
                cx = (w/2 - radius) * (1 if corner in (0,3) else -1)
                cy = (d/2 - radius) * (1 if corner in (0,1) else -1)
                for i in range(segments):
                    t = a + math.pi * i / (2*(segments-1))
                    dx, dy = math.cos(t), math.sin(t)
                    points.append(((x+cx+(radius-inset)*dx)/1000,
                                   (y+cy+(radius-inset)*dy)/1000, (z+h)/1000))
        size = 4 * segments
        faces.append(tuple(reversed(range(size))))
        for start in (0, size, 2*size):
            for i in range(size):
                j = (i + 1) % size
                faces.append((start+i, start+j, start+size+j, start+size+i))
        faces.append(tuple(range(size*3, size*4)))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(points, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        bevel = obj.modifiers.new("Rounded edges", 'BEVEL')
        bevel.width = 0.0008
        bevel.segments = 3
        bevel.limit_method = 'ANGLE'
        return obj

    width = params["width"]
    return [vessel("收纳盘", 0, 0, 0, width, 84, 16, 19, 3, 3, 13),
            vessel("笔筒", width/2-43, 0, 3.2, 66, 66, params["cup"], 29, 3, 3, 19)]
'''

STOCK = [
    dict(id=21, material='PLA', subtype='Matte', color_name='雾白', rgba='E8E3D6FF', material_number='TEST-21'),
    dict(id=22, material='PLA', subtype='Matte', color_name='松绿', rgba='216256FF', material_number='TEST-22'),
    dict(id=23, material='PLA', subtype='Matte', color_name='柿橙', rgba='D95B2DFF', material_number='TEST-23'),
]


def build_sample():
    from printlab import core
    if not (core.ROOT / '.timeline-fixture').is_file() or list((core.ROOT / 'Project').glob('P*')):
        raise RuntimeError('This fixture requires a marked empty test workspace')
    core.new_project('桌面收纳盘', brief='钥匙、耳机和笔各有位置，笔筒可以单独取出。', summary_text='双件收纳，比较尺寸和两种配色。')
    project = core.project_path('P001')
    for revision, width, cup in [('v001', 134, 48), ('v002', 166, 76)]:
        design = project / 'Design' / revision
        design.mkdir()
        (design / 'model.py').write_text(MODEL, encoding='utf-8')
        core.write_json(design/'params.json', {'width': width, 'cup': cup})
        note = '加宽底盘，增高笔筒' if revision == 'v002' else '收纳盘与可取出的笔筒'
        print(revision, core.build('P001', revision, 'blender', note=note)['dimensions_mm'], flush=True)


def render_sample():
    from unittest.mock import patch
    from printlab import bambuddy, color_mcp, core
    if not (core.ROOT / '.timeline-fixture').is_file():
        raise RuntimeError('Isolated demo workspace required')
    with patch.object(bambuddy, 'inventory', return_value={'state': 'online', 'items': STOCK}), \
            patch.object(bambuddy, 'device', return_value={'state': 'unconfigured'}):
        data = color_mcp.call('colors_parts', {'project_id': 'P001', 'revision': 'v002'})
        spools = {item['spool_id']: item['id'] for item in data['palette']}
        parts = {item['name']: item['id'] for item in data['parts']}
        for name, one, two in [('松绿与雾白', 22, 21), ('雾白与柿橙', 21, 23)]:
            rendered = color_mcp.call('colors_render', {
                'project_id': 'P001', 'revision': 'v002', 'token': data['token'], 'name': name,
                'assignments': {parts['收纳盘']: spools[one], parts['笔筒']: spools[two]}})
            print(rendered['revision'], rendered['studio_path'], flush=True)


def add_receipt():
    """Offline record only. No approvable slice, credentials, plugin or printer."""
    from printlab import core
    if not (core.ROOT / '.timeline-fixture').is_file():
        raise RuntimeError('Isolated demo workspace required')
    project = core.project_path('P001')
    data = core.read_json(project/'project.json')
    assert data['current_revision'] == 'v002' and not list((project/'Print').iterdir())
    jid = 'J20261222-231031-DEMO02'
    directory = project/'Print'/jid
    directory.mkdir()
    evidence = directory/'simulation.txt'
    evidence.write_text('OFFLINE SIMULATION ONLY. No printable file. No physical device.', encoding='utf-8')
    core.write_json(directory/'job.json', dict(
        project_id='P001', revision='v002', id=jid, state='awaiting_physical_review',
        mapping={'material': 'PETG · 模拟用料'}, created_at=core.now(), plate=1, artifact=evidence.name,
        artifact_sha256=core.digest(evidence), source_hashes=core.revision_files(project, 'v002'),
        execution_phase='隔离模拟记录，无实体打印。'))
    core.write_json(directory/'dispatch.json', dict(job_id=jid, project_id='P001', revision='v002', state='simulated'))
    core.write_json(project/'project.json', dict(data, current_job_id=jid, status='awaiting_physical_review'))
    core.review('P001', '模拟验收。仅验证 v002 的作业归属，未连接真实设备。', 'passed', jid)


if __name__ == '__main__':
    build_sample()
    render_sample()
    add_receipt()
