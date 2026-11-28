/**
 * Design tokens — neutral, conventional light theme ("boring on purpose").
 * Standard chat-app patterns: white canvas, gray bubbles, one restrained blue.
 */

export const theme = {
  bg: '#FFFFFF',
  surface: '#FFFFFF',
  surfaceAlt: '#F8F9FA',
  bubbleBot: '#F1F3F5',
  bubbleUser: '#1971C2',
  border: '#E9ECEF',
  text: '#212529',
  textDim: '#868E96',
  textStrong: '#495057',
  accent: '#1971C2',
  accentText: '#FFFFFF',
  ok: '#2F9E44',
  danger: '#E03131',
  white: '#FFFFFF',
  radius: 10,
  spacing: 12,
} as const;

export function formatIDR(amount: number): string {
  const sign = amount < 0 ? '-' : '';
  const digits = Math.abs(Math.round(amount)).toString();
  return `${sign}Rp ${digits.replace(/\B(?=(\d{3})+(?!\d))/g, '.')}`;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** '2026-12-20' → 'Sun, 20 Dec 2026' (parsed as plain calendar date, no TZ drift). */
export function formatDate(iso: string): string {
  const [y, m, d] = iso.split('-').map((n) => parseInt(n, 10));
  if (!y || !m || !d) return iso;
  const dt = new Date(y, m - 1, d);
  return `${DAYS[dt.getDay()]}, ${d} ${MONTHS[m - 1]} ${y}`;
}

export function dateRange(pickup: string, ret: string): string {
  return `${formatDate(pickup)} → ${formatDate(ret)}`;
}
