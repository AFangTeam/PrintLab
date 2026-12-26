"""Synthetic projects only. No configured service, real slicer or transport."""
import json
import struct
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from printlab import (api, bambuddy, color_binding, color_check, color_geometry, color_mcp,
                      color_versions, colors, core, ingest, revisions, slicer_guard, three_mf, timeline)


def model(project, rev, width, *, combined=False):
    np = pytest.importorskip('numpy')
    trimesh = pytest.importorskip('trimesh')
    pytest.importorskip('scipy')
    design = project/'Design'/rev
    design.mkdir()
    core.write_json(design/'params.json', {'width':width})
    out = project/'Exports'/rev
    out.mkdir()
    tray = trimesh.creation.box([width, 30, 3]).apply_translation([0, 0, 1.5])
    lid = trimesh.creation.box([14, 9, 6]).apply_translation([0, 28, 3])
    mesh = trimesh.util.concatenate([tray, lid])
    mesh.export(out/'model.stl')
    scene = trimesh.Scene()
    for name, part in ([('Both', mesh)] if combined else [('Tray', tray), ('Lid', lid)]):
        view = part.copy().apply_scale(.001)
        view.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2, [1, 0, 0]))
        scene.add_geometry(view, node_name=name, geom_name=name)
    scene.export(out/'model.glb')
    preview = project/'Preview'/rev
    stub_render(out, preview)
    build = dict(revision=rev, verified=True, checks={'watertight':True}, dimensions_mm=mesh.extents.tolist(),
                 built_at=core.now(), preview_required=True, units={'glb':'m','stl':'mm'},
                 source_sha256={f'Design/{rev}/params.json':core.digest(design/'params.json')},
                 artifacts={f.relative_to(project).as_posix():core.digest(f)
                            for folder in (out, preview) for f in folder.iterdir()})
    core.write_json(out/'build.json', build)
    core.write_json(project/'project.json', {**core.read_json(project/'project.json'), 'current_revision':rev})


def stub_render(out, preview, *, keep_materials=False):
    # Cheap sentinel for unit tests. The browser smoke test uses the real Blender worker.
    preview.mkdir(exist_ok=True)
    for view in ('cover','front','right','top'):
        Image.new('RGB', (3, 3), '#'+core.digest(out/'model.glb')[:6]).save(preview/(view+'.png'))


SPOOLS = [dict(id=21, material='PLA', subtype='Matte', color_name='Tea', rgba='236040FF', material_number='A'),
          dict(id=22, material='PLA', subtype='Matte', color_name='Shell', rgba='ECCBA0FF', material_number='B')]


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setattr(bambuddy, 'device', lambda: {'state':'unconfigured'})
    monkeypatch.setattr(bambuddy, 'inventory', lambda: {'state':'online', 'items':SPOOLS})
    monkeypatch.setattr(bambuddy, 'Client', lambda *a, **kw: pytest.fail('No live client in this test'))
    monkeypatch.setattr(ingest, '_render', stub_render)
    core.new_project('零件收纳')
    return core.project_path('P001')


@pytest.fixture
def project(workspace):
    model(workspace, 'v001', 50)
    model(workspace, 'v002', 64)
    return workspace


def snapshot(p):
    return {file.relative_to(p).as_posix():core.digest(file) for file in p.rglob('*') if file.is_file()}


def job(p, rev='v002', jid='Jsecond', state='awaiting_physical_review', material='PETG'):
    directory = p/'Print'/jid
    directory.mkdir()
    (directory/'test.txt').write_text('offline simulation '+jid)
    record = dict(project_id='P001', id=jid, revision=rev, created_at=core.now(), state=state, plate=1,
                  mapping={'material':material}, source_hashes=core.revision_files(p, rev),
                  artifact='test.txt', artifact_sha256=core.digest(directory/'test.txt'))
    core.write_json(directory/'job.json', record)
    core.write_json(directory/'dispatch.json', dict(job_id=jid, revision=rev, state='simulated'))
    return record


def select_job(p, jid):
    core.write_json(p/'project.json', {**core.read_json(p/'project.json'), 'current_job_id':jid})


def arguments(state=None, reverse=False):
    state = state or color_versions.inspect('P001')
    palette = {s['spool_id']:s['id'] for s in state['palette']}
    order = (22,21) if reverse else (21,22)
    return dict(project_id='P001', name='B' if reverse else 'A', revision=state['revision'],
                token=state['token'], split=state['split'],
                assignments={part['id']:palette[n] for part,n in zip(state['parts'], order)})


def variant(reverse=False):
    return color_mcp.call('colors_render', arguments(reverse=reverse))


def prepare_args(p, revision):
    return dict(expected_current=core.read_json(p/'project.json')['current_revision'],
                expected_job_id=(core.current_attempt(p) or {}).get('id'),
                build_sha256=core.digest(p/'Exports'/revision/'build.json'), request_id=str(uuid.uuid4()))


def prepare(p, revision):
    return revisions.prepare('P001', revision, **prepare_args(p,revision))


def test_legacy_numeric_order_and_absent_evidence(workspace):
    p = workspace
    for v in ['v002', 'v1000','v099','v999']:
        (p/'Exports'/v).mkdir()
    (p/'Preview/v002').mkdir()
    (p/'Preview/v002/other.glb').write_bytes(b'not canonical')
    (p/'Exports/v002/model.glb').symlink_to(p/'Preview/v002/other.glb')
    core.write_json(p/'project.json', {**core.read_json(p/'project.json'), 'status':'completed','current_revision':'v999'})
    (p/'Review/old.md').write_text('passed')
    before = snapshot(p)
    result = core.detail('P001')
    assert [r['revision'] for r in result['timeline']] == ['v002','v099','v999','v1000']
    assert all(r['built_at'] is None and not r['model_url'] and r['physical_review'] is None
               and not r['can_prepare'] for r in result['timeline'])
    assert snapshot(p) == before


def test_exact_attempt_and_historical_review(project):
    p = project
    first = job(p,'v001','Jfirst','failed','TPU')
    other = job(p)
    select_job(p, other['id'])
    core.review('P001','only B','passed','Jsecond')
    job(p, 'v002', 'Jother')
    with pytest.raises(core.WorkflowError):
        core.review('P001','wrong job','passed','Jother')
    bad = {**first,'id':'Jbad','project_id':'P002'}
    core.write_json(p/'Print/Jbad/job.json',bad)
    core.write_json(p/'Print/Jfirst/dispatch.json', {'job_id':'Jsecond'})
    before = snapshot(p)
    detail = TestClient(api.app).get('/api/projects/P001').json()
    a,b = detail['timeline']
    assert a['job_ids'] == ['Jfirst'] and a['attempt_id'] == 'Jfirst'
    assert a['status'] == 'failed' and not a['physical_review'] and not a['reviews']
    assert b['status'] == 'accepted' and b['physical_review']['job_id'] == 'Jsecond'
    assert 'only B' in b['physical_review']['text']
    assert detail['current_attempt']['id'] == 'Jsecond' and detail['current_attempt']['has_dispatch_receipt']
    assert not next(j for j in detail['prints'] if j['id']=='Jfirst')['has_dispatch_receipt']
    assert snapshot(p) == before
    (p/b['physical_review']['note_path']).write_text('edited externally')
    assert core.detail('P001')['timeline'][1]['physical_review'] is None
    select_job(p, 'Jfirst')
    assert core.detail('P001')['current_attempt'] is None
    with pytest.raises(core.WorkflowError):
        core.review('P001','foreign attempt','passed')


def test_render_keeps_original_and_target_and_records_materials(project):
    p = project
    job(p)
    select_job(p,'Jsecond')
    before = snapshot(p)
    a, b = variant(), variant(True)
    assert [a['revision'],b['revision']] == ['v003','v004']
    assert a['source_revision'] == b['geometry_revision'] == 'v002'
    assert variant() == a
    for path, value in before.items():
        if path != 'project.json':
            assert core.digest(p/path) == value
    details = core.detail('P001')
    assert details['current_revision'] == 'v002' and details['current_attempt']['id'] == 'Jsecond'
    assert [row['revision'] for row in details['timeline']] == ['v001','v002','v003','v004']
    for row in details['timeline'][2:]:
        assert row['attempt_id'] is None and not row['job_ids'] and not row['physical_review']
        rev = row['revision']
        out = p/'Exports'/rev
        build = core.read_json(out/'build.json')
        core.validate_build_lineage(p, rev, build)
        assert ingest.require_preview(p, rev)['status']=='available'
        assert (out/'model.stl').read_bytes()==(p/'Exports/v002/model.stl').read_bytes()
        assert three_mf.inspect(out/'parts.3mf', 2)['object_filament_assignments']=={'1':1,'2':2}
        raw = (out/'model.glb').read_bytes()
        doc = json.loads(raw[20:20+struct.unpack_from('<I',raw,12)[0]])
        for part in row['parts']:
            node = doc['nodes'][int(part['id'][1:])]
            assert node['name'] == part['name'] and 'loaded' not in part['swatch']
            material = doc['meshes'][node['mesh']]['primitives'][0]['material']
            assert doc['materials'][material]['pbrMetallicRoughness']['baseColorFactor'] == color_geometry._linear(part['swatch']['hex'])
        book = core.read_json(p/'Review/colors.json')
        record = book['versions'][rev+'-'+core.digest(out/'model.glb')]
        assert record['confirmed'] is None and len(record['assignments']) == 2
    assert core.digest(p/'Exports/v003/model.glb') != core.digest(p/'Exports/v004/model.glb')
    assert core.digest(p/'Preview/v003/cover.png') != core.digest(p/'Preview/v004/cover.png')
    assert a['parts'][0]['swatch']==b['parts'][1]['swatch']


def test_split_only_disconnected_solids(workspace):
    p = workspace
    model(p,'v001',40,combined=True)
    whole = color_versions.inspect('P001')
    assert len(whole['parts']) == 1
    invalid = arguments(whole)
    invalid['assignments']['paint.face.2'] = whole['palette'][1]['id']
    with pytest.raises(core.WorkflowError, match='局部涂色'):
        color_mcp.call('colors_render', invalid)
    split = color_mcp.call('colors_parts', {'project_id':'P001','split':True})
    assert len(split['parts']) == 2 and split['parts'][0]['volume_mm3'] > split['parts'][1]['volume_mm3']
    args = arguments(split)
    args['names'] = {part['id']:name for part,name in zip(split['parts'],['底座','盖'])}
    result = color_mcp.call('colors_render',args)
    assert [r['name'] for r in result['parts']]==['底座','盖']
    assert all(r['source_part'].endswith(('.1','.2')) for r in result['parts'])


def test_no_inventory_is_reference_only(project,monkeypatch):
    monkeypatch.setattr(bambuddy,'inventory',lambda:{'state':'unavailable','items':SPOOLS})
    state = color_versions.inspect('P001')
    assert state['reference_only'] and all(s['source']=='reference' for s in state['palette'])
    result = color_versions.render('P001', token=state['token'], name='离线',
               assignments={p['id']:s['id'] for p,s in zip(state['parts'],state['palette'])})
    assert result['reference_only'] and not (project/'Exports/v003/parts.3mf').exists()
    with pytest.raises(core.WorkflowError, match='参考'):
        prepare(project,'v003')
    assert not core.detail('P001')['timeline'][-1]['can_prepare']


def test_refuse_bad_mapping_changed_geometry_and_stale_token(project,monkeypatch):
    p = project
    before = snapshot(p)
    args = arguments()
    for edits in ({'token':'old'}, {'assignments':{}}, {'assignments':dict.fromkeys(args['assignments'],'#F00000')},
                  {'names':dict.fromkeys(args['assignments'],'duplicate')}, {'revision':'../v002'}, {'approved':True}):
        with pytest.raises(core.WorkflowError):
            color_mcp.call('colors_render', {**args,**edits})
    assert snapshot(p)==before
    out = p/'Exports/v002'
    source = p/'Exports/v001/model.glb'
    (out/'model.glb').write_bytes(source.read_bytes())
    build = core.read_json(out/'build.json')
    build['artifacts']['Exports/v002/model.glb'] = core.digest(source)
    core.write_json(out/'build.json',build)
    with pytest.raises(core.WorkflowError, match='GLB'):
        color_versions.inspect('P001')


def test_rollback_and_collision(project,monkeypatch):
    p = project
    (p/'Preview/v003').mkdir()
    real_write = core.write_json
    def fail(file, value):
        if file == p/'project.json':
            raise OSError('simulated disk error')
        return real_write(file, value)
    before = snapshot(p)
    monkeypatch.setattr(core,'write_json',fail)
    with pytest.raises(OSError,match='disk error'):
        variant()
    assert snapshot(p)==before and timeline.revisions(p)=={'v001','v002','v003'}
    monkeypatch.setattr(core,'write_json',real_write)
    assert variant()['revision']=='v004'


def test_api_selection_is_separate_bound_and_idempotent(project,monkeypatch):
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT','8018')
    p = project
    old = job(p)
    select_job(p, old['id'])
    core.write_json(p/'Print/Jsecond/approval.json',dict(job_id='Jsecond',plate_clear=True,approved_at=core.now()))
    core.review('P001','verified B','passed','Jsecond')
    start = snapshot(p)
    base = 'http://127.0.0.1:8018'
    client = TestClient(api.app, base_url=base)
    before = client.get('/api/projects/P001').json()
    assert before['timeline'][0]['physical_review'] is None and before['timeline'][1]['physical_review']
    assert snapshot(p)==start
    url = '/api/projects/P001/revisions/v001/prepare'
    request = prepare_args(p,'v001')
    headers = {'origin':base,'x-printlab-csrf':client.get('/api/prepared/session').json()['csrf_token']}
    assert client.post(url,json=request).status_code==403
    assert client.post(url,json=request,headers={**headers,'origin':'https://wrong.invalid'}).status_code==403
    for bad in ({'approved':True},{'plate_clear':True},{'submit':True},{'job_id':'Jsecond'}):
        assert client.post(url,headers=headers,json={**request,**bad}).status_code==422
    for stale in ({'expected_current':'v001'},{'expected_job_id':'Jold'},{'build_sha256':'a'*64}):
        assert client.post(url,headers=headers,json={**request,**stale}).status_code==409
    assert snapshot(p)==start
    with ThreadPoolExecutor(2) as workers:
        replies = list(workers.map(lambda _:client.post(url,headers=headers,json=request),range(2)))
    assert all(r.status_code==201 for r in replies)
    result = replies[0].json()
    assert result==replies[1].json() and not result['print_authorized'] and not result['submitted']
    assert result['revision']=='v003' and result['job_id']!='Jsecond'
    new = core.detail('P001')
    assert new['current_revision']=='v003' and new['current_attempt']['state']=='awaiting_slice'
    assert new['timeline'][2]['source_revision']=='v001' and new['timeline'][2]['physical_review'] is None
    assert new['timeline'][1]['physical_review']['job_id']=='Jsecond'
    assert len(new['prints'])==2 and not new['current_attempt']['has_dispatch_receipt']
    jd = core.job_path('P001',result['job_id'])
    assert [f.name for f in jd.iterdir()]==['job.json'] and not new['current_attempt']['mapping']
    for key,digest in start.items():
        if key!='project.json':
            assert core.digest(p/key)==digest
    for filename in ('model.stl','model.glb'):
        assert core.digest(p/'Exports/v003'/filename)==core.digest(p/'Exports/v001'/filename)
    with pytest.raises(core.WorkflowError,match='stale'):
        core.job_fingerprint(p,p/'Print/Jsecond',old)
    with pytest.raises(core.WorkflowError,match='sliced job'):
        core.job_fingerprint(p,jd,new['current_attempt'])
    with pytest.raises(core.WorkflowError):
        core.approve('P001',result['job_id'],'确认打印',True)
    assert client.post(url,headers=headers,json={**request,'request_id':str(uuid.uuid4())}).status_code==409


@pytest.mark.parametrize('state', ['running','paused','dispatching','dispatch_unknown','staged_requires_reconciliation'])
def test_no_target_change_when_active_or_uncertain(project,state):
    job(project,state=state)
    before=snapshot(project)
    with pytest.raises(core.WorkflowError):
        prepare(project,'v001')
    assert snapshot(project)==before


def test_unknown_terminal_receipt_and_modified_cover_block_selection(project):
    job(project)
    core.write_json(project/'Print/Jsecond/dispatch.json',{'job_id':'Jsecond','state':'unknown'})
    record = core.detail('P001')
    assert record['current_attempt']['receipt_unresolved']
    assert record['timeline'][1]['status']=='dispatch_unknown'
    with pytest.raises(core.WorkflowError):
        core.review('P001','cannot accept without reconciliation','passed','Jsecond')
    with pytest.raises(core.WorkflowError):
        prepare(project,'v001')
    core.write_json(project/'Print/Jsecond/dispatch.json',{'job_id':'Jsecond','state':'simulated'})
    (project/'Preview/v001/cover.png').write_bytes(b'wrong image')
    with pytest.raises(core.WorkflowError,match='changed'):
        prepare(project,'v001')


def fake_slice(path, *, swap=False, missing=False, changed_material=False, rename=False, nozzle_volume_types=None):
    # Output metadata only. The comment cannot operate a printer.
    table = ['#236040','#ECCBA0']
    obj = [2,1] if swap else [1,2]
    settings = {
        'curr_bed_type':'Textured PEI Plate','filament_colour':table,
        'filament_type':['PLA','PETG' if changed_material else 'PLA'],'printer_model':'Bambu Lab A1'}
    if nozzle_volume_types is not None:
        settings['nozzle_volume_type'] = nozzle_volume_types
    with zipfile.ZipFile(path,'w') as archive:
        archive.writestr('Metadata/plate_1.gcode','; OFFLINE TEST, NO TOOLPATH')
        archive.writestr('Metadata/project_settings.config',json.dumps(settings))
        archive.writestr('Metadata/slice_info.config',
            '<config><plate><metadata key="index" value="1"/>'
            '<filament id="1" color="#236040" used_g="2" used_for_object="true"/>'
            '<filament id="2" color="#ECCBA0" used_g="1" used_for_object="true"/></plate></config>')
        if not missing:
            archive.writestr('Metadata/model_settings.config',
              '<config>'+''.join(f'<object id="{i}"><metadata key="name" value="{name}"/>'
                                  f'<metadata key="extruder" value="{obj[i-1]}"/></object>'
                                   for i,name in enumerate(('Lid','Tray') if rename else ('Tray','Lid'),1))+'</config>')


def simulate_slice(p,monkeypatch,nozzle_volume_type=None,output_nozzle=None,**options):
    root=core.ROOT
    core.write_json(root/'Runtime/config.json',dict(printer_id=7,slicer_path=str(root/'fixture-slicer')))
    (root/'fixture-slicer').write_text('no executable called')
    monkeypatch.setattr(core.platforms,'profile_directory',lambda cfg:root)
    monkeypatch.setattr(slicer_guard,'template_issues',lambda settings:[])
    monkeypatch.setattr(slicer_guard,'assert_safe_archive',lambda *a,**kw:{'fixture':True})
    def simulator(command,**kw):
        assert command[0] == str(root/'fixture-slicer') and '--slice' in command
        if nozzle_volume_type:
            index = command.index('--nozzle-volume-type')
            assert command[index + 1] == nozzle_volume_type
        else:
            assert '--nozzle-volume-type' not in command
        assert Path(command[-1]).name=='model.3mf'
        fake_slice(Path(command[command.index('--export-3mf')+1]),nozzle_volume_types=output_nozzle,**options)
        return SimpleNamespace(returncode=0,stdout='simulation',stderr='')
    monkeypatch.setattr(core.subprocess,'run',simulator)
    core.write_json(root/'machine.json',dict(printer_model='Bambu Lab A1',machine_start_gcode='',
                                        machine_end_gcode='',printable_area=[]))
    for f in ['one','two','process']:
        core.write_json(root/(f+'.json'),dict(profile=f))
    mapping=dict(ams_mapping=[0,1],extruder_mapping=[0,0],routing_verified=True)
    return core.slice_project('P001',root/'machine.json',root/'process.json',[root/'one.json',root/'two.json'],
                              bed_type='Textured PEI Plate',mapping=mapping,nozzle_volume_type=nozzle_volume_type)


@pytest.mark.parametrize("flow", ["Standard", "High Flow", "TPU High Flow", "TPU285", "E3D High Flow"])
def test_flow_slice_request_is_passed_and_recorded(project, monkeypatch, flow):
    variant()
    prepared = prepare(project, 'v003')
    record = simulate_slice(project, monkeypatch, nozzle_volume_type=flow, output_nozzle=[flow])
    assert record['id'] == prepared['job_id']
    assert record['requested_nozzle_volume_type'] == flow
    assert record['nozzle_volume_types'] == [flow]
    jd = core.job_path('P001', record['id'])
    legacy = {k: v for k, v in record.items() if k not in ('requested_nozzle_volume_type', 'nozzle_volume_types')}
    baseline = core.job_fingerprint(project, jd, legacy)
    assert (core.job_fingerprint(project, jd, record) == baseline) == (flow == 'Standard')
    default = dict(legacy, requested_nozzle_volume_type=None, nozzle_volume_types=['Standard'])
    assert core.job_fingerprint(project, jd, default) == baseline
    mismatch = {'printer_id': 7, 'mapping': {}, 'requested_bed_type': 'Textured PEI Plate',
                'curr_bed_type': 'Textured PEI Plate', 'sliced_printer_model': 'Bambu Lab A1',
                'requested_nozzle_volume_type': 'High Flow', 'nozzle_volume_types': ['Standard']}
    assert '切片喷嘴流量类型与指定配置不一致' in core.print_configuration_issues(mismatch)


def test_fresh_job_follows_real_entry_and_rechecks_preview(project,monkeypatch):
    variant()
    result=prepare(project,'v003')
    jid=result['job_id']
    assert core.read_json(project/'project.json')['current_revision']=='v004'
    record=simulate_slice(project,monkeypatch)
    assert record['id']==jid and record['state']=='awaiting_approval' and record['revision']=='v004'
    assert record['slice_input']['source']=='Exports/v004/parts.3mf'
    jd=core.job_path('P001',jid)
    assert not (jd/'approval.json').exists() and not (jd/'dispatch.json').exists()
    result=color_check.check('P001',jid)
    assert result['part_status']=='match' and result['palette_status']=='match'
    with pytest.raises(core.WorkflowError,match='plate-clear'):
        core.approve('P001',jid,'确认打印',False)
    with pytest.raises(core.WorkflowError,match='explicit print confirmation'):
        core.approve('P001',jid,'仅确认配色',True)
    fingerprint=core.job_fingerprint(project,jd,record)
    legacy = {k: v for k, v in record.items() if k not in ('requested_nozzle_volume_type', 'nozzle_volume_types')}
    assert core.job_fingerprint(project, jd, legacy) == fingerprint
    for types in (['Standard'], ['Standard', 'Standard'], ['Standard', 'High Flow']):
        job = dict(legacy, nozzle_volume_types=types)
        assert (core.job_fingerprint(project, jd, job) == fingerprint) == ('High Flow' not in types)
    core.write_json(core.ROOT/'Runtime/config.json',{'printer_id':8})
    with pytest.raises(core.WorkflowError,match='Target printer changed'):
        core.job_fingerprint(project,jd,record)
    core.write_json(core.ROOT/'Runtime/config.json',{'printer_id':7})
    assert core.job_fingerprint(project,jd,record)==fingerprint
    (project/'Preview/v004/cover.png').write_bytes(b'wrong')
    with pytest.raises(core.WorkflowError,match='changed'):
        core.job_fingerprint(project,jd,record)


@pytest.mark.parametrize('options',[{'swap':True},{'missing':True},{'changed_material':True},{'swap':True,'rename':True}])
def test_swapped_parts_missing_proof_and_wrong_material_cannot_slice(project,monkeypatch,options):
    variant()
    info=prepare(project,'v003')
    with pytest.raises(core.WorkflowError,match='逐件|耗材'):
        simulate_slice(project,monkeypatch,**options)
    jd=core.job_path('P001',info['job_id'])
    assert core.read_json(jd/'job.json')['state']=='slice_failed' and not (jd/'approval.json').exists()


def test_same_rgb_set_opposite_parts_does_not_match(project,monkeypatch):
    variant()
    info=prepare(project,'v003')
    record=simulate_slice(project,monkeypatch)
    jd=core.job_path('P001',info['job_id'])
    for options,expected in [({'swap':True},'mismatch'),({'missing':True},'unknown'),({'swap':True,'rename':True},'unknown')]:
        fake_slice(jd/record['artifact'],**options)
        # Even when hashes are fresh for a newly produced slice, RGB equality proves nothing about placement.
        record['artifact_sha256']=core.digest(jd/record['artifact'])
        core.write_json(jd/'job.json',record)
        report=color_check.check('P001',record['id'])
        assert report['actual']==report['design'] and report['palette_status']=='match'
        assert report['part_status']==report['status']==expected and not report['print_authorized']
        with pytest.raises(core.WorkflowError,match='逐件'):
            core.job_fingerprint(project,jd,record)


def test_live_spool_identity_required_even_if_same_rgb(project,monkeypatch):
    variant()
    prepare(project,'v003')
    record=simulate_slice(project,monkeypatch)
    spools=SPOOLS+[{**SPOOLS[0],'id':31}]
    assignments=[dict(ams_id=0,tray_id=i,spool_id=s['id'],printer_id=7) for i,s in enumerate(SPOOLS)]
    client=SimpleNamespace(get=lambda url:{'inventory/spools':spools,'inventory/assignments':assignments}[url])
    status=dict(id=7,connected=True,last_ams_update=time.time(),ams=[dict(id=0,tray=[
        dict(id=i,exists=True,tray_type='PLA',tray_sub_brands='PLA Matte',tray_color=s['rgba'])
        for i,s in enumerate(SPOOLS)])])
    color_binding.require_loaded(project,record,status,client)
    assignments[0]['spool_id']=31
    with pytest.raises(core.WorkflowError,match='库存卷'):
        color_binding.require_loaded(project,record,status,client)
    assignments[0]['spool_id']=21
    status['last_ams_update']=time.time()-300
    with pytest.raises(core.WorkflowError,match='新鲜'):
        color_binding.require_loaded(project,record,status,client)


def test_controlled_input_round_trips_each_solid(project):
    trimesh = pytest.importorskip('trimesh')
    pytest.importorskip('lxml')
    variant()
    source = project/'Exports/v002'
    out = project/'Exports/v003'
    originals = color_geometry.parts(source/'model.glb', source/'model.stl', core.read_json(source/'build.json'))
    scene = trimesh.load_scene(out/'parts.3mf', allow_remote=False)
    assert set(scene.graph.nodes_geometry) == {part['name'] for part, _ in originals}
    with zipfile.ZipFile(out/'parts.3mf') as archive:
        assert set(archive.namelist()) == three_mf.ALLOWED
        assert color_binding._settings(archive) == {'Tray':1, 'Lid':2}
    for part, solid in originals:
        transform, node = scene.graph.get(part['name'])
        loaded = scene.geometry[node].copy().apply_transform(transform)
        assert loaded.is_volume and len(color_geometry._match(solid, [loaded])) == len(solid.faces)


def test_wrong_images_are_not_presented_as_selected_model(project):
    a, b = core.detail('P001')['timeline']
    assert a['model_url'] and a['cover_url'] and a['can_prepare']
    assert '50→64' in b['summary']
    for cat, file in [('Exports','model.glb'), ('Preview','cover.png')]:
        path = project/cat/'v001'/file
        path.write_bytes((project/cat/'v002'/file).read_bytes())
    a, b = core.detail('P001')['timeline']
    assert not a['model_url'] and not a['cover_url'] and not a['can_prepare']
    assert a['status']=='missing_preview' and not a['verified']
    assert b['model_url'] and b['cover_url']
    with pytest.raises(core.WorkflowError, match='changed'):
        prepare(project,'v001')


def test_corrupt_legacy_build_never_enables_preparation(project):
    path = project/'Exports/v002/build.json'
    for value in ('invalid', '[]', '{"verified":true,"checks":true,"artifacts":1}'):
        path.write_text(value)
        row=core.detail('P001')['timeline'][1]
        assert not row['verified'] and not row['can_prepare']
    (project/'Review/v007').mkdir()
    assert timeline.next_revision(project) == 'v008'


def test_timeline_uses_real_time_and_never_invents_legacy_timestamps(project):
    for rev,stamp in [('v001','2026-08-02T10:00:00+00:00'), ('v002','2026-08-02T15:00:00+08:00')]:
        file = project/'Exports'/rev/'build.json'
        core.write_json(file,dict(core.read_json(file),built_at=stamp))
    (project/'Design/v010').mkdir()
    before=snapshot(project)
    rows=core.detail('P001')['timeline']
    assert [r['revision'] for r in rows] == ['v002','v001','v010']
    assert rows[0]['is_current'] and rows[-1]['built_at'] is None
    assert snapshot(project) == before


def test_receipt_and_artifact_conflicts_are_not_physical_acceptance(project):
    job(project)
    directory = project/'Print/Jsecond'
    core.review('P001','one accepted print','passed','Jsecond')
    assert core.detail('P001')['timeline'][1]['physical_review']
    core.write_json(directory/'dispatch.json', {'job_id':'Jother', 'revision':'v001'})
    detail=core.detail('P001')
    assert detail['current_attempt']['receipt_conflict'] and not detail['timeline'][1]['physical_review']
    with pytest.raises(core.WorkflowError):
        core.review('P001','stale','passed','Jsecond')
    with pytest.raises(core.WorkflowError,match='回执'):
        prepare(project,'v001')
    core.write_json(directory/'dispatch.json',{'job_id':'Jsecond'})
    (directory/'test.txt').write_text('different output')
    assert not core.detail('P001')['timeline'][1]['physical_review']
    with pytest.raises(core.WorkflowError):
        core.review('P001','modified','passed','Jsecond')


def test_preview_repair_cannot_replace_a_colored_model_with_bare_stl(project):
    variant()
    (project/'Preview/v003/cover.png').unlink()
    before = snapshot(project)
    with pytest.raises(core.WorkflowError,match='exact registered'):
        ingest.ensure_preview(project, 'v003')
    assert snapshot(project) == before


def test_render_publication_preserves_concurrent_job_status(project,monkeypatch):
    def reconcile(*args,**kw):
        stub_render(*args,**kw)
        metadata = core.read_json(project/'project.json')
        core.write_json(project/'project.json',dict(metadata,status='printing',current_job_id='Jnew'))
    monkeypatch.setattr(ingest,'_render',reconcile)
    variant()
    data = core.read_json(project/'project.json')
    assert (data['status'],data['current_job_id'],data['current_revision']) == ('printing','Jnew','v002')


def test_render_token_binds_split_mode_and_original_build(project):
    args = arguments()
    with pytest.raises(colors.Conflict):
        color_mcp.call('colors_render',dict(args,split=True))
    path=project/'Exports/v002/build.json'
    core.write_json(path,dict(core.read_json(path),note='changed externally'))
    with pytest.raises(colors.Conflict):
        color_mcp.call('colors_render',args)
    assert not (project/'Exports/v003').exists()


def test_pending_job_setup_failure_can_be_retried_without_reuse(project,monkeypatch):
    variant()
    jid=prepare(project,'v003')['job_id']
    old=core.job_path('P001',jid)
    with monkeypatch.context() as failure:
        def fail_copy(*a, **kw):
            raise OSError('fixture copy failed')
        failure.setattr(core.shutil,'copy2',fail_copy)
        with pytest.raises(OSError,match='fixture copy'):
            simulate_slice(project,failure)
    assert core.read_json(old/'job.json')['state']=='slice_failed'
    record=simulate_slice(project,monkeypatch)
    assert record['id']!=jid and core.current_attempt(project)['id']==record['id']
    assert not (old/'approval.json').exists()


def test_controlled_retry_has_new_fingerprint_and_no_shared_approval(project,monkeypatch):
    variant()
    prepare(project,'v003')
    old=simulate_slice(project,monkeypatch)
    old['state']='failed'
    old_dir=core.job_path('P001',old['id'])
    core.write_json(old_dir/'job.json',old)
    old_hash=core.job_fingerprint(project,old_dir,old)
    core.write_json(old_dir/'approval.json',dict(fingerprint=old_hash,plate_clear=True))
    retry=core.retry_job('P001',old['id'],'isolated retry')
    new_dir=core.job_path('P001',retry['id'])
    assert core.job_fingerprint(project,new_dir,retry)!=old_hash
    assert not (new_dir/'approval.json').exists() and not (new_dir/'dispatch.json').exists()
    with pytest.raises(core.WorkflowError,match='stale'):
        core.job_fingerprint(project,old_dir,old)


def test_controlled_retry_uses_posix_profile_paths_and_accepts_legacy_windows_slashes(project,monkeypatch):
    variant()
    prepare(project,'v003')
    old=simulate_slice(project,monkeypatch)
    assert old['profile_hashes'] and all('\\' not in rel and rel.startswith('Profiles/') for rel in old['profile_hashes'])
    old['state']='failed'
    old['profile_hashes']={rel.replace('/','\\'):sha for rel,sha in old['profile_hashes'].items()}
    old_dir=core.job_path('P001',old['id'])
    core.write_json(old_dir/'job.json',old)
    retry=core.retry_job('P001',old['id'],'legacy windows path retry')
    assert retry['id']!=old['id']
    assert (core.job_path('P001',retry['id'])/'Profiles').is_dir()


@pytest.mark.parametrize('reason',['archived','empty','missing','stale','duplicate'])
def test_ineligible_or_ambiguous_stock_is_not_promised(project,monkeypatch,reason):
    items=[dict(SPOOLS[0])]
    if reason=='archived':
        items[0]['archived_at']='past'
    elif reason=='empty':
        items[0]['estimated_remaining_weight']=0
    elif reason=='missing':
        items[0]['material']=''
    elif reason=='duplicate':
        items.append(dict(items[0]))
    monkeypatch.setattr(bambuddy,'inventory',lambda:dict(state='online',stale=reason=='stale',items=items))
    state=color_versions.inspect('P001')
    assert state['reference_only'] and all(s['source']=='reference' for s in state['palette'])


def test_generated_project_roundtrip_never_falls_back_to_single_stl(project,monkeypatch):
    from printlab import official, project3mf
    variant()
    info=prepare(project,'v003')
    out=project/'Exports/v004'
    root=core.ROOT
    slicer=root/'fake-exporter'
    slicer.write_text('No executable is called.')
    core.write_json(root/'Runtime/config.json',dict(slicer_path=str(slicer)))
    profiles=[root/(s+'.json') for s in ('machine','process','one','two')]
    for profile in profiles:
        core.write_json(profile,dict(printer_model='Bambu Lab A1'))

    def export():
        return project3mf.export('P001','v004',profiles[0],profiles[1],profiles[2:],'Textured PEI Plate')

    def simulator(command,**kw):
        assert command[-1]==str(out/'parts.3mf')
        with zipfile.ZipFile(command[-1]) as original, zipfile.ZipFile(command[-2],'w') as result:
            for item in original.namelist():
                content=original.read(item)
                if swap and item=='Metadata/model_settings.config':
                    content=content.replace(b'key="extruder" value="1"', b'key="extruder" value="2"')
                result.writestr(item,content)
            result.writestr('Metadata/project_settings.config',json.dumps(dict(
                printer_model='Bambu Lab A1',curr_bed_type='Textured PEI Plate',filament_settings_id=['A','B'],
                filament_colour=['#236040','#ECCBA0'],filament_type=['PLA','PLA'])))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(project3mf.subprocess,'run',simulator)
    before=snapshot(project)
    swap=True
    with pytest.raises(core.WorkflowError,match='逐件'):
        export()
    assert snapshot(project)==before
    swap=False
    editable=export()
    assert not editable['sliced'] and editable['sha256']==core.digest(out/'bambu-project.3mf')
    assert core.current_attempt(project)['source_hashes']==core.revision_files(project,'v004')
    sliced=simulate_slice(project,monkeypatch)
    assert sliced['id']==info['job_id'] and sliced['slice_input']['source']=='Exports/v004/parts.3mf'
    before=snapshot(project)
    with pytest.raises(core.WorkflowError,match='逐件映射'):
        official.prepare('P001',sliced['id'])
    assert snapshot(project)==before


def test_multipart_history_cannot_lose_input_or_reuse_author_3mf(project):
    folder=project/'Exports/v001'
    path=folder/'model.3mf'
    path.write_text('Unsupported source, not a slicer input.')
    manifest=core.read_json(folder/'build.json')
    manifest['artifacts']['Exports/v001/model.3mf']=core.digest(path)
    core.write_json(folder/'build.json',manifest)
    original=snapshot(project)
    result=prepare(project,'v001')
    assert result['state']=='awaiting_slice'
    with pytest.raises(core.WorkflowError,match='--input-3mf'):
        core.slice_project('P001','unused','unused',[])
    with pytest.raises(core.WorkflowError,match='3MF'):
        core.slice_project('P001','unused','unused',['unused'],input_3mf='Exports/v003/model.3mf')
    for path,value in original.items():
        if path!='project.json':
            assert core.digest(project/path)==value


def test_changed_model_no_longer_owns_a_physical_review(project):
    job(project)
    core.review('P001','checked B','passed','Jsecond')
    assert core.detail('P001')['timeline'][1]['physical_review']
    (project/'Exports/v002/model.glb').write_bytes((project/'Exports/v001/model.glb').read_bytes())
    row=core.detail('P001')['timeline'][1]
    assert row['model_url'] is None and row['physical_review'] is None
    with pytest.raises(core.WorkflowError):
        core.review('P001','cannot attach this to changed geometry','passed','Jsecond')


def test_wrong_revision_manifest_never_produces_a_preview(project):
    (project/'Exports/v001/build.json').write_bytes((project/'Exports/v002/build.json').read_bytes())
    first=core.detail('P001')['timeline'][0]
    assert first['model_url'] is None and first['cover_url'] is None and not first['can_prepare']
    with pytest.raises(core.WorkflowError):
        prepare(project,'v001')


def test_invalid_nozzle_volume_rejected(project, monkeypatch):
    variant()
    prepare(project, 'v003')
    with pytest.raises(core.WorkflowError, match='Unsupported nozzle volume type'):
        simulate_slice(project, monkeypatch, nozzle_volume_type='Turbo')
