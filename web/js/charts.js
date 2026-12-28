// Graphiques SVG : courbes, aires d'incertitude et barres empilées, avec lecture au survol et au clavier.
import { compact } from './format.js';
import { h } from './ui.js';

const NS = 'http://www.w3.org/2000/svg';
const s = (tag, attrs, text) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
};
function ticks(max, count = 4) {
  if (max <= 0) return [0, 1];
  const raw = max / count, base = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * base).find((v) => v >= raw);
  return Array.from({ length: Math.ceil(max / step - 1e-9) + 1 }, (_, i) => i * step);
}

/* series : [{ name, color, values, dash, area }] ; band : { name, color, low, high }
   kind : 'line' | 'bar' ; labels : textes courts ; titles : textes de l'infobulle */
export function chart({ label, kind = 'line', labels, titles = labels, series, band, format, height = 240, table = true }) {
  const host = h('div', { class: 'chart', tabindex: '0', role: 'img', 'aria-label': label });
  const tip = h('div', { class: 'charttip', hidden: true });
  const n = labels.length;
  const top = Math.max(...labels.map((_, i) => Math.max(band?.high[i] ?? 0, kind === 'bar'
    ? series.reduce((t, x) => t + (x.values[i] ?? 0), 0) : Math.max(...series.map((x) => x.values[i] ?? 0)))));
  const grid = ticks(top), max = grid.at(-1);
  let width = 0, x, current = -1, cross;

  const draw = () => {
    const left = 46, right = 8, up = 10, down = 26, w = width - left - right, plot = height - up - down;
    const y = (v) => up + plot * (1 - v / max);
    x = kind === 'bar' ? (i) => left + (w * (i + .5)) / n : (i) => left + (n > 1 ? (w * i) / (n - 1) : w / 2);
    const svg = s('svg', { height, viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true' });
    for (const t of grid) {
      svg.append(s('line', { class: 'gridline', x1: left, x2: width - right, y1: y(t), y2: y(t) }),
        s('text', { x: left - 8, y: y(t) + 4, 'text-anchor': 'end' }, compact(t)));
    }
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(w / (kind === 'bar' ? 58 : 76)))));
    for (let i = 0; i < n; i += every) {
      const edge = kind !== 'bar' && i === n - 1;
      svg.append(s('text', { x: x(i), y: height - 6, 'text-anchor': edge ? 'end' : i || kind === 'bar' ? 'middle' : 'start' }, labels[i]));
    }
    cross = kind === 'bar' ? s('rect', { y: up, height: plot, width: w / n, rx: 8, fill: 'var(--text)', opacity: .07, visibility: 'hidden' })
      : s('line', { class: 'cross', y1: up, y2: up + plot, visibility: 'hidden' });
    svg.append(cross);
    // Une suite de points sans trou devient un tracé
    const runs = (values) => { const out = []; values.forEach((v, i) => { if (v == null) return; if (values[i - 1] == null) out.push([]); out.at(-1).push([x(i), y(v)]); }); return out; };
    const path = (points) => points.map(([a, b], i) => `${i ? 'L' : 'M'}${a.toFixed(1)} ${b.toFixed(1)}`).join('');
    if (band) {
      const lows = runs(band.low);
      runs(band.high).forEach((high, i) => svg.append(s('path', { d: path(high) + path([...lows[i]].reverse()).replace('M', 'L') + 'Z', fill: band.color, opacity: .2 })));
    }
    if (kind === 'line') for (const item of series) for (const run of runs(item.values)) {
      if (item.area && run.length > 1) svg.append(s('path', { d: `${path(run)}L${run.at(-1)[0]} ${y(0)}L${run[0][0]} ${y(0)}Z`, fill: item.color, opacity: .1 }));
      svg.append(s('path', { d: path(run), fill: 'none', stroke: item.color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', ...(item.dash ? { 'stroke-dasharray': '2 5' } : {}) }));
    } else labels.forEach((_, i) => {
      const bar = Math.min(34, (w / n) * .62);
      let base = y(0);
      const visible = series.filter((item) => item.values[i] > 0);
      visible.forEach((item, k) => {
        const size = Math.max(2, (plot * item.values[i]) / max), last = k === visible.length - 1;
        const r = last ? Math.min(4, size) : 0, l = x(i) - bar / 2, t = base - size;
        svg.append(s('path', { fill: item.color, d: `M${l} ${base - (k ? 2 : 0)}V${t + r}q0 ${-r} ${r} ${-r}H${l + bar - r}q${r} 0 ${r} ${r}V${base - (k ? 2 : 0)}Z` }));
        base = t;
      });
    });
    host.replaceChildren(svg, tip);
  };

  const show = (i) => {
    current = Math.max(0, Math.min(n - 1, i));
    if (kind === 'bar') cross.setAttribute('x', x(current) - Number(cross.getAttribute('width')) / 2);
    else { cross.setAttribute('x1', x(current)); cross.setAttribute('x2', x(current)); }
    cross.setAttribute('visibility', 'visible');
    tip.replaceChildren(h('strong', null, titles[current]), ...series.filter((it) => it.values[current] != null).map((it) =>
      h('div', null, h('span', null, h('i', { style: `--c:${it.color}` }), it.name), h('b', { class: 'num' }, format(it.values[current])))),
    band && band.low[current] != null ? h('div', null, h('span', null, band.name), h('b', { class: 'num' }, `${format(band.low[current])} – ${format(band.high[current])}`)) : '');
    tip.hidden = false;
    const at = x(current), space = tip.offsetWidth + 14;
    tip.style.transform = `translate(${Math.max(0, at + space > width ? at - space : at + 14)}px, 6px)`;
  };
  const hide = () => { tip.hidden = true; current = -1; cross?.setAttribute('visibility', 'hidden'); };
  const nearest = (event) => {
    const at = event.clientX - host.getBoundingClientRect().left;
    let best = 0;
    for (let i = 1; i < n; i++) if (Math.abs(x(i) - at) < Math.abs(x(best) - at)) best = i;
    show(best);
  };
  host.addEventListener('pointermove', nearest);
  host.addEventListener('pointerdown', nearest);
  host.addEventListener('pointerleave', hide);
  host.addEventListener('blur', hide);
  host.addEventListener('keydown', (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    show(current < 0 ? n - 1 : current + step);
  });
  new ResizeObserver(([entry]) => { const w = Math.round(entry.contentRect.width); if (w && w !== width) { width = w; draw(); hide(); } }).observe(host);

  const legend = (series.length > 1 || band) && h('div', { class: 'legend' }, series.map((it) => h('span', null, h('i', { class: it.dash ? 'dash' : null, style: `--c:${it.color}` }), it.name)),
    band && h('span', null, h('i', { class: 'band', style: `--c:${band.color}` }), band.name));
  const data = table && h('details', { class: 'table' }, h('summary', null, 'Voir les chiffres'), h('div', { class: 'scroll', tabindex: '0' }, h('table', { class: 'mini' },
    h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Période'), series.map((it) => h('th', { scope: 'col' }, it.name)))),
    h('tbody', null, labels.map((_, i) => h('tr', null, h('th', { scope: 'row' }, titles[i]), series.map((it) => h('td', null, it.values[i] == null ? '–' : format(it.values[i])))))))));
  return h('figure', { class: 'stack' }, legend, host, data);
}
