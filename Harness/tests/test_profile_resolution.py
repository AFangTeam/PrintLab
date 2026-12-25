import importlib.util
import json
from pathlib import Path
import pytest
from printlab import core
from profile_samples import TEMPLATES, profile, studio_profiles

spec=importlib.util.spec_from_file_location('printlab_profile_resolver',Path(__file__).parents[1]/'resolve_bambu_profiles.py')
resolver=importlib.util.module_from_spec(spec);spec.loader.exec_module(resolver)


def put(root,name,**fields):
 p=root/(name+'.json');p.write_text(json.dumps({'name':name,**fields}));return p


def test_inherits_ordered_includes_then_own_values(tmp_path):
 put(tmp_path,'base',machine_start_gcode='M109 S205',field='base')
 put(tmp_path,'start',instantiation='false',machine_start_gcode='M109 S[target]',field='include')
 profile=put(tmp_path,'X2D',inherits='base',include=['start'],field='own')
 output=tmp_path/'candidate'/'machine.json'
 receipt=resolver.write_candidate(profile,output)
 result=json.loads(output.read_text())
 assert result['machine_start_gcode']=='M109 S[target]' and result['field']=='own'
 assert result['name']=='X2D' and 'include' not in result and 'inherits' not in result
 assert len(receipt['source_files'])==3
 assert receipt['output_sha256']==resolver.digest(output)
 with pytest.raises(ValueError,match='already exists'):resolver.write_candidate(profile,output)


def test_missing_or_cyclic_references_fail(tmp_path):
 put(tmp_path,'a',include=['b']);r=resolver.ProfileResolver(tmp_path)
 with pytest.raises(ValueError,match='Missing'):r.resolve('a')
 put(tmp_path,'b',inherits='a');r=resolver.ProfileResolver(tmp_path)
 with pytest.raises(ValueError,match='Cyclic'):r.resolve('a')


def test_installed_candidate_preserves_real_x2d_templates(tmp_path, studio_profiles):
    output = tmp_path / 'candidate/machine.json'
    receipt = resolver.write_candidate(studio_profiles, output)
    data = json.loads(output.read_text(encoding='utf-8'))
    assert {key: data[key] for key in TEMPLATES} == TEMPLATES
    assert 'M109 S205' not in data['machine_start_gcode']
    assert len(receipt['source_files']) == 8
    assert receipt['output_sha256'] == resolver.digest(output)


def test_all_native_candidate_source_hashes_match(tmp_path, studio_profiles):
    sources = [studio_profiles]
    for name in ('material-basic', 'material-red', 'process'):
        folder = studio_profiles.parent.parent / name
        folder.mkdir()
        profile(folder, 'base', setting=1)
        sources.append(profile(folder, name, inherits='base', parameter=2))
    outputs = []
    for source in sources:
        output = tmp_path / 'candidate' / source.name
        resolver.write_candidate(source, output)
        outputs.append(output)
        data = json.loads(output.read_text(encoding='utf-8'))
        receipt = json.loads(output.with_suffix('.sources.json').read_text(encoding='utf-8'))
        assert not data.get('inherits') and not data.get('include')
        assert receipt['output_sha256'] == resolver.digest(output)
        for dependency in receipt['source_files']:
            assert dependency['sha256'] == resolver.digest(Path(dependency['path']))
    assert core.checked_profile_sources(outputs) == {p: p.with_suffix('.sources.json') for p in outputs}


@pytest.mark.parametrize('change', ['included_template', 'parent', 'missing_source', 'output'])
def test_profile_drift_is_rejected_without_rewriting_receipts(tmp_path, studio_profiles, change):
    output = tmp_path / 'candidate/machine.json'
    resolver.write_candidate(studio_profiles, output)
    receipt = output.with_suffix('.sources.json')
    before = receipt.read_bytes()
    assert core.checked_profile_sources([output]) == {output: receipt}
    if change == 'included_template':
        profile(studio_profiles.parent, 'layer_change_gcode', layer_change_gcode='; newer release')
    elif change == 'parent':
        profile(studio_profiles.parent, 'base', machine_start_gcode='; changed base')
    elif change == 'missing_source':
        (studio_profiles.parent / 'base.json').unlink()
    else:
        output.write_bytes(output.read_bytes() + b' ')
    reason = 'differs from its resolved-source manifest' if change == 'output' else 'dependency changed'
    with pytest.raises(core.WorkflowError, match=reason):
        core.checked_profile_sources([output])
    assert receipt.read_bytes() == before
