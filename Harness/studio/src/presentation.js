import {t as tr, formatDuration} from './i18n.js';
export function trustedBambuddyOrigin(referrer, currentOrigin) {
  try {
    const parent = new URL(referrer), current = new URL(currentOrigin);
    const localParent = ['localhost', '127.0.0.1'].includes(parent.hostname);
    if (!['http:', 'https:'].includes(parent.protocol) || parent.port !== '8017') return null;
    return parent.hostname === current.hostname || localParent ? parent.origin : null;
  } catch { return null; }
}
export const estimateDuration = formatDuration;
export function estimateWeight(grams) {
  return typeof grams === 'number' && Number.isFinite(grams) && grams >= 0 ? `${Number(grams.toFixed(2))} g` : null;
}

// A product name or spool family alone cannot establish the user's actual RGB.
export function materialDisplayColor(material = {}) {
  const name = material?.color_name || tr("颜色待记录");
  const stored = [material?.rgba, material?.color_hex, material?.color]
    .find(value => typeof value === 'string' && /^#?[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$/.test(value));
  return {hex: stored ? '#' + stored.replace('#', '').slice(0, 6) : null, name};
}

// Packaging labels stay in English; Chinese can be a secondary explanation.
export function materialEnglishLabel(material) {
  if (material.english_label) return material.english_label;
  const brand = material.brand || 'Brand not identified';
  const materialName = material.material || material.tray_type || 'Material not identified';
  const subtype = material.subtype;
  const family = !subtype || materialName.toLowerCase().includes(subtype.toLowerCase()) ? materialName : `${materialName} ${subtype}`;
  return `${brand} ${family} — ${material.color_name || 'Color not identified'}`;
}
export function deviceRemainingLabel(slot) {
  const value = slot.reported_remaining_percent;
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 100) return tr("设备余量未知");
  return tr("{0} {1}% · 可能滞后", slot.fresh ? '设备报告' : '上次设备报告', value);
}
export function inventoryRemainingLabel(material) {
  const grams = material.estimated_remaining_weight ?? material.remaining_weight;
  const percent = material.estimated_remaining_percent ?? material.remaining_percent;
  if (typeof grams !== 'number' || !Number.isFinite(grams) || grams < 0) return tr("账面估算不可用");
  const pct = typeof percent === 'number' && Number.isFinite(percent) ? ` / ${Number(percent.toFixed(1))}%` : '';
  return tr("台账估算 {0} g{1}", Number(grams.toFixed(1)), pct);
}
