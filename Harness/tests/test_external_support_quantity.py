"""Offline tests only. Never connect to printers."""
import pytest
from printlab import prepared


def support(**overrides):
    return dict({'slot': 255, 'slot_label': '右辅外挂', 'extruder': 0, 'support_only': True,
                 'filament_id': 2, 'required_grams': 1.17, 'profile_id': 'GFS05'}, **overrides)


def quantities(rows, live_profile='GFS05'):
    state = {'id': 1, 'vt_tray': [{'id': 255, 'tray_info_idx': live_profile, 'remain': 0}]}
    return prepared.quantity_checks(rows, state, [], [])


def test_only_identified_right_support_omits_amount():
    main = support(slot=5, filament_id=1, extruder=1, support_only=False, profile_id='GFG03')
    a, b = quantities([main, support()])
    assert a['sufficient'] is False and a['reserve_grams'] == 10
    assert b['quantity_basis'] == 'external_support_not_checked'
    assert b['sufficient'] is None and b['required_grams'] == 1.17
    assert all(b[k] is None for k in ('reserve_grams', 'estimated_available_grams', 'reported_remaining_percent'))
    assert not b['measured'] and '目视' not in b['message'] and 'GFS05' in b['message']


@pytest.mark.parametrize('change', [{'slot': 254}, {'extruder': 1}, {'support_only': False}, {'profile_id': 'PLA'}])
def test_other_bindings_still_fail_on_unknown_amount(change):
    assert quantities([support(**change)])[0]['sufficient'] is False


def test_mixed_or_unverified_bindings_do_not_get_the_exception():
    assert quantities([support()], live_profile='')[0]['sufficient'] is False
    assert quantities([support(), support(filament_id=3, support_only=False)])[0]['sufficient'] is False
