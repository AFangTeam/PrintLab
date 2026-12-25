"""Offline regression inputs. These are partial metadata samples, never print files."""
import json
import zipfile
from pathlib import Path

import pytest

from printlab import core, slicer_guard


TEMPLATES = {
    'machine_start_gcode': '; X2D start gcode\nM109 S[target]',
    'machine_end_gcode': '; end fixture',
    'change_filament_gcode': '; material fixture',
    'layer_change_gcode': '; layer fixture',
    'time_lapse_gcode': '; camera fixture',
}


def profile(directory, name, **values):
    path = directory / (name + '.json')
    path.write_text(json.dumps({'name': name, **values}), encoding='utf-8')
    return path


@pytest.fixture
def studio_profiles(tmp_path, monkeypatch):
    """One nested base and five includes, like a resolved native machine preset."""
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    profiles = tmp_path / 'Studio resources' / 'profiles'
    machine = profiles / 'BBL' / 'machine'
    machine.mkdir(parents=True)
    profile(machine, 'base', machine_start_gcode='M109 S205')
    profile(machine, 'model', inherits='base', printer_model='Bambu Lab X2D')
    for name, template in TEMPLATES.items():
        profile(machine, name, instantiation='false', **{name: template})
    path = profile(machine, 'Bambu Lab X2D 0.4 nozzle', inherits='model', include=list(TEMPLATES))
    core.write_json(tmp_path / 'Runtime' / 'config.json', {'slicer_profiles_path': str(profiles)})
    return path


def startup_sample(path: Path, *, load=True, custom=False, header='2,1,2',
                   group='2', target=210):
    # Archive settings and the simulated Studio installation are independent.
    settings = {**TEMPLATES, 'printer_model': 'Bambu Lab X2D', 'filament_type': ['PLA'],
                'nozzle_temperature_initial_layer': [220], 'nozzle_temperature': [220]}
    metadata = None
    # Preserve the original incident's command boundary, including the misleading comments.
    gcode = '; M620 S0A T0 M621 S0A\n' * 941
    if load:
        gcode += 'M620 S0A\nT0\nM621 S0A\n'
    gcode += 'M109 S220\n; CHANGE_LAYER\n'
    if custom:
        # The plate overrides the global auto grouping. One-based extruder IDs
        # 2,1,2 correspond to physical nozzle indices 0,1,0 in these settings.
        settings.update(filament_type=['PLA', 'PETG', 'PLA'], filament_map=[1, 1, 1],
                        physical_extruder_map=[1, 0], nozzle_temperature=[220, 245, 210],
                        nozzle_temperature_initial_layer=[220, 245, 210])
        gcode = f'; filament_map = {header}\n' + gcode + f'M620.17 T1 S245 L1\nM620.17 T0 S{target} L2\n'
        metadata = ('<config><plate><metadata key="index" value="1"/>'
                    '<metadata key="filament_maps" value="2 1 2"/>'
                    f'<nozzle id="0" extruder_id="{group}"/><nozzle id="1" extruder_id="1"/>'
                    '<filament id="1" group_id="0"/><filament id="2" group_id="1"/>'
                    '<filament id="3" group_id="0"/></plate></config>')
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('Metadata/project_settings.config', json.dumps(settings))
        archive.writestr('Metadata/plate_1.gcode', gcode)
        if metadata:
            archive.writestr('Metadata/slice_info.config', metadata)
    return path
