import ui from './ui.zh-CN.json' with {type: 'json'};
import diagnostics from './diagnostics.zh-CN.json' with {type: 'json'};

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
    if (match) return format(translation, match.slice(1).map(value => Object.hasOwn(diagnostics.messages, value) ? diagnostics.messages[value] : value));
  }
  return message;
}

// Translate only known stock titles on their original template paths. A
// renamed file or user-authored heading must survive a language change.
const documentNames = {
  'Library/Devices/X2D/device.json': ['device', 'Device record'],
  'Library/Devices/X2D/installed.md': ['本机设备', 'Local printer configuration'],
  'Library/Materials/README.md': ['材料与装槽', 'Materials and filament slots'],
  'Library/Publishing/README.md': ['使用者作品的发布准备', 'Preparing a project for publication'],
  'Library/References/README.md': ['灵感收藏', 'Saved references'],
  'Library/References/favorites.json': ['favorites', 'Favorites'],
  'Library/Shopping/README.md': ['共享配件清单', 'Shared parts list'],
  'Library/Taste/README.md': ['选图与偏好', 'Design selections and preferences'],
  'Context/agent-policy.json': ['agent-policy', 'Agent settings'],
  'Context/cad-master-design.md': ['Master geometry and shared-source test pieces'],
  'Context/image-to-print.md': ['Appearance design and function-first styling'],
  'Context/lessons.md': ['Portable fabrication lessons'],
  'Context/official-studio-dispatch.md': ['Official Bambu Studio dispatch'],
  'Context/profile.md': ['使用者的偏好与约束', 'Preferences and constraints'],
  'Context/taste.md': ['设计偏好', 'Design preferences'],
  'Context/team.md': ['我的 PrintLab 队伍', 'My PrintLab team'],
  'Context/workflow.md': ['From an idea to a physical object'],
  'Context/x2d-final-review.md': ['Final manufacturing review'],
};

export function documentTitle(doc) {
  const names = documentNames[doc.path];
  return names && names[0] === doc.title ? t(names.at(-1)) : doc.title;
}
