export const hasCodexTerminal = window.printlabCodex === true &&
  !!window.webkit?.messageHandlers?.printlabCodex;

export const hasNativeShell = !!window.webkit?.messageHandlers?.printlabLanguage &&
  !!window.webkit?.messageHandlers?.printlabTheme;

export function storedTheme() {
  try {
    const value = window.printlabTheme ?? window.localStorage.getItem('printlab-theme');
    return value === 'dark' ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

export function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem('printlab-theme', theme);
  } catch {
    // Native preferences still work when browser storage is unavailable.
  }
  if (window.printlabTheme !== theme) {
    window.webkit?.messageHandlers?.printlabTheme?.postMessage(theme);
    window.printlabTheme = theme;
  }
}
