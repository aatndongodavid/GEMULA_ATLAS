import { api } from '../api.js';
import { can, exportFile, invoiceMenu, invoiceStatus, newInvoice, openInvoice } from '../actions.js';
import { day, money, plural } from '../format.js';
import { button, dataTable, empty, fail, h, opener, pager, searchBox, segmented } from '../ui.js';

const state = { status: 'all', q: '', sort: 'date', desc: true, page: 1 };
const SORTS = { invoice: 'number', customer: 'customer', date: 'date', due: 'due', total: 'total', remaining: 'remaining' };

export async function render(page, params) {
  if (params.get('filtre')) { Object.assign(state, { status: params.get('filtre'), page: 1, q: '' }); history.replaceState(null, '', '#/factures'); }
  if (!['all', 'open', 'late', 'paid'].includes(state.status)) state.status = 'all';
  const result = h('section', { class: 'card tablecard' });
  const tabs = segmented('Filtrer les factures', [['all', 'Toutes', ''], ['open', 'À encaisser', ''], ['late', 'En retard', ''], ['paid', 'Payées', '']], state.status, (status) => go({ status, page: 1 }));
  const csv = button('Exporter', { icon: 'download', onclick: () => exportFile(`/invoices.csv?status=${state.status}&q=${encodeURIComponent(state.q)}`, csv) });
  let turn = 0;
  const load = async () => {
    const mine = ++turn;
    const data = await api('/invoices?' + new URLSearchParams({ status: state.status, q: state.q, sort: state.sort, desc: state.desc, page: state.page }));
    if (mine !== turn) return;
    tabs.setCounts(data.counts);
    if (!data.count) {
      result.replaceChildren(state.q || state.status !== 'all' ? empty('search', 'Aucune facture ici', 'Changez le filtre ou la recherche.')
        : empty('receipt-text', 'Aucune facture', 'Votre première facture met à jour le stock et le chiffre d’affaires.', can('sell') && button('Nouvelle facture', { icon: 'plus', kind: 'primary', onclick: () => newInvoice() })));
      return;
    }
    result.replaceChildren(dataTable({ label: 'Factures', rows: data.items, onopen: (i) => openInvoice(i.id), actions: { name: (i) => i.invoice_number, items: invoiceMenu },
      sort: { key: state.sort, desc: state.desc }, onsort: (key) => go({ sort: key, desc: state.sort === key ? !state.desc : key !== 'customer', page: 1 }),
      columns: [{ label: 'Facture', sort: SORTS.invoice, cell: (i) => opener(i.invoice_number, null, () => openInvoice(i.id)) }, { label: 'Client', sort: SORTS.customer, order: 2, cell: (i) => i.customer_name },
        { label: 'Date', sort: SORTS.date, optional: true, cell: (i) => h('span', { class: 'num' }, day(i.invoice_date)) }, { label: 'Échéance', sort: SORTS.due, optional: true, cell: (i) => h('span', { class: 'num' }, day(i.due_date)) },
        { label: 'Total TTC', sort: SORTS.total, right: true, order: 1, cell: (i) => money(i.total_ttc) }, { label: 'Reste', sort: SORTS.remaining, right: true, optional: true, cell: (i) => (i.status === 'paid' ? h('span', { class: 'muted' }, '–') : money(i.remaining)) }, { label: 'Statut', order: 3, cell: invoiceStatus }] }),
    h('div', { class: 'tablefoot' }, h('span', null, `${plural(data.count, 'facture')} · ${money(data.total)}`, data.remaining > 0 && ` · reste ${money(data.remaining)}`), pager(data, (n) => go({ page: n }))));
  };
  const go = (changes) => { Object.assign(state, changes); load().catch(fail); };
  page.append(h('div', { class: 'toolbar' }, tabs, h('span', { class: 'grow' }), searchBox('Numéro ou client', state.q, (q) => go({ q, page: 1 })), csv), result);
  await load();
}
