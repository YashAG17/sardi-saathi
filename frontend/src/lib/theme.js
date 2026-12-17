// Day (light) or night (dark) look. Day is the default; the choice is remembered on this device.
import { useEffect, useState } from 'react';

const KEY = 'sardi.theme';
export const currentTheme = () => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');

function apply(theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0b1729' : '#f4efe6');
  try { localStorage.setItem(KEY, theme); } catch { /* private mode */ }
  window.dispatchEvent(new CustomEvent('sardi:theme', { detail: theme }));
}

export function useTheme() {
  const [theme, setTheme] = useState(currentTheme);
  useEffect(() => {
    const on = (e) => setTheme(e.detail);
    window.addEventListener('sardi:theme', on);
    return () => window.removeEventListener('sardi:theme', on);
  }, []);
  return [theme, () => apply(theme === 'dark' ? 'light' : 'dark')];
}

/** Greeting for the hero, by theme and hour (night mode always says good night). */
export function greeting(theme, hour = new Date().getHours()) {
  if (theme === 'dark') return hour >= 4 && hour < 12 ? 'Thandi subah, Jaipur' : 'Shubh raatri, Jaipur';
  return hour < 12 ? 'Suprabhat, Jaipur' : hour < 17 ? 'Namaste, Jaipur' : 'Shubh sandhya, Jaipur';
}
