import {t as tr} from './i18n.js';
export async function requestJson(url, options) {
  const response = await fetch(url, {cache: 'no-store', ...options});
  let data = {};
  try { data = await response.json(); } catch {}
  if (!response.ok) {
    throw new Error(tr(data.detail || data.message || data.error || tr("请求失败 ({0})", response.status)));
  }
  return data;
}
