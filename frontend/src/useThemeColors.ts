import {useEffect, useState} from 'react';

// The theme's colours as values, for canvases that cannot use CSS variables. They are read from the
// document's tokens and read again when the theme changes (a chosen theme sets data-theme on the
// root; following the system follows prefers-color-scheme).
const NAMES = {
  ink: '--ink-strong',
  muted: '--ink-muted',
  label: '--ink-label',
  faint: '--ink-faint',
  line: '--line',
  lineStrong: '--line-strong',
  surface: '--surface-2',
  canvas: '--canvas',
  signal: '--signal',
  cobalt: '--cobalt',
} as const;
export type ThemeColors = Record<keyof typeof NAMES, string>;

function read(): ThemeColors {
  const style = getComputedStyle(document.documentElement);
  return Object.fromEntries(
    Object.entries(NAMES).map(([key, name]) => [
      key,
      style.getPropertyValue(name).trim() || '#888888',
    ]),
  ) as ThemeColors;
}

export function useThemeColors(): ThemeColors {
  const [colors, setColors] = useState(read);
  useEffect(() => {
    const update = () => setColors(read());
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
    let query: MediaQueryList | null = null;
    try {
      query = matchMedia('(prefers-color-scheme: dark)');
      query.addEventListener?.('change', update);
    } catch {
      // no media queries: the theme is whatever was read
    }
    return () => {
      observer.disconnect();
      query?.removeEventListener?.('change', update);
    };
  }, []);
  return colors;
}

// A hex colour with an alpha, "#rrggbb" + 0..1, for strokes drawn faint.
export function withAlpha(hex: string, alpha: number): string {
  const m = hex.match(/^#([0-9a-f]{6})$/i);
  if (!m) return hex;
  return `#${m[1]}${Math.round(Math.max(0, Math.min(1, alpha)) * 255)
    .toString(16)
    .padStart(2, '0')}`;
}

// From grey to the signal red as a live rate goes from 0 to 1.
export function rateColor(rate: number, colors: Pick<ThemeColors, 'faint' | 'signal'>): string {
  const t = Math.max(0, Math.min(1, rate));
  const rgb = (hex: string) => {
    const m = hex.match(/^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i);
    return m ? m.slice(1).map((h) => parseInt(h, 16)) : [128, 128, 128];
  };
  const a = rgb(colors.faint);
  const b = rgb(colors.signal);
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * t)).join(',')})`;
}
