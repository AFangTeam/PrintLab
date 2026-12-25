// Desktop permissions belong only to jobs explicitly using Studio.
export const needsStudioSenderSetup = items => Array.isArray(items) && items.some(item => item.transport === 'bambu_studio');

// Accept the earlier read-only report shape when a running service still serves it.
export const isExternalSupport = m => m?.slot === 255 && m.extruder === 0 &&
  ['external_support_not_checked','external_support_spool_no_rfid_visual_confirm_required'].includes(m.quantity_basis);
