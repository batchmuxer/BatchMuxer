export const themeLabels = { classic: 'Classic (Qt Fusion)', dark: 'Dark', light: 'Light' } as const;
export type Theme = keyof typeof themeLabels;

export function readTheme(): Theme {
  try {
    const saved = localStorage.getItem('batchmuxer-theme');
    return saved === 'light' || saved === 'dark' ? saved : 'classic';
  } catch {
    return 'classic';
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  const color = getComputedStyle(document.documentElement).getPropertyValue('--header').trim();
  if (color) document.querySelector('meta[name="theme-color"]')?.setAttribute('content', color);
  try {
    localStorage.setItem('batchmuxer-theme', theme);
  } catch {
    // The current window can still change theme when storage is unavailable.
  }
}
