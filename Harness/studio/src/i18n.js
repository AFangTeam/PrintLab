import english from './ui.en-GB.json' with {type: 'json'};

const defaultLanguage = 'zh-CN';
const englishLanguage = 'en-GB';
const storageKey = 'printlab-language';

function supported(language) {
  return language === englishLanguage ? englishLanguage : defaultLanguage;
}

function storedLanguage() {
  try {
    return supported(globalThis.localStorage?.getItem(storageKey));
  } catch {
    return defaultLanguage;
  }
}

let language = storedLanguage();

export function getLanguage() {
  return language;
}

export function setLanguage(next) {
  language = supported(next);
  if (typeof document !== 'undefined') {
    document.documentElement.lang = language;
    document.title = t('PrintLab · 设计工作室');
  }
  try {
    globalThis.localStorage?.setItem(storageKey, language);
  } catch {
    // The current tab can still change language when storage is unavailable.
  }
  return language;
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
  if (!route?.text || !route.ams_label) return t('喷嘴路线待核实');
  const prefix = `${route.ams_label} → `;
  if (!route.text.startsWith(prefix)) return route.text;
  return prefix + t(route.text.slice(prefix.length));
}
