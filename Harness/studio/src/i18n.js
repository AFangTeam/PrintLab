import english from './ui.en-GB.json' with {type: 'json'};

import {useSyncExternalStore} from 'react';

const defaultLanguage = 'zh-CN';
const englishLanguage = 'en-GB';
const storageKey = 'printlab-language';

function supported(language) {
  return language === englishLanguage ? englishLanguage : defaultLanguage;
}

function valid(value) {
  return value === defaultLanguage || value === englishLanguage;
}

function browserLanguage() {
  return /^zh\b/i.test(globalThis.navigator?.language || '') ? defaultLanguage : englishLanguage;
}

let manual;
try { manual = globalThis.localStorage?.getItem(storageKey); } catch {}
let language = valid(manual) ? manual : browserLanguage();

export function applyWorkspaceDefaultLanguage(next) {
  if (valid(manual)) return language;
  const resolved = valid(next) ? next : browserLanguage();
  return resolved === language ? language : activate(resolved);
}

export function getLanguage() {
  return language;
}

export function setLanguage(next) {
  manual = supported(next);
  try { globalThis.localStorage?.setItem(storageKey, manual); } catch {}
  return activate(manual);
}

function activate(next) {
  language = next;
  syncDocument();
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('printlab:language'));
  return language;
}

function syncDocument() {
  if (typeof document !== 'undefined') {
    document.documentElement.lang = language;
    document.title = t('PrintLab · 设计工作室');
  }
}
syncDocument();

function subscribe(listener) {
  window.addEventListener('printlab:language', listener);
  return () => window.removeEventListener('printlab:language', listener);
}

export function useLanguage() {
  return useSyncExternalStore(subscribe, getLanguage, getLanguage);
}

export function t(message, ...values) {
  const translated = language === englishLanguage && Object.hasOwn(english, message)
    ? english[message]
    : message;
  return values.length
    ? translated.replace(/\{(\d+)\}/g, (token, index) => index < values.length ? String(values[index]) : token)
    : translated;
}

export function nozzleRoute(route) {
  if (!route?.text) return t('喷嘴路线待核实');
  const prefix = `${route.ams_label || route.text.split(" → ")[0]} → `;
  if (!route.text.startsWith(prefix)) return route.text;
  return prefix + t(route.text.slice(prefix.length));
}

const tags = {
  "拍摄器材": "Photography",
  "桌面数码": "Desk Tech",
  "家居壁挂": "Home Mount",
  "宠物": "Pets",
  "工作室": "Studio",
  "磁吸": "Magnetic",
  "壁挂": "Wall Mount",
  "多色": "Multicolor",
  "免支撑": "Support-Free",
  "含五金": "Hardware",
  "已验证好打": "Print Verified",
  "常重打": "Frequent Print",
  "高迭代": "High Iteration",
  "收纳": "Storage",
  "支架": "Stand",
  "家居": "Home",
  "摆件": "Decor",
  "机器人": "Robotics",
  "配件": "Accessory",
  "有配件清单": "Has Parts List",
  "改装": "Mod",
  "转接件": "Adapter",
  "保护壳": "Case",
  "防护": "Protection",
  "托盘": "Tray",
  "夹持": "Clamp",
  "标志": "Badge",
  "卡册": "Card Album",
  "空间复原": "Room Model",
  "握把": "Grip",
  "外部成品": "External Print",
  "充电": "Charging",
  "家具": "Home"
};
export function translateTagLabel(name) {
  return language === englishLanguage && Object.hasOwn(tags, name) ? tags[name] : name;
}

export function formatDate(value, options) {
  return new Date(value).toLocaleString(language, options);
}

export function formatMonth(value) {
  return formatDate(value, {month: 'long', year: 'numeric'});
}

export function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  const minutes = Math.ceil(seconds / 60), hours = Math.floor(minutes / 60);
  if (language === englishLanguage) return [hours && hours + 'h', (!hours || minutes % 60) && minutes % 60 + 'm'].filter(Boolean).join(' ');
  return hours ? `${hours} 小时${minutes % 60 ? ` ${minutes % 60} 分钟` : ''}` : `${minutes} 分钟`;
}
