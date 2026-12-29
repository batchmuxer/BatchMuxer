export type Theme = 'dark' | 'light';

export function readTheme(): Theme {
  try {
    return localStorage.getItem('batchmuxer-theme') === 'light' ? 'light' : 'dark';
  } catch {
    return 'dark';
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem('batchmuxer-theme', theme);
  } catch {
    // The current window can still change theme when storage is unavailable.
  }
}
