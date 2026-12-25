"""Printer-free checks for the live home screen. Never call a local service."""
import hashlib
import json
import time

import pytest
from fastapi.testclient import TestClient

from printlab import core, monitor, monitor_api
from printlab.api import app
from printlab.monitor import camera_frame as read_camera

from monitor_data import JID, TASK, MODEL, fixture_data, setup
from printlab import monitor_bridge, monitor_plate, monitor_profile, monitor_paths

BASE = 'http://127.0.0.1:8018'


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT', '8018')
    folder=setup(tmp_path)
    raw, snapshot = fixture_data()
    writes = []
    def fake_bridge(adapter, body=None):
        if body is not None:
            writes.append(body)
            return {**snapshot, 'confirmed': False, 'simulated': False}
        return snapshot
    monkeypatch.setattr(monitor, 'read_printer',lambda: (raw,MODEL))
    monkeypatch.setattr(monitor_bridge, 'request', fake_bridge)
    monkeypatch.setattr(monitor,'camera_frame',lambda _:b'missing')
    monkeypatch.setattr(monitor_api,'_tickets',{})
    monkeypatch.setattr(monitor_api,'_blocked_until',0.)
    monkeypatch.setattr(monitor_api,'_pending',None)
    monkeypatch.setattr(monitor_api,'_last_command',0.)
    return TestClient(app,base_url=BASE), raw, snapshot, writes, folder


def auth(client):
    return {'Origin': BASE, 'X-PrintLab-CSRF': client.get('/api/prepared/session').json()['csrf_token']}


def test_job_is_the_actual_plate_not_the_newest_revision(desk):
    c,raw,snapshot,writes,folder = desk
    resp = c.get('/api/monitor')
    data = resp.json()
    assert resp.status_code == 200 and resp.headers['cache-control'] == 'no-store'
    assert data['fresh'] and data['state'] == 'RUNNING'
    assert data['progress'] == 79 and data['layer'] == 406 and data['total_layers'] == 675
    assert data['job']['revision'] == 'v002' and data['job']['id'] == JID
    assert data['job']['project'] == 'P001' and data['job']['height_mm'] == 81.2
    assert len(data['job']['segments']) > 100
    assert {s[6] for s in data['job']['interior']} == {2,3}
    assert [t['diameter_mm'] for t in data['machine']['tools']] == [.4,.6]
    assert data['machine']['active']==0
    assert c.get(data['job']['url']).content.startswith(b'glTF')
    assert data['temperatures']['nozzle_2'] == 209
    assert data['slots'][0]['slots'][2]['active']
    assert data['slots'][-1]['slots'][0]['material'] == 'TEST'
    assert data['slots'][-1]['slots'][0]['remain'] is None
    assert set(data['controls'])=={'light','exhaust'} and data['ticket']
    assert 'secret-' not in resp.text and writes == []


@pytest.mark.parametrize('change', ['duplicate', 'digest', 'plate', 'pinned', 'unrelated', 'traversal',
                                    'symlink', 'version', 'target', 'read_only_trial', 'printer'])
def test_reject_unrelated_or_changed_geometry(desk, change):
    c,raw,_,writes,folder = desk
    old = c.get('/api/monitor').json()['job']['url']
    job = core.read_json(folder/'job.json')
    if change == 'duplicate':
        core.write_json(folder.parents[2]/'P002-other/Print'/JID/'job.json', job)
    elif change == 'digest':
        (folder/'job.gcode.3mf').write_bytes(b'replaced')
    elif change == 'plate':
        raw['current_plate_id'] = 2
    elif change == 'pinned':
        core.write_json(folder/'dispatch.json', dict(remote_task='different', transport='bambu_native'))
    elif change == 'unrelated':
        raw['current_print'] = 'other-' + JID
    elif change == 'traversal':
        job['artifact'] = '../private.3mf'
    elif change == 'symlink':
        (folder/'other.3mf').symlink_to(folder/'job.gcode.3mf')
        job['artifact'] = 'other.3mf'
    elif change == 'version':
        job['revision'] = '../v002'
    elif change == 'target':
        job['bambuddy_url'] = 'https://other.example'
    elif change == 'read_only_trial':
        job['trial_only'] = True
    elif change == 'printer':
        job['printer_id'] = 2
    core.write_json(folder/'job.json',job)
    row = c.get('/api/monitor').json()
    assert row['job'] is None and row['progress'] == 79
    assert c.get(old).status_code == 409 and not writes


@pytest.mark.parametrize('change', [
    {'connected': False}, {'last_ams_update': 0}, {'last_ams_update': None},
    {'last_ams_update': time.time()+120}, {'stale': True}, {'id': 2}])
def test_never_operate_stale_or_unavailable(desk, change):
    c,raw,_,writes,_ = desk
    ticket = c.get('/api/monitor').json()['ticket']
    raw.update(change)
    row = c.get('/api/monitor').json()
    assert not row['fresh'] and not row['job'] and not row['controls'] and not row['ticket']
    cmd = dict(target='light',action='off',ticket=ticket)
    assert c.post('/api/monitor/control',json=cmd,headers=auth(c)).status_code == 409
    assert not writes


@pytest.mark.parametrize('target,action,expected',[
    ('light','off',dict(id='printer', control='chamber_light',action='off',dry_run=False)),
    ('exhaust','on',dict(id='printer',control='exhaust',action='on',dry_run=False)),
])
def test_only_current_single_use_controls_via_bound_adapter(desk,target,action,expected):
    c,raw,snapshot,writes,_ = desk
    command = dict(target=target,action=action,ticket=c.get('/api/monitor').json()['ticket'])
    url = '/api/monitor/control'
    assert c.post(url,json=command).status_code == 403
    headers = auth(c)
    assert c.post(url,json=command,headers={**headers,'Origin':'http://other.example'}).status_code == 403
    assert c.post(url,json=command,headers={**headers,'X-PrintLab-CSRF':'bad'}).status_code == 403
    for extra in ({'id':'printer'}, {'target':'start'}, {'target':'pause'}, {'target':'heat'}, {'target':'purifier'}, {'action':'resume'}):
        assert c.post(url,json={**command,**extra},headers=headers).status_code == 422
    assert not writes
    assert c.post(url,json=command,headers=headers).json() == {'accepted':True,'confirmed':False}
    assert c.post(url,json=command,headers=headers).status_code == 409
    assert writes == [expected]


@pytest.mark.parametrize('change', ['job', 'state', 'archive', 'clock', 'switch', 'nonce'])
def test_change_between_display_and_click_invalidates_command(desk, change):
    c,raw,snapshot,writes,_ = desk
    command = dict(target='exhaust',action='on',ticket=c.get('/api/monitor').json()['ticket'])
    if change == 'job':
        raw['current_print'] = snapshot['printer']['job'] = 'next job'
    if change == 'archive':
        raw['current_archive_id'] = snapshot['printer']['archive_id'] = 100
    if change == 'state':
        raw['state'] = snapshot['printer']['state'] = 'PAUSE'
    if change == 'clock':
        snapshot['checked_at'] = time.time() - 200
    if change == 'switch':
        snapshot['printer']['exhaust']['state'] = 'on'
    if change == 'nonce':
        monitor_api._tickets[command['ticket']] = (0, None)
    assert c.post('/api/monitor/control',json=command,headers=auth(c)).status_code == 409
    assert not writes


def test_no_ticket_while_waiting_for_both_outlets(desk):
    c,raw,snapshot,writes,_ = desk
    first = c.get('/api/monitor').json()['ticket']
    second = c.get('/api/monitor').json()['ticket']
    headers = auth(c)
    def post(ticket):
        return c.post('/api/monitor/control',headers=headers,
                      json=dict(ticket=ticket,target='exhaust',action='on'))
    assert post(first).status_code == 200
    assert post(second).status_code == 409
    assert c.get('/api/monitor').json()['ticket'] is None
    raw['big_fan2_speed']=100
    snapshot['printer']['exhaust']['state']='on'
    assert c.get('/api/monitor').json()['ticket'] is None
    snapshot['peer']['state']='off'
    assert c.get('/api/monitor').json()['ticket']
    assert len(writes)==1


def test_lost_response_never_retries_or_confirms(desk,monkeypatch):
    c,_,snapshot,writes,_ = desk
    command = dict(target='light',action='off',ticket=c.get('/api/monitor').json()['ticket'])
    original = monitor_bridge.request
    def fail(path,*,body=None,**kw):
        if body:
            writes.append(body)
            raise OSError('secret-private-debugging-information')
        return original(path,**kw)
    monkeypatch.setattr(monitor_bridge,'request',fail)
    for expected in [502,409]:
        response=c.post('/api/monitor/control',json=command,headers=auth(c))
        assert response.status_code==expected and 'secret-' not in response.text
        assert c.get('/api/monitor').json()['ticket'] is None
    assert len(writes)==1


@pytest.mark.parametrize('state', ['IDLE','PAUSE','PREPARE','SLICING','FAILED','CANCELLED','FINISH'])
def test_air_cannot_start_outside_running(desk,state):
    c,raw,snapshot,writes,_=desk
    raw['state']=snapshot['printer']['state']=state
    row=c.get('/api/monitor').json()
    assert not row['controls']['exhaust']['enabled']
    assert row['controls']['light']['enabled']
    assert c.post('/api/monitor/control',json=dict(ticket=row['ticket'],target='exhaust',action='on'),
                  headers=auth(c)).status_code==409
    assert not writes
    if state=='IDLE':
        assert row['state']=='AWAITING_PLATE_CLEAR' and not row['completed'] and row['progress'] is None
    if state=='FINISH':
        assert row['state']=='AWAITING_PLATE_CLEAR' and row['completed']


def test_unconfigured_and_foreign_printer_never_use_bridge(desk,monkeypatch):
    c,raw,snapshot,writes,_=desk
    monkeypatch.setattr(monitor_bridge,'request',lambda *a,**k:pytest.fail('unexpected adapter call'))
    monkeypatch.setattr(monitor,'read_printer',lambda:(raw,'OTHER'))
    raw.update(ipcam=False)
    row=c.get('/api/monitor').json()
    assert row['state']=='RUNNING' and not row['ticket'] and not row['camera'] and not row['job']
    assert c.get('/api/monitor/camera').status_code==409
    core.write_json(core.ROOT/'Runtime/config.json',{})
    monkeypatch.setattr(monitor,'read_printer',lambda:pytest.fail('unexpected printer call'))
    assert c.get('/api/monitor').json()['state']=='UNCONFIGURED'


def test_bad_preview_cannot_supply_geometry_or_motion(desk,monkeypatch):
    c,_,snapshot,writes,_=desk
    job=c.get('/api/monitor').json()['job']
    def invalid(*args):
        raise ValueError('invalid input')
    monkeypatch.setattr(monitor_plate,'glb',invalid)
    monkeypatch.setattr(monitor_paths,'layer',invalid)
    data=c.get('/api/monitor').json()
    assert data['job']['height_mm'] is None and data['job']['segments']==[]
    for path in ['/api/monitor/camera',job['url'],job['cover']]:
        assert c.get(path).status_code==503
    assert not writes


def test_running_notice_does_not_hide_actual_faults(desk):
    c,raw,snapshot,writes,_=desk
    raw['hms_errors']=[dict(full_code='0701230000030002',severity=3),
                       dict(full_code='0C00030000030008',severity=3,actions=['inspect']),
                       dict(full_code='0011AB',severity=1,message='secret-alert')]
    row=c.get('/api/monitor').json()
    assert [a['notice'] for a in row['alerts']]==[True,False,False]
    assert row['state']=='RUNNING' and 'secret-alert' not in json.dumps(row)
    raw['state']='PAUSE'
    assert all(not a['notice'] for a in c.get('/api/monitor').json()['alerts'])


@pytest.mark.parametrize('count',[1,2,3,4,8,16])
def test_variable_nozzles_and_channels(desk,count):
    c,raw,*_=desk
    raw.update(nozzles=[dict(nozzle_type='standard',nozzle_diameter=str(.25+i*.05)) for i in range(count)],
               active_extruder=count-1,temperatures={'bed':45, **{
                   'nozzle' if not i else f'nozzle_{i+1}':200+i for i in range(count)}})
    row=c.get('/api/monitor').json()
    tools=row['machine']['tools']
    assert len(tools)==count and len(row['temperatures'])==2*(count+1)
    assert [row['temperatures'][t['sensor']] for t in tools]==list(range(200,200+count))
    assert tools[-1]['diameter_mm']==pytest.approx(.25+(count-1)*.05)
    assert row['machine']['active']==(0 if count==2 else count-1)
    assert 'chamber' not in row['temperatures']


def test_no_local_device_or_control_service_needed(desk,monkeypatch):
    c,raw,_,writes,_=desk
    core.write_json(core.ROOT/'Runtime/private/monitor-bridge.json',{})
    monkeypatch.setattr(monitor_bridge,'request',lambda *a,**k:pytest.fail('bridge must be opt-in'))
    raw.update(chamber_light=None,exhaust_fan_present=False,ipcam=False,ams=[],vt_tray=[])
    data=c.get('/api/monitor').json()
    assert not data['controls'] and not data['ticket'] and not data['camera']
    assert data['job']['segments'] and data['job']['interior'] and not data['slots']
    assert c.get(data['job']['url']).content.startswith(b'glTF')
    assert c.get('/api/monitor/camera').status_code==409 and not writes


def test_unverified_timestamp_does_not_unlock_any_controls(desk):
    c,raw,_,writes,_=desk
    raw.update(last_ams_update=None,last_status_update=time.time(),ams=[])
    row=c.get('/api/monitor').json()
    assert row['fresh'] and row['job']['layer']==406 and not row['ticket']
    raw.update(last_status_update=time.time()-120)
    assert c.get('/api/monitor').json()['job'] is None and not writes


def test_software_display_spec_never_enables_devices_or_changes_slice(desk):
    c,raw,_,writes,_=desk
    profile={'model':MODEL,'kinematics':'bed_y','printable_area':['-90x-90','90x-90','90x90','-90x90'],
             'printable_height':132,'tools':[{'label':'A','offset_mm':[8,-3],'diameter_mm':.8,
             'sensor':'nozzle_2','extruder_id':1},{'label':'B','offset_mm':[-8,3],'extruder_id':0}],
             'controls':['start'],'camera':True}
    core.write_json(core.ROOT/'Runtime/monitor.json',{'version':1,'machines':{'7':profile}})
    raw.update(ipcam=False,chamber_light=None,exhaust_fan_present=False)
    data=c.get('/api/monitor').json()
    m=data['machine']
    assert m['bed']['width']==240 and m['height_mm']==245 and m['kinematics']=='bed_y'
    assert m['tools'][0]['diameter_mm']==.4 and m['tools'][0]['label']=='A'
    assert m['tools'][0]['offset_mm']==[8,-3] and m['tools'][0]['sensor']=='nozzle_2'
    assert not data['camera'] and not data['ticket'] and not writes
    raw.update(current_print='third-party job')
    assert c.get('/api/monitor').json()['machine']['bed']['origin']==[-90,-90]
    assert monitor_profile.describe(raw,'FOREIGN')['bed'] is None


def test_live_position_must_be_explicit_and_in_bounds(desk):
    c,raw,_,writes,_=desk
    for value in ([72,34,21],[501,3,1],[110,140,-3],[1,None,1],['nan',2,3],True,None):
        raw['toolhead_position_mm']=value
        m=c.get('/api/monitor').json()['machine']
        assert m['position_mm']==(value if value==[72,34,21] else None)
    assert not writes


def test_missing_tools_keep_unknowns_unknown():
    m=monitor_profile.describe({'id':8,'nozzles':[]},'NONE')
    assert m['tools']==[] and m['active'] is None and m['bed'] is None
    assert monitor_profile.area(['0x0','0x0','0x0']) is None
    assert monitor_profile.area(['0x0','nAnx2','1x10']) is None


@pytest.mark.parametrize('mismatch',['model','port','backend','printer_id','peer','capability'])
def test_adapter_recheck_on_command(desk,mismatch):
    c,raw,device,writes,_=desk
    ticket=c.get('/api/monitor').json()['ticket']
    f=core.ROOT/'Runtime/private/monitor-bridge.json'
    spec=core.read_json(f)
    if mismatch=='peer':
        device['peer']['bound']=False
    elif mismatch=='capability':
        raw['exhaust_fan_present']=False
    else:
        spec[mismatch]={'model':'other','port':9922,'backend':'http://other','printer_id':3}[mismatch]
        core.write_json(f,spec)
    response=c.post('/api/monitor/control',headers=auth(c),json=dict(ticket=ticket,target='exhaust',action='on'))
    assert response.status_code==409 and not writes


def test_source_guard_on_bad_metadata(tmp_path):
    from monitor_data import sample_plate
    path=tmp_path/'plate.3mf'
    for payload in [sample_plate(layout='<config><plate/><plate/></config>'),
                    sample_plate(model='<!DOCTYPE bad><model/>'),
                    sample_plate(model='<model><build><item objectid="42"/></build></model>')]:
        path.write_bytes(payload)
        src=monitor_plate.Source.checked(path,1,hashlib.sha256(payload).hexdigest())
        with pytest.raises(monitor_plate.ERRORS):
            monitor_plate.glb(src)


def test_only_printed_paths_and_no_invented_chords():
    bed=dict(origin=[-200,-80],width=600,depth=300)
    lines=['; Z_HEIGHT: 2.2','G90','M83','G0 X321 Y2 Z2.2','G1 X330 Y2 E1 F1200',
           'G1 X335 Y4 E-1','G2 X330 Y3 R5 E1','; FEATURE: Sparse infill','G1 X344 Y10 E2',
           '; FEATURE: Support','G91','G1 X1 Y-2 E1']
    cut,moves,truncated=monitor_paths.parse(lines,[True,False,True,True],bed,300)
    assert cut==2.2 and not truncated
    assert [s[6] for s in moves]==[1,0,2,3]
    assert moves[0][:6]==[321,2,2.2,330,2,2.2] and moves[0][7]==20
    assert moves[-1][3:6]==[345,8,2.2]
    assert not monitor_paths.parse(['G91','M83','G1 X10 E1'],[True,False,True,True],bed,300)[1]


def test_mismatched_layer_count_withholds_path(desk):
    c,raw,_,writes,_=desk
    raw.update(total_layers=677)
    row=c.get('/api/monitor').json()
    assert row['job']['height_mm'] is None and not row['job']['segments'] and not writes


def test_camera_uses_only_selected_read_client(desk,monkeypatch):
    from printlab import bambuddy
    import httpx
    _,raw,_,writes,_=desk
    requests=[]
    def handle(request):
        requests.append((request.method,request.url.path))
        return httpx.Response(200,content=b'\xff\xd8\xffmock')
    class Fake:
        def __init__(self):
            self.http=httpx.Client(transport=httpx.MockTransport(handle),base_url='http://test/api/v1/')
        def close(self):
            self.http.close()
    monkeypatch.setattr(bambuddy,'Client',Fake)
    assert read_camera(raw)==b'\xff\xd8\xffmock'
    raw['ipcam']=False
    with pytest.raises(ValueError):
        read_camera(raw)
    assert requests==[('GET','/api/v1/printers/7/camera/snapshot')] and not writes
