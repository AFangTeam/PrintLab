import ui from './ui.zh-CN.json';
import diagnostics from './diagnostics.zh-CN.json';

const storageKey = 'printlab-language';
const chinese = 'zh-CN';

function storedLanguage() {
  if (typeof window === 'undefined') return 'en';
  if (window.printlabLanguage === 'en' || window.printlabLanguage === chinese) {
    return window.printlabLanguage;
  }
  try {
    return window.localStorage.getItem(storageKey);
  } catch {
    return 'en';
  }
}

let language = storedLanguage() === chinese ? chinese : 'en';

export function getLanguage() {
  return language;
}

export function changeLanguage(next, {notify = true} = {}) {
  language = next === chinese ? chinese : 'en';
  document.documentElement.lang = language;
  document.title = t('PrintLab · Design Studio');
  try {
    window.localStorage.setItem(storageKey, language);
  } catch {
    // Some embedded and private browsing sessions prohibit local storage.
  }
  if (notify) window.webkit?.messageHandlers?.printlabLanguage?.postMessage(language);
  return language;
}

function format(message, values) {
  return values.length ? message.replace(/\{(\d+)\}/g, (_, index) => String(values[index])) : message;
}

export function t(message, ...values) {
  const translated = language === chinese && Object.hasOwn(ui, message) ? ui[message] : message;
  return format(translated, values);
}

const diagnosticPatterns = Object.entries(diagnostics.templates).map(([source, translation]) => {
  const pattern = source.split(/\{\d+\}/)
    .map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('(.+?)');
  return [new RegExp('^' + pattern + '$'), translation];
});

export function diagnostic(message) {
  if (language !== chinese || typeof message !== 'string') return message;
  if (Object.hasOwn(diagnostics.messages, message)) return diagnostics.messages[message];
  for (const [pattern, translation] of diagnosticPatterns) {
    const match = message.match(pattern);
    if (match) return format(translation, match.slice(1));
  }
  return message;
}
