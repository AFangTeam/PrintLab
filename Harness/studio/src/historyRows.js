export const failureReason = row => typeof row?.failure_reason === 'string' ? row.failure_reason.trim() : '';

export function filterHistoryRows(rows, filter, query) {
  const term = query.trim().toLowerCase();
  return (rows || []).filter(r => (
    filter === 'all' ||
    filter === 'external' && r.origin === 'external' ||
    filter === 'linked' && r.origin === 'linked_project' ||
    filter === 'issues' && (['failed', 'cancelled', 'unresolved'].includes(r.status) || Boolean(failureReason(r)))
  ) && [r.name, r.project_name, r.project_id, r.archive_id, failureReason(r)].join(' ').toLowerCase().includes(term));
}
