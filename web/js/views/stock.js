import { api } from '../api.js';
import { can, editProduct, exportFile, openProduct, productMenu, stockRatio, stockState } from '../actions.js';
import { money, normalize, num, plural } from '../format.js';
import { button, chip, dataTable, empty, h, meter, opener, searchBox, segmented } from '../ui.js';

const state = { filter: 'all', q: '', category: '', sort: 'name', desc: false };
const low = (p) => p.plan.to_order || p.plan.soon;
const left = (p) => (p.current_stock <= 0 ? 0 : p.plan.days_left);
const FILTERS = { all: (p) => p.active, low, out: (p) => p.active && p.current_stock <= 0, archived: (p) => !p.active };
const STEP = 100;
const VALUES = { name: (p) => normalize(p.name), stock: (p) => p.current_stock, price: (p) => p.unit_price, margin: (p) => margin(p) ?? -1e9, sold: (p) => p.sold_30, left: (p) => left(p) ?? 1e9 };
const margin = (p) => (p.cost_price && p.unit_price ? ((p.unit_price - p.cost_price) / p.unit_price) * 100 : null);

export async function render(page, params) {
  if (params.get('filtre') in FILTERS) { Object.assign(state, { filter: params.get('filtre'), q: '', category: '' }); history.replaceState(null, '', '#/stock'); }
  const products = await api('/products');
  if (!products.length) {
    page.append(h('section', { class: 'card' }, empty('package', 'Votre stock est vide', 'Ajoutez un produit pour suivre ses quantités, sa marge et ses alertes.', can('stock') && button('Nouveau produit', { icon: 'plus', kind: 'primary', onclick: () => editProduct() }))));
    return;
  }
  const count = (key) => products.filter(FILTERS[key]).length;
  const result = h('section', { class: 'card tablecard' });
  let shown = STEP;
  const draw = () => {
    const q = normalize(state.q), value = VALUES[state.sort];
    const rows = products.filter((p) => FILTERS[state.filter](p) && (!state.category || p.category === state.category) && (!q || normalize(`${p.name} ${p.code} ${p.category}`).includes(q)))
      .sort((a, b) => (value(a) > value(b) ? 1 : value(a) < value(b) ? -1 : 0) * (state.desc ? -1 : 1));
    if (!rows.length) { result.replaceChildren(state.filter === 'low' && !q ? empty('circle-check', 'Rien à commander', 'Aucune commande nécessaire dans les 7 prochains jours.') : empty('search', 'Aucun produit ici', 'Changez le filtre ou la recherche.')); return; }
    const worth = rows.reduce((t, p) => t + (p.cost_price || 0) * p.current_stock, 0);
    result.replaceChildren(dataTable({ label: 'Produits', rows: rows.slice(0, shown), onopen: (p) => openProduct(p.id), actions: { name: (p) => p.name, items: productMenu },
      sort: { key: state.sort, desc: state.desc }, onsort: (key) => { Object.assign(state, { desc: state.sort === key ? !state.desc : !['name', 'left'].includes(key), sort: key }); draw(); },
      columns: [{ label: 'Produit', sort: 'name', cell: (p) => opener(p.name, [p.code, p.category].filter(Boolean).join(' · '), () => openProduct(p.id)) },
        { label: 'En stock', sort: 'stock', order: 2, cell: (p) => { const s = stockState(p); return h('div', { style: 'min-width:120px' }, h('strong', { class: 'num' }, num(p.current_stock)), p.min_stock > 0 && h('span', { class: 'muted small' }, ` / seuil ${num(p.min_stock)}`), h('div', { style: 'margin-top:5px' }, meter(stockRatio(p), s.tone))); } },
        { label: 'État', order: 1, cell: (p) => { const s = stockState(p); return chip(s.label, s.tone, s.icon); } }, { label: 'Reste', sort: 'left', right: true, order: 3, cell: (p) => (left(p) === null ? h('span', { class: 'muted' }, p.plan.forecast ? '+ de 3 mois' : '–') : plural(left(p), 'jour')) }, { label: 'Prix HT', sort: 'price', right: true, optional: true, wide: 'md', cell: (p) => money(p.unit_price) },
        { label: 'Marge', sort: 'margin', right: true, optional: true, wide: 'lg', cell: (p) => (margin(p) === null ? '–' : `${num(margin(p))} %`) }, { label: 'Vendus, 30 j', sort: 'sold', right: true, optional: true, wide: 'lg', cell: (p) => num(p.sold_30) }] }),
    h('div', { class: 'tablefoot' }, h('span', null, `${plural(rows.length, 'produit')}${worth ? ` · valeur d’achat ${money(worth)}` : ''}`), rows.length > shown && button('Afficher la suite', { small: true, onclick: () => { shown += STEP; draw(); } })));
  };
  const categories = [...new Set(products.map((p) => p.category).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'fr'));
  if (!categories.includes(state.category)) state.category = '';
  const select = h('select', { class: 'input', style: 'width:auto', 'aria-label': 'Catégorie', onchange: (e) => { state.category = e.target.value; draw(); } }, h('option', { value: '' }, 'Toutes les catégories'), categories.map((c) => h('option', { value: c }, c)));
  select.value = state.category;
  const csv = button('Exporter', { icon: 'download', onclick: () => exportFile('/products.csv', csv) });
  page.append(h('div', { class: 'toolbar' }, segmented('Filtrer les produits', [['all', 'Tous', count('all')], ['low', 'Commandes', count('low')], ['out', 'Rupture', count('out')], ['archived', 'Archivés', count('archived')]], state.filter, (key) => { state.filter = key; shown = STEP; draw(); }),
    h('span', { class: 'grow' }), searchBox('Nom, code ou catégorie', state.q, (q) => { state.q = q; draw(); }), categories.length > 1 && select, csv), result);
  draw();
}
