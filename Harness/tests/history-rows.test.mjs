import assert from 'node:assert/strict';
import {test} from 'node:test';
import {failureReason, filterHistoryRows} from '../studio/src/historyRows.js';

const failed = {id: 'run-45', status: 'failed', name: '模型', origin: 'external', archive_id: 45, failure_reason: '  [0500-0200-0003-000A] '};
const archived = {id: 'archive-44', status: 'archived', name: '模型', origin: 'external', archive_id: 44, failure_reason: 'File sliced for a 0.4mm nozzle'};
const completed = {id: 'archive-46', status: 'completed', name: '完成件', project_name: '项目', project_id: 'P001', origin: 'external', archive_id: 46, failure_reason: null};
const linked = {id: 'run-47', status: 'completed', name: '作品', project_name: '作品', origin: 'linked_project', archive_id: 47, failure_reason: ''};

test('failureReason only keeps non-empty strings', () => {
  assert.equal(failureReason(failed), '[0500-0200-0003-000A]');
  assert.equal(failureReason(completed), '');
  assert.equal(failureReason({failure_reason: ['x']}), '');
  assert.equal(failureReason({failure_reason: '   '}), '');
});

test('search finds records by failure reason', () => {
  assert.deepEqual(filterHistoryRows([failed, archived, completed], 'all', '0500-0200').map(r => r.id), ['run-45']);
  assert.deepEqual(filterHistoryRows([failed, archived, completed], 'all', '0.4MM').map(r => r.id), ['archive-44']);
  assert.deepEqual(filterHistoryRows([failed, completed], 'all', 'P001').map(r => r.id), ['archive-46']);
  assert.equal(filterHistoryRows([failed, archived, completed], 'all', '').length, 3);
});

test('Failed / Unverified includes records with a reason and failed statuses', () => {
  const cancelled = {id: 'run-48', status: 'cancelled', name: '取消', failure_reason: null};
  assert.deepEqual(filterHistoryRows([failed, archived, completed, cancelled, linked], 'issues', '').map(r => r.id),
    ['run-45', 'archive-44', 'run-48']);
  assert.deepEqual(filterHistoryRows([failed, archived], 'issues', 'nozzle').map(r => r.id), ['archive-44']);
});

test('external and linked filters keep their existing meaning', () => {
  assert.deepEqual(filterHistoryRows([failed, completed, linked], 'external', '').map(r => r.id), ['run-45', 'archive-46']);
  assert.deepEqual(filterHistoryRows([failed, completed, linked], 'linked', '').map(r => r.id), ['run-47']);
  assert.deepEqual(filterHistoryRows(null, 'all', ''), []);
});
