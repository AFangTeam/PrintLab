"""Synthetic display data only. No printer setup, credentials or dispatchable job."""
import hashlib
import io
import json
import math
import time
import zipfile

from printlab import core, monitor_bridge

JID='J20000101-000000-sample'
TASK='checked-00000000-0000-4000-8000-000000000000-'+JID
MODEL='DEMO'
PROFILE=dict(printer_model=MODEL, nozzle_diameter=['0.4','0.6'], physical_extruder_map=['1','0'],
             printable_area=['0x0','240x0','240x220','0x220'], printable_height='245',
             filament_colour=['#E1BB92'])


def fixture_data():
    raw = dict(id=7, connected=True, state='RUNNING', current_print=TASK, progress=79,
               layer_num=406, total_layers=675, remaining_time=69, current_archive_id=99,
               current_plate_id=1, last_ams_update=time.time(), awaiting_plate_clear=True,
               stg_cur=0, temperatures=dict(nozzle=220, nozzle_target=220, nozzle_2=209,
               nozzle_2_target=210, bed=60, bed_target=60, chamber=32), tray_now=2,
               nozzles=[dict(nozzle_diameter='0.4'),dict(nozzle_diameter='0.6')],
               hms_errors=[], ams=[dict(id=0, tray=[dict(id=2, state=3, tray_type='PLA',
               tray_color='E1C1A6FF', remain=89, tag_uid='secret-uid')])],
               vt_tray=[dict(id=255, tray_info_idx='TEST', tray_type='PLA', remain=0)],
               active_extruder=1, extruder_slots={'1': {'ams_id': 0, 'slot_id': 2, 'has_filament': True}},
               chamber_light=True, exhaust_fan_present=True, big_fan2_speed=0, ipcam=True,
               access_code='secret-code')
    snapshot = dict(ok=True, checked_at=time.time(), printer=dict(
        online=True, fresh=True, state='RUNNING', job=TASK, archive_id=99,
        chamber_light=dict(state='on', controllable=True),
        exhaust=dict(state='off', speed=0, controllable=True)),
        peer=dict(bound=True, online=True, controllable=True, state='on'),
        unrelated={'key':'secret-appliance'})
    return raw, snapshot


def sample_plate(profile=None, gcode=None, *, layout=None, model=None):
    # The synthetic package lacks any startup, heating or dispatch instructions.
    profile = profile or PROFILE
    sections = 48
    points, faces = [], []
    for radius,z in [(45,0),(45,135),(40,135),(40,0)]:
        for i in range(sections):
            angle = math.tau*i/sections
            points.append((radius*math.cos(angle),radius*math.sin(angle),z))
    for loop in range(4):
        for i in range(sections):
            a,b=loop*sections,(loop+1)%4*sections
            j=(i+1)%sections
            faces.extend([(a+i,a+j,b+i),(b+i,a+j,b+j)])
    vertices=''.join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z}"/>' for x,y,z in points)
    triangles=''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a,b,c in faces)
    model = model or ('<model unit="millimeter"><resources><object id="1"><mesh>'
            f'<vertices>{vertices}</vertices><triangles>{triangles}</triangles>'
            '</mesh></object></resources><build><item objectid="1" '
            'transform="1 0 0 0 1 0 0 0 1 120 110 0"/></build></model>')
    layout = layout or '<config><plate><metadata key="plater_id" value="1"/></plate></config>'
    if gcode is None:
        # Closed circular wall and a short internal test path for replay.
        gcode='M83\nG90\n'+''.join(f'; CHANGE_LAYER\n; Z_HEIGHT: {i/5}\nG0 X165 Y110 Z{i/5}\n'
              '; FEATURE: Outer wall\nG3 I-45 J0 E4 F4800\nG0 X164 Y110\n'
              '; FEATURE: Sparse infill\nG3 I-44 J0 E4 F2100\n'
              '; FEATURE: Support\nG0 X162 Y110\nG2 I-42 J0 E4 F2400\n'
              for i in range(1,676))
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('3D/3dmodel.model',model)
        z.writestr('Metadata/model_settings.config',layout)
        z.writestr('Metadata/project_settings.config',json.dumps(profile))
        z.writestr('Metadata/plate_1.gcode',gcode)
    return out.getvalue()


def setup(root):
    core.write_json(root/'Runtime/config.json',dict(printer_id=7, bambuddy_url=monitor_bridge.DEFAULT_BACKEND))
    core.write_json(root/'Runtime/private/monitor-bridge.json',dict(
        printer_id=7, backend=monitor_bridge.DEFAULT_BACKEND, model=MODEL,
        controls=['light','exhaust'], port=9911, exhaust_peer='peer'))
    project=root/'Project/P001-stand'
    core.write_json(project/'project.json',dict(id='P001',name='机架验收模型',current_revision='v005'))
    folder=project/'Print'/JID
    payload=sample_plate()
    digest=hashlib.sha256(payload).hexdigest()
    core.write_json(folder/'job.json',dict(id=JID,project_id='P001',revision='v002',plate=1,
        artifact='job.gcode.3mf',artifact_sha256=digest,printer_id=7,sliced_printer_model=MODEL))
    core.write_json(folder/'dispatch.json',dict(job_id=JID,transport='bambu_native',remote_task=TASK))
    (folder/'job.gcode.3mf').write_bytes(payload)
    return folder
