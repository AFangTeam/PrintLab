import {t} from './i18n';
export async function requestJson(url, options) {
  const response = await fetch(url, {cache: 'no-store', ...options});
  let data = {};
  try { data = await response.json(); } catch {}
  if (!response.ok) {
    throw new Error(data.detail || data.message || data.error || t("Request failed ({0})", response.status));
  }
  return data;
}
