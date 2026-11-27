/** Design tokens: dark tropical theme for Easy Rent Bali. */

export const theme = {
  bg: '#0B1220',
  surface: '#121D31',
  surfaceAlt: '#18273F',
  border: '#263752',
  userBubble: '#2563EB',
  botBubble: '#121D31',
  text: '#EAF0F9',
  textDim: '#8FA1BD',
  accent: '#F59E0B',
  accentText: '#201503',
  ok: '#34D399',
  danger: '#F87171',
  white: '#FFFFFF',
  radius: 16,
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
