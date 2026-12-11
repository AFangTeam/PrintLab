import {strict as assert} from 'node:assert';
import {test} from 'node:test';
import {readFileSync, readdirSync} from 'node:fs';
import {changeLanguage, diagnostic, documentTitle, t} from '../studio/src/i18n.js';
import ui from '../studio/src/ui.zh-CN.json' with {type: 'json'};
import diagnostics from '../studio/src/diagnostics.zh-CN.json' with {type: 'json'};

test('every literal UI message has a Chinese translation', () => {
  const source = new URL('../studio/src/', import.meta.url);
  const missing = [];
  for (const file of readdirSync(source).filter(file => /\.jsx?$/.test(file))) {
    const text = readFileSync(new URL(file, source), 'utf8');
    for (const [, literal] of text.matchAll(/\bt\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')/g)) {
      const key = literal[0] === '"' ? JSON.parse(literal) : literal.slice(1, -1).replaceAll("\\'", "'").replaceAll('\\n', '\n');
      if (!Object.hasOwn(ui, key)) missing.push({file, key});
    }
  }
  assert.deepEqual(missing, []);
});

test('catalog translations preserve all variable placeholders', () => {
  const slots = text => Array.from(new Set(text.match(/\{\d+\}/g) || [])).sort();
  for (const dict of [ui, diagnostics.messages, diagnostics.templates]) {
    for (const [message, translation] of Object.entries(dict)) {
      assert.ok(translation.trim(), message);
      assert.deepEqual(slots(translation), slots(message), message);
    }
  }
});

test('switches with storage disabled and preserves user text and paths', () => {
  const notifications = [];
  globalThis.document = {documentElement: {}};
  globalThis.window = {
    get localStorage() { throw new Error('Storage is disabled'); },
    webkit: {messageHandlers: {printlabLanguage: {postMessage: value => notifications.push(value)}}},
  };
  const stock = {path: 'Context/profile.md', title: '使用者的偏好与约束'};
  try {
    changeLanguage('en', {notify: false});
    assert.equal(documentTitle(stock), 'Preferences and constraints');
    assert.equal(documentTitle({...stock, title: '个人记录'}), '个人记录');
    assert.equal(documentTitle({...stock, path: 'Library/Research/note.md'}), stock.title);
    changeLanguage('zh-CN');
    assert.equal(document.documentElement.lang, 'zh-CN');
    assert.equal(documentTitle(stock), stock.title);
    assert.equal(t('Sign in with ChatGPT'), '使用 ChatGPT 登录');
    assert.equal(diagnostic('Create the Mike · Workflow Designer role chat and record its introduction.'),
      '完成 Mike · 工作流设计师 的创建与首次介绍');
    assert.match(t('Deleted “{0}” and its local project files.', 'Test $& {1} 中文'), /Test \$& \{1\} 中文/);
    changeLanguage('unknown');
    assert.equal(t('Sign in with ChatGPT'), 'Sign in with ChatGPT');
    assert.deepEqual(notifications, ['zh-CN', 'en']);
  } finally {
    delete globalThis.window;
    delete globalThis.document;
  }
});
