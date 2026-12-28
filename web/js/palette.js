// Recherche universelle (Ctrl/⌘ K) : pages, actions et données réelles.
import { api } from './api.js';
import { createItems, openCustomer, openInvoice, openProduct } from './actions.js';
import { money, normalize, num } from './format.js';
import { h, icon, uid } from './ui.js';

export function openPalette(views) {
  const id = uid('p');
  const list = h('div', { class: 'palette__list', role: 'listbox', id, 'aria-label': 'Résultats' });
  const input = h('input', { type: 'text', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': id, 'aria-autocomplete': 'list', 'aria-label': 'Rechercher', placeholder: 'Produit, client, facture, page…', autocomplete: 'off' });
  const dialog = h('dialog', { class: 'dialog palette glass', style: '--w:620px', 'aria-label': 'Recherche' }, h('span', { class: 'lead' }, icon('search')), input, list);
  let options = [], index = 0, request, timer;
  const pick = (item) => { dialog.close(); item.run(); };
  const select = (i) => {
    index = i;
    options.forEach((o, k) => o.el.setAttribute('aria-selected', String(k === i)));
    if (options[i]) { input.setAttribute('aria-activedescendant', options[i].el.id); options[i].el.scrollIntoView({ block: 'nearest' }); } else input.removeAttribute('aria-activedescendant');
  };
  const show = (groups, waiting) => {
    options = [];
    list.replaceChildren(...groups.filter(([, items]) => items.length).flatMap(([name, items]) => [h('div', { class: 'group', role: 'presentation' }, name), ...items.map((item) => {
      const position = options.length;
      const el = h('div', { role: 'option', id: uid('o'), onclick: () => pick(item), onpointermove: () => { if (index !== position) select(position); } }, icon(item.icon), h('span', { class: 'grow clip' }, item.label), item.hint && h('span', { class: 'muted small num' }, item.hint));
      options.push({ ...item, el });
      return el;
    })]));
    if (!options.length) list.append(h('p', { class: 'group', role: 'status' }, waiting ? 'Recherche…' : 'Aucun résultat'));
    select(0);
  };
  const local = (q) => {
    const match = (item) => normalize(item.label).includes(normalize(q));
    return [['Actions', createItems().filter(match)], ['Pages', views.map(([key, v]) => ({ label: v.title, icon: v.icon, run: () => { location.hash = `#/${key}`; } })).filter(match)]];
  };
  input.addEventListener('input', () => {
    const q = input.value.trim();
    clearTimeout(timer);
    request?.abort();
    show(local(q), q.length > 1);
    if (q.length < 2) return;
    timer = setTimeout(async () => {
      request = new AbortController();
      try {
        const found = await api('/search?q=' + encodeURIComponent(q), { signal: request.signal });
        show([['Produits', found.products.map((p) => ({ label: p.name, hint: `${num(p.current_stock)} en stock`, icon: 'package', run: () => openProduct(p.id) }))],
          ['Clients', found.customers.map((c) => ({ label: c.name, hint: c.city, icon: 'user', run: () => openCustomer(c.id) }))],
          ['Factures', found.invoices.map((i) => ({ label: `${i.invoice_number} · ${i.customer_name}`, hint: money(i.total_ttc), icon: 'receipt-text', run: () => openInvoice(i.id) }))], ...local(q)]);
      } catch (error) { if (error.name !== 'AbortError') show(local(q)); }
    }, 140);
  });
  input.addEventListener('keydown', (event) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && options.length) { event.preventDefault(); select((index + step + options.length) % options.length); }
    if (event.key === 'Enter' && options[index]) { event.preventDefault(); pick(options[index]); }
  });
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => { request?.abort(); clearTimeout(timer); dialog.remove(); });
  document.body.append(dialog);
  show(local(''));
  dialog.showModal();
  input.focus();
}
