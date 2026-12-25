"""Loopback-only Studio fixture for scripts/verify_monitor_browser.cjs.

Run solely inside a fresh disposable workspace. No printer connection or writes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import sys
import time

import uvicorn

from printlab import bambuddy, core, history, monitor, workbench
from printlab.api import app
from printlab import monitor_bridge, monitor_plate
from monitor_data import MODEL, fixture_data, setup

ROOT = core.ROOT


def block_clients(event, args):
    if event == 'socket.connect':
        raise AssertionError('outbound sockets disabled in monitor test server')


def boot():
    if (ROOT == Path(__file__).resolve().parents[2] or not (ROOT/'.monitor-test').is_file()
            or (ROOT/'Runtime').exists() or (ROOT/'Project').exists()):
        raise SystemExit('Refusing a non-empty or unmarked workspace')
    sys.addaudithook(block_clients)
    setup(ROOT)
    events = ROOT/'events.jsonl'
    switches = {'light': 'on', 'exhaust': 'off'}
    export = monitor_plate.glb
    def local_model(source):
        log({'plate':True})
        return export(source)

    def log(event):
        with events.open('a') as f:
            f.write(json.dumps(event)+'\n')
    def current():
        raw, device = fixture_data()
        mode = core.read_json(ROOT/'mode.json',{})
        if mode.get('unrelated'):
            raw['current_print']='external-job'
            raw['current_archive_id']=100
        raw['progress']=mode.get('progress',79)
        raw['state']=mode.get('state','RUNNING')
        raw['layer_num']=mode.get('layer',406)
        if mode.get('fault'):
            raw['hms_errors']=[{'severity':1,'full_code':'1000ABCD'}]
        if mode.get('stale'):
            raw['last_ams_update']=time.time()-95
        raw['connected']=not mode.get('offline')
        raw.update(chamber_light=switches['light']=='on', big_fan2_speed=75 if switches['exhaust']=='on' else 0)
        if mode.get('tools'):
            count=mode['tools']
            raw['nozzles']=[{'nozzle_diameter':.25+i*.15} for i in range(count)]
            raw['temperatures']={'bed':55}
            for i in range(count):
                raw['temperatures']['nozzle' if not i else f'nozzle_{i+1}']=180+i*5
            raw['active_extruder']=mode.get('active',count-1)
        if mode.get('minimal'):
            raw.update(ipcam=False,ams=[],vt_tray=[],chamber_light=None,exhaust_fan_present=False)
        if mode.get('position'):
            raw['toolhead_position_mm']=mode['position']
        if mode.get('preheat'):
            raw['stg_cur']=2
        raw['kinematics']=mode.get('kinematics')
        p=device['printer']
        p.update(job=raw['current_print'],archive_id=raw['current_archive_id'],state=raw['state'])
        p['chamber_light']['state']=switches['light']
        p['exhaust']['state']=switches['exhaust']
        device['peer']['state']='off' if switches['exhaust']=='on' else 'on'
        return raw,device,mode

    def local_bridge(adapter, body=None):
        raw,device,mode=current()
        if body is not None:
            log({'command':body})
            if mode.get('uncertain'):
                raise OSError('simulated upstream failure')
            if not mode.get('pending'):
                target='exhaust' if body['control']=='exhaust' else 'light'
                switches[target]=body['action']
            return dict(ok=True, simulated=False, confirmed=False)
        return device

    def camera_frame(raw):
        log({'camera':True})
        return (ROOT/'camera.jpg').read_bytes()

    monitor.read_printer=lambda: (current()[0], MODEL)
    monitor.camera_frame=camera_frame
    monitor_plate.glb=local_model
    monitor_bridge.request=local_bridge
    bambuddy.device=lambda: dict(state='online', message='isolated printer',printer=bambuddy.sanitize_device(current()[0]))
    bambuddy.inventory=lambda: {}
    bambuddy.reconcile_active_jobs=lambda: None
    history.view=lambda: {'items':[]}
    workbench.recover_operations=lambda: None
    core.list_projects=lambda: []
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
        os.environ['PRINTLAB_STUDIO_PORT']=str(port)
        (ROOT/'port').write_text(str(port))
        sock.listen()
        uvicorn.Server(uvicorn.Config(app,loop='asyncio',log_level='warning',
                       proxy_headers=False)).run(sockets=[sock])


if __name__ == '__main__':
    boot()
