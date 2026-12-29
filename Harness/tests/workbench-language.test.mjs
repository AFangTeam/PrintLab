import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';

const src = new URL('../studio/src/', import.meta.url);
const read = name => readFileSync(new URL(name, src), 'utf8');
const raw = read('ui.en-GB.json');
const dictionary = JSON.parse(raw);

test('default, event, reload, interpolation and fallback', async () => {
  Object.defineProperty(globalThis, "navigator", {configurable:true, value:{language:"zh-CN"}});
  const values = new Map();
  globalThis.localStorage = {getItem: key => values.get(key), setItem: (key, value) => values.set(key, value)};
  globalThis.window = new EventTarget();
  globalThis.document = {documentElement: {}};
  let events = 0;
  window.addEventListener('printlab:language', () => events++);
  const ui = await import('../studio/src/i18n.js');
  assert.equal(ui.getLanguage(), 'zh-CN');
  assert.equal(ui.translateTagLabel('拍摄器材'), '拍摄器材');
  ui.setLanguage('en-GB');
  assert.equal(events, 1);
  assert.equal(document.title, 'PrintLab · Design Studio');
  assert.equal(document.documentElement.lang, 'en-GB');
  assert.equal(values.get('printlab-language'), 'en-GB');
  assert.equal((await import('../studio/src/i18n.js?reload')).getLanguage(), 'en-GB');
  assert.equal(ui.t('{0}/{1}', 'a', 'b'), 'a/b');
  assert.equal(ui.t('已打 {0} 次', 8), '8 prints');
  assert.equal(ui.translateTagLabel('拍摄器材'), 'Photography');
  assert.equal(ui.translateTagLabel('模型'), '模型');
  assert.equal(ui.translateTagLabel('原样保留'), '原样保留');
  assert.equal(ui.formatDuration(3660), '1h 1m');
  assert.equal(ui.formatMonth(new Date(2026,11,1)), 'December 2026');
  assert.equal(ui.nozzleRoute({ams_label:'A1', text:'A1 → 左主喷嘴 1'}), 'A1 → Left main nozzle 1');
  ui.setLanguage('unsupported');
  assert.equal(document.title, 'PrintLab · 设计工作室');
  assert.equal(ui.t('模型'), '模型');
  assert.equal(values.get('printlab-language'), 'zh-CN');
});

test('unique keys, non-empty translations and matching arguments', () => {
  const keys = [...raw.matchAll(/^\s*("(?:[^"\\]|\\.)*")\s*:/gm)].map(m => JSON.parse(m[1]));
  assert.deepEqual(keys, Object.keys(dictionary));
  const args = s => (s.match(/\{\d+\}/g) || []).sort();
  for (const [key,value] of Object.entries(dictionary)) {
    assert.ok(key.trim() && value.trim(), key);
    assert.deepEqual(args(key), args(value), key);
  }
});

test('navigation, safety checks and static translation calls', () => {
  for (const key of ['打印机','模型','项目','收藏','耗材','设置','新想法','存档缩略图','核验设备与材料','暂时不能启动','我确认本次打印板已清洁并空置。','启动打印','提交结果待核对']) {
    assert.match(dictionary[key], /^[A-Za-z]/);
  }
  for (const file of readdirSync(src).filter(f => /\.jsx?$/.test(f))) {
    for (const [,literal] of read(file).matchAll(/\b(?:tr|t)\(("(?:[^"\\]|\\.)*"|'[^']*')/g)) {
      const key = literal.startsWith('"') ? JSON.parse(literal) : literal.slice(1,-1);
      if (/[一-龥]/.test(key)) assert.ok(dictionary[key], file+' '+key);
    }
  }
});

test('monitor diagnostics distinguish service reachability and unverified time', () => {
  assert.match(read('SettingsInfo.jsx'), /tr\("服务可达"\)/);
  assert.match(read('PrinterHome.jsx'), /tr\(r\.message\)/);
  const backend = readFileSync(new URL('../printlab/bambuddy.py', import.meta.url), 'utf8');
  const diagnostics = backend.slice(backend.indexOf('class PrivateConfigDenied'), backend.indexOf('def sanitize_device('));
  assert.match(diagnostics, /def stale_message/);
  for (const [,message] of diagnostics.matchAll(/(?:return |raise (?:PrivateConfigDenied|MissingReadKey)\()"([^"]*[一-龥][^"]*)"/g)) {
    assert.match(dictionary[message], /^[A-Za-z]/, message);
  }
});

test('live status link shows the reported printer model, not a fixed X2D label', () => {
  const source = read('main.jsx');
  assert.doesNotMatch(source, /\bX2D ·/);
  assert.match(source, /\br\.model \|\| 'X2D'/);
});

test('manual choice overrides workspace, workspace overrides browser without persistence', async () => {
  const values = new Map();
  globalThis.localStorage = {getItem:key=>values.get(key), setItem:(key,value)=>values.set(key,value)};
  for (const [locale, expected] of [['en-US','en-GB'],['zh-Hant','zh-CN']]) {
    navigator.language = locale;
    const ui = await import('../studio/src/i18n.js?locale='+locale);
    assert.equal(ui.getLanguage(), expected);
    assert.equal(ui.applyWorkspaceDefaultLanguage('en-GB'), 'en-GB');
    assert.equal(ui.applyWorkspaceDefaultLanguage('auto'), expected);
    assert.equal(values.size, 0);
  }
  const ui = await import('../studio/src/i18n.js?manual');
  ui.setLanguage('zh-CN');
  assert.equal(ui.applyWorkspaceDefaultLanguage('en-GB'), 'zh-CN');
  const reload = await import('../studio/src/i18n.js?manualReload');
  assert.equal(reload.applyWorkspaceDefaultLanguage('en-GB'), 'zh-CN');
});

test('monitor alert and notice messages are translated in PrinterHome', () => {
  const source = read('PrinterHome.jsx');
  assert.match(source, /\{tr\(alert\.message\)\}/);
  for (const key of [
    '设备告警，请检查打印机',
    '设备报告自动换料',
    '检测到疑似炒面，请检查打印质量',
  ]) {
    assert.match(dictionary[key], /^[A-Za-z]/, key);
  }
});
