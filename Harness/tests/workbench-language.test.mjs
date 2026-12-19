import assert from 'node:assert/strict';
import test from 'node:test';
import {getLanguage, nozzleRoute, setLanguage, t} from '../studio/src/i18n.js';
import {deviceRemainingLabel, estimateDuration} from '../studio/src/presentation.js';

test('the English workbench translates display labels and preserves their values', () => {
  assert.equal(setLanguage('en-GB'), 'en-GB');
  assert.equal(t('设备与材料'), 'Devices & Materials');
  assert.equal(t('{0} 模型预览', '模型 {0}'), 'Model preview of 模型 {0}');
  assert.equal(t('我的自定义项目'), '我的自定义项目');
  assert.equal(estimateDuration(3900), '1 h 5 min');
  assert.equal(deviceRemainingLabel({fresh: true, reported_remaining_percent: 80}), 'Printer reported 80% · May be out of date');
  assert.equal(nozzleRoute({ams_label: 'AMS A', text: 'AMS A → 左主喷嘴 1'}), 'AMS A → Left main nozzle 1');

  assert.equal(setLanguage('unsupported'), 'zh-CN');
  assert.equal(getLanguage(), 'zh-CN');
  assert.equal(t('设备与材料'), '设备与材料');
  assert.equal(estimateDuration(3900), '1 小时 5 分钟');
});
