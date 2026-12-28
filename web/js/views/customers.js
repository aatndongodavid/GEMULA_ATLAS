import { api } from '../api.js';
import { can, customerMenu, editCustomer, exportFile, openCustomer, scoreTone } from '../actions.js';
import { day, money, normalize, plural } from '../format.js';
import { avatar, button, chip, dataTable, empty, h, opener, searchBox, segmented } from '../ui.js';

const state = { filter: 'all', q: '', sort: 'name', desc: false };
const FILTERS = { all: (c) => c.active, due: (c) => c.active && c.balance > 0.5, archived: (c) => !c.active };
const VALUES = { name: (c) => normalize(c.name), invoiced: (c) => c.invoiced, balance: (c) => c.balance, score: (c) => c.score ?? -1, last: (c) => c.last_invoice || '' };
const STEP = 100;

export async function render(page) {
  const customers = await api('/customers');
  if (!customers.length) {
    page.append(h('section', { class: 'card' }, empty('users-round', 'Aucun client', 'Ajoutez un client pour lui faire une facture et suivre ses paiements.', can('sell') && button('Nouveau client', { icon: 'user-plus', kind: 'primary', onclick: () => editCustomer() }))));
    return;
  }
  const result = h('section', { class: 'card tablecard' });
  let shown = STEP;
  const draw = () => {
    const q = normalize(state.q), value = VALUES[state.sort];
    const rows = customers.filter((c) => FILTERS[state.filter](c) && (!q || normalize(`${c.name} ${c.code} ${c.city} ${c.phone} ${c.email}`).includes(q)))
      .sort((a, b) => (value(a) > value(b) ? 1 : value(a) < value(b) ? -1 : 0) * (state.desc ? -1 : 1));
    if (!rows.length) { result.replaceChildren(empty('search', 'Aucun client ici', 'Changez le filtre ou la recherche.')); return; }
    const due = rows.reduce((t, c) => t + c.balance, 0);
    result.replaceChildren(dataTable({ label: 'Clients', rows: rows.slice(0, shown), onopen: (c) => openCustomer(c.id), actions: { name: (c) => c.name, items: customerMenu },
      sort: { key: state.sort, desc: state.desc }, onsort: (key) => { Object.assign(state, { desc: state.sort === key ? !state.desc : key !== 'name', sort: key }); draw(); },
      columns: [{ label: 'Client', sort: 'name', cell: (c) => h('div', { class: 'row' }, avatar(c.name), opener(c.name, [c.code, c.city].filter(Boolean).join(' · '), () => openCustomer(c.id))) },
        { label: 'Solde dû', sort: 'balance', right: true, order: 1, cell: (c) => (c.balance > 0.5 ? h('strong', null, money(c.balance)) : h('span', { class: 'muted' }, 'À jour')) }, { label: 'Total facturé', sort: 'invoiced', right: true, optional: true, cell: (c) => money(c.invoiced) },
        { label: 'Dernière facture', sort: 'last', optional: true, cell: (c) => day(c.last_invoice) }, { label: 'Fiabilité', sort: 'score', order: 2, cell: (c) => (c.score === null ? h('span', { class: 'muted small' }, 'Pas encore notée') : chip(`${c.score}/100`, scoreTone(c.score), 'heart-pulse')) }] }),
    h('div', { class: 'tablefoot' }, h('span', null, `${plural(rows.length, 'client')}${due > 0.5 ? ` · ${money(due)} à recevoir` : ''}`), rows.length > shown && button('Afficher la suite', { small: true, onclick: () => { shown += STEP; draw(); } })));
  };
  const count = (key) => customers.filter(FILTERS[key]).length;
  const csv = button('Exporter', { icon: 'download', onclick: () => exportFile('/customers.csv', csv) });
  page.append(h('div', { class: 'toolbar' }, segmented('Filtrer les clients', [['all', 'Tous', count('all')], ['due', 'Avec un solde', count('due')], ['archived', 'Archivés', count('archived')]], state.filter, (key) => { state.filter = key; shown = STEP; draw(); }),
    h('span', { class: 'grow' }), searchBox('Nom, ville ou téléphone', state.q, (q) => { state.q = q; draw(); }), csv), result);
  draw();
}
