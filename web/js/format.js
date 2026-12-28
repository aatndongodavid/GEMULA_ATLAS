import { session } from './api.js';

const cache = new Map();
const formatter = (key, make) => cache.get(key) || cache.set(key, make()).get(key);
const number = (digits) => formatter('n' + digits, () => new Intl.NumberFormat('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits }));
const dates = (options) => formatter(JSON.stringify(options), () => new Intl.DateTimeFormat('fr-FR', options));

// Espace insécable normale : l'espace fine se voit à peine dans les gros chiffres
export const num = (v, digits = 0) => number(digits).format(v ?? 0).replace(/\u202f/g, '\u00a0');
export const money = (v) => `${num(v, session.data?.decimals ?? 0)}\u00a0${session.data?.settings.currency ?? ''}`;
export const compact = (v) => formatter('c', () => new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 })).format(v);
export const percent = (v) => `${v > 0 ? '+' : ''}${num(v, 1)}\u00a0%`;
export const plural = (n, one, many = one + 's') => `${num(n)} ${n < 2 ? one : many}`;

export const parseDay = (iso) => { const [y, m, d] = iso.slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); };
export const isoDay = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
export const addDays = (date, n) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + n);
export const day = (iso) => (iso ? dates({ day: 'numeric', month: 'short', year: 'numeric' }).format(parseDay(iso)) : '–');
export const shortDay = (iso) => dates({ day: 'numeric', month: 'short' }).format(parseDay(iso));
export const longDay = (date) => { const text = dates({ weekday: 'long', day: 'numeric', month: 'long' }).format(date); return text[0].toUpperCase() + text.slice(1); };
export const month = (ym) => dates({ month: 'short', year: '2-digit' }).format(parseDay(ym + '-01'));
// Horodatages SQLite : en temps universel
export const stamp = (sql) => new Date(sql.replace(' ', 'T') + 'Z');
export const time = (date) => dates({ hour: '2-digit', minute: '2-digit' }).format(date);
export const dateTime = (sql) => (sql ? `${dates({ day: 'numeric', month: 'short' }).format(stamp(sql))} à ${time(stamp(sql))}` : 'Jamais');
export const normalize = (s) => String(s ?? '').toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
