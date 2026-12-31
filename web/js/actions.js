// Fiches et saisies, accessibles depuis n'importe quelle page.
import { api, download, session } from './api.js';
import { chart } from './charts.js';
import { addDays, day, dateTime, isoDay, longDay, money, num, parseDay, plural, shortDay } from './format.js';
import { busy, button, chip, fail, field, formDialog, h, icon, iconButton, menuButton, meter, openDialog, toast } from './ui.js';

const listeners = [];
export const onDataChange = (run) => listeners.push(run);
export const changed = (message) => { if (message) toast(message); listeners.forEach((run) => run()); };
const can = (what) => session.data?.can[what];
const today = () => isoDay(new Date());

export function createItems() {
  return [can('sell') && { label: 'Nouvelle facture', icon: 'receipt-text', run: () => newInvoice() }, can('sell') && { label: 'Nouveau client', icon: 'user-plus', run: () => editCustomer() },
    can('stock') && { label: 'Nouveau produit', icon: 'package', run: () => editProduct() }, can('stock') && { label: 'Mouvement de stock', icon: 'arrow-down-to-line', run: () => stockMovement() }].filter(Boolean);
}

/* ---------- Factures ---------- */
export function invoiceStatus(invoice) {
  if (invoice.status === 'paid') return chip('Payée', 'good', 'circle-check');
  if (invoice.due_date < today()) return chip('En retard', 'bad', 'triangle-alert');
  if (invoice.status === 'partial') return chip('Acompte reçu', 'warn', 'wallet');
  return chip('À payer', 'info', 'clock');
}
export const daysLate = (iso) => Math.round((parseDay(today()) - parseDay(iso)) / 864e5);
export const exportFile = (path, trigger) => busy(trigger, async () => toast(`${await download(path)} téléchargé`));
const quietDownload = async (path) => { try { toast(`${await download(path)} téléchargé`); } catch (error) { fail(error); } };

export function invoiceMenu(invoice) {
  const open = invoice.status !== 'paid';
  return [{ label: 'Ouvrir', icon: 'receipt-text', run: () => openInvoice(invoice.id) }, open && can('sell') && { label: 'Encaisser', icon: 'banknote', run: () => payInvoice(invoice) },
    open && { label: 'Relancer le client', icon: 'message-circle', run: () => remind(invoice.id) }, 'separator', { label: 'Télécharger le PDF', icon: 'file-text', run: () => quietDownload(`/invoices/${invoice.id}/pdf`) }];
}

export async function openInvoice(id) {
  let invoice;
  try { invoice = await api(`/invoices/${id}`); } catch (error) { fail(error); return; }
  const open = invoice.status !== 'paid';
  const pdf = button('PDF', { icon: 'file-text', onclick: () => exportFile(`/invoices/${id}/pdf`, pdf) });
  const dialog = openDialog({ title: invoice.invoice_number, drawer: true, body: [
    h('div', { class: 'row between wrap' }, h('div', null, h('p', { class: 'muted small' }, open ? 'Reste à payer' : 'Total réglé'), h('p', { class: 'big' }, money(open ? invoice.remaining : invoice.total_ttc))), invoiceStatus(invoice)),
    open && h('div', null, meter(1 - invoice.remaining / invoice.total_ttc), h('p', { class: 'muted small', style: 'margin-top:6px' }, `${money(invoice.total_ttc - invoice.remaining)} reçus sur ${money(invoice.total_ttc)}`)),
    h('dl', { class: 'facts' }, fact('Client', h('button', { type: 'button', class: 'linkish', onclick: () => { dialog.close(); openCustomer(invoice.customer_id); } }, invoice.customer_name)), fact('Date', day(invoice.invoice_date)), fact('Échéance', day(invoice.due_date)), fact('Créée par', invoice.creator_name || '–')),
    h('div', { class: 'scroll', tabindex: '0', role: 'group', 'aria-label': 'Lignes de la facture' }, h('table', { class: 'mini' }, h('thead', null, h('tr', null, ['Article', 'Qté', 'Prix', 'Total HT'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, invoice.lines.map((l) => h('tr', null, h('td', null, l.description, l.discount > 0 && h('span', { class: 'muted small' }, ` · remise ${num(l.discount)} %`)), h('td', null, num(l.quantity)), h('td', null, money(l.unit_price)), h('td', null, money(l.total_ht))))))),
    h('div', { class: 'totals' }, total('Total HT', invoice.total_ht), total('TVA', invoice.total_tax), total('Total TTC', invoice.total_ttc, true)),
    invoice.notes && h('p', null, invoice.notes),
    h('div', null, h('h3', null, 'Paiements'), invoice.payments.length ? h('table', { class: 'mini' }, h('tbody', null, invoice.payments.map((p) => h('tr', null, h('td', null, day(p.payment_date)), h('td', null, p.method, p.reference && ` · ${p.reference}`), h('td', null, money(p.amount)))))) : h('p', { class: 'muted' }, 'Aucun paiement pour le moment.')),
  ], foot: [pdf, open && button('Relancer', { icon: 'message-circle', onclick: () => remind(id) }), open && can('sell') && button('Encaisser', { icon: 'banknote', kind: 'primary', onclick: () => payInvoice(invoice, dialog) })].filter(Boolean) });
}
const fact = (label, value) => h('div', null, h('dt', null, label), h('dd', null, value));
const total = (label, value, final) => h('div', { class: final ? 'final' : null }, h('span', null, label), h('span', { class: 'num' }, money(value)));

export function payInvoice(invoice, parent) {
  formDialog({ title: `Encaisser ${invoice.invoice_number}`, submitLabel: 'Enregistrer le paiement', width: 480, intro: h('p', { class: 'muted' }, `Reste à payer : ${money(invoice.remaining)}. Un montant plus petit sera enregistré comme acompte.`),
    fields: [{ name: 'amount', label: 'Montant reçu', type: 'number', value: Number(invoice.remaining.toFixed(2)), required: true }, { name: 'method', label: 'Moyen de paiement', type: 'select', options: ['Espèces', 'Mobile Money', 'Virement', 'Chèque', 'Carte bancaire'].map((m) => [m, m]) },
      { name: 'reference', label: 'Référence', hint: 'Numéro de transaction ou de chèque', wide: true }],
    submit: async (values) => {
      const { status } = await api(`/invoices/${invoice.id}/payments`, { method: 'POST', body: values });
      parent?.close();
      changed(status === 'paid' ? 'Facture entièrement payée' : 'Acompte enregistré');
    } });
}

export async function remind(id) {
  let invoice;
  try { invoice = await api(`/invoices/${id}`); } catch (error) { fail(error); return; }
  const late = daysLate(invoice.due_date);
  const text = `Bonjour,\n\nSauf erreur de notre part, il reste ${money(invoice.remaining)} à régler sur la facture ${invoice.invoice_number} du ${day(invoice.invoice_date)}, ${late > 0 ? `échue le ${day(invoice.due_date)}` : `à régler avant le ${day(invoice.due_date)}`}.\n\nPouvez-vous nous indiquer la date de votre règlement ? Si le paiement est déjà parti, ne tenez pas compte de ce message.\n\nMerci,\n${session.data.settings.company_name}`;
  const message = field({ name: 'message', label: 'Message', type: 'textarea', value: text, rows: '11', wide: true });
  const value = () => message.querySelector('textarea').value;
  // Numéro international seulement : sinon WhatsApp demande à qui envoyer
  const phone = /^\s*(\+|00)/.test(invoice.phone || '') ? invoice.phone.replace(/\D/g, '').replace(/^00/, '') : '';
  openDialog({ title: `Relancer ${invoice.customer_name}`, width: 560, body: [message, h('p', { class: 'muted small' }, 'Atlas prépare le message. C’est vous qui l’envoyez, depuis votre WhatsApp ou votre messagerie.')], foot: [
    button('Copier', { icon: 'copy', onclick: async () => { try { await navigator.clipboard.writeText(value()); toast('Message copié'); } catch { toast('La copie a été refusée par le navigateur', 'bad'); } } }),
    button('E-mail', { icon: 'mail', onclick: () => { location.href = `mailto:${encodeURIComponent(invoice.email || '')}?subject=${encodeURIComponent('Facture ' + invoice.invoice_number)}&body=${encodeURIComponent(value())}`; } }),
    button('WhatsApp', { icon: 'message-circle', kind: 'primary', onclick: () => window.open(`https://wa.me/${phone}?text=${encodeURIComponent(value())}`, '_blank', 'noopener') })] });
}

export async function newInvoice(customerId) {
  let customers, products;
  try { [customers, products] = await Promise.all([api('/customers'), api('/products')]); } catch (error) { fail(error); return; }
  customers = customers.filter((c) => c.active);
  products = products.filter((p) => p.active);
  if (!customers.length) { toast('Ajoutez d’abord un client', 'bad'); editCustomer(null, (id) => newInvoice(id)); return; }
  const { settings, decimals } = session.data;
  const round = (v) => Math.round(Number((v * 10 ** decimals).toFixed(6))) / 10 ** decimals;
  const lines = h('div', { class: 'lines' });
  const sums = h('div', { class: 'totals', 'aria-live': 'polite' });
  const terms = () => customers.find((c) => String(c.id) === form.elements.customer_id.value)?.payment_terms ?? settings.payment_terms;
  const read = () => [...lines.children].map((row) => row.read());
  const update = () => {
    const all = read(), ht = round(all.reduce((t, l) => t + l.ht, 0)), tax = round(all.reduce((t, l) => t + (l.ht * l.tax_rate) / 100, 0));
    sums.replaceChildren(total('Total HT', ht), total('TVA', tax), total('Total TTC', round(ht + tax), true));
  };
  const cell = (label, control) => h('label', null, h('span', { class: 'lab' }, label), control);
  const addLine = (focus) => {
    const input = (label, value, attrs) => h('input', { class: 'input', type: 'number', min: '0', step: 'any', value: String(value), 'aria-label': label, required: true, ...attrs });
    const article = h('select', { class: 'input', 'aria-label': 'Article' }, h('option', { value: '' }, 'Prestation libre'), products.map((p) => h('option', { value: String(p.id) }, `${p.name} (${num(p.current_stock)})`)));
    const description = h('input', { class: 'input', placeholder: 'Décrire la prestation', 'aria-label': 'Description', maxlength: '200' });
    const quantity = input('Quantité', 1, { min: '1', step: '1' }), price = input('Prix unitaire hors taxe', ''), discount = input('Remise en pourcentage', 0, { max: '100' }), tax = input('TVA en pourcentage', settings.vat_rate, { max: '100' });
    const sum = h('strong', { class: 'num sum' }), extra = h('div', { class: 'extra' });
    const row = h('div', { class: 'line' }, h('div', null, article, h('div', { style: 'margin-top:6px' }, description)), cell('Quantité', quantity), cell('Prix HT', price), cell('Remise %', discount), cell('TVA %', tax), sum,
      iconButton('Retirer la ligne', 'trash-2', { onclick: () => { row.remove(); if (!lines.children.length) addLine(); update(); } }), extra);
    row.read = () => {
      const product = products.find((p) => String(p.id) === article.value);
      const line = { product_id: product?.id ?? null, description: product ? product.name : description.value.trim(), quantity: Number(quantity.value), unit_price: Number(price.value), tax_rate: Number(tax.value), discount: Number(discount.value) };
      return { ...line, ht: round(line.quantity * line.unit_price * (1 - line.discount / 100)) };
    };
    const refresh = () => {
      const line = row.read(), product = products.find((p) => p.id === line.product_id);
      sum.textContent = money(line.ht);
      const wanted = read().filter((l) => product && l.product_id === product.id).reduce((t, l) => t + l.quantity, 0);
      const short = product && wanted > product.current_stock;
      extra.className = `extra ${short ? 'bad' : 'muted'}`;
      extra.textContent = short ? `Seulement ${num(product.current_stock)} en stock` : '';
      extra.hidden = !short;
      update();
    };
    article.addEventListener('change', () => {
      const product = products.find((p) => String(p.id) === article.value);
      description.parentElement.hidden = Boolean(product);
      description.required = !product;
      if (product) price.value = product.unit_price;
      refresh();
    });
    row.addEventListener('input', refresh);
    lines.append(row);
    if (products.length) article.value = '';
    description.required = true;
    refresh();
    if (focus) article.focus();
  };
  const dates = [field({ name: 'invoice_date', label: 'Date', type: 'date', value: today(), required: true }), field({ name: 'due_date', label: 'Échéance', type: 'date', required: true })];
  const picker = field({ name: 'customer_id', label: 'Client', type: 'select', options: [['', 'Choisir un client'], ...customers.map((c) => [c.id, c.name])], value: customerId ?? '', required: true });
  let form;
  formDialog({ title: 'Nouvelle facture', width: 980, submitLabel: 'Créer la facture', fields: [picker, ...dates,
    h('div', { class: 'wide stack' }, h('div', { class: 'line head', 'aria-hidden': 'true' }, ['Article', 'Quantité', 'Prix HT', 'Remise %', 'TVA %', 'Total HT', ''].map((t) => h('span', null, t))), lines, h('div', { class: 'row between wrap' }, button('Ajouter une ligne', { icon: 'plus', small: true, onclick: () => addLine(true) }), sums)),
    field({ name: 'notes', label: 'Commentaire sur la facture', type: 'textarea', wide: true })],
  before: (f) => {
    form = f;
    const due = () => { if (form.elements.invoice_date.value) form.elements.due_date.value = isoDay(addDays(parseDay(form.elements.invoice_date.value), terms())); };
    form.elements.customer_id.addEventListener('change', due);
    form.elements.invoice_date.addEventListener('change', due);
    due();
    addLine();
  },
  submit: async (values) => {
    const body = { customer_id: Number(values.customer_id), invoice_date: values.invoice_date, due_date: values.due_date, notes: values.notes, lines: read().map(({ ht, ...line }) => line) };
    const created = await api('/invoices', { method: 'POST', body });
    changed(`Facture ${created.invoice_number} créée`);
    openInvoice(created.id);
  } });
}

/* ---------- Stock ---------- */
export function stockState(p) {
  if (p.current_stock <= 0) return { label: 'Rupture', tone: 'bad', icon: 'circle-alert' };
  if (p.plan.to_order) return { label: 'À commander', tone: 'warn', icon: 'triangle-alert' };
  if (p.plan.soon) return { label: 'À prévoir', tone: 'info', icon: 'calendar-days' };
  return { label: 'En stock', tone: 'good', icon: 'circle-check' };
}
/* Une phrase pour décider : l'urgence, puis la quantité */
export function orderAdvice(p) {
  const { plan } = p, amount = `commander environ ${num(plan.suggested)}`;
  if (p.current_stock <= 0) return `En rupture · ${amount}`;
  if (!plan.forecast) return `${num(p.current_stock)} en stock, seuil ${num(p.min_stock)} · ${amount}`;
  if (plan.soon) return `À commander avant le ${longDay(parseDay(plan.order_by)).toLowerCase()} · environ ${num(plan.suggested)}`;
  return `${plan.days_left === null ? `${num(p.current_stock)} en stock` : `Il reste ${plural(plan.days_left, 'jour')} de stock`}${p.min_stock > 0 && p.current_stock <= p.min_stock ? ', seuil atteint' : ''} · ${amount}`;
}
function orderPlan(p) {
  const { plan } = p, { supplier_delay: delay, order_cover: cover } = session.data.settings;
  if (!p.active) return null;
  if (!plan.forecast) return h('div', null, h('h3', null, 'Prochaine commande'), h('p', { class: 'note' }, icon('info'), h('span', null, plan.to_order ? `Commander environ ${num(plan.suggested)}. ` : '', 'Ventes trop rares ou trop récentes pour une prévision : Atlas se fie au seuil d’alerte.')));
  const { projection } = plan, empty = p.current_stock <= 0;
  const when = plan.to_order ? 'Dès maintenant' : plan.order_by ? `Avant le ${day(plan.order_by)}` : 'Rien à prévoir';
  return h('div', { class: 'stack' }, h('h3', null, 'Prochaine commande'),
    h('dl', { class: 'facts' }, fact('Commander', when), fact('Quantité conseillée', plan.suggested ? num(plan.suggested) : 'Rien pour l’instant'), fact('Rupture estimée', empty ? 'Déjà en rupture' : plan.stockout_on ? day(plan.stockout_on) : 'Dans plus de 3 mois')),
    !empty && chart({ label: `Stock prévu de ${p.name} sans nouvelle commande`, labels: projection.map((r) => shortDay(r.day)), titles: projection.map((r) => day(r.day)), format: (v) => num(v), height: 190, table: false,
      series: [{ name: 'Stock prévu', color: 'var(--series-1)', area: true, values: projection.map((r) => r.stock) }, { name: 'Si les ventes sont fortes', color: 'var(--series-2)', dash: true, values: projection.map((r) => r.careful) }] }),
    h('p', { class: 'muted small' }, `Calcul : ${num(plan.expected)} ventes prévues en ${plural(delay + cover, 'jour')} (${plural(delay, 'jour')} de livraison, puis ${num(cover)} à couvrir), plus ${num(plan.reserve)} de réserve, moins ${num(p.current_stock)} en stock${p.max_stock ? `. Maximum en rayon : ${num(p.max_stock)}` : ''}. Une commande déjà passée n’est pas déduite.`));
}
export const stockRatio = (p) => p.current_stock / Math.max(p.max_stock || p.min_stock * 3, p.current_stock, 1);
export function productMenu(p) {
  return [{ label: 'Ouvrir', icon: 'package', run: () => openProduct(p.id) }, ...(can('stock') ? [{ label: 'Entrée de stock', icon: 'arrow-down-to-line', run: () => stockMovement(p, 'in') }, { label: 'Sortie de stock', icon: 'arrow-up-from-line', run: () => stockMovement(p, 'out') },
    { label: 'Corriger le stock', hint: 'Après un inventaire', icon: 'clipboard-check', run: () => stockMovement(p, 'adjustment') }, 'separator', { label: 'Modifier', icon: 'pencil', run: () => editProduct(p) }, toggleItem(p, 'products', PRODUCT_FIELDS)] : [])];
}
const PRODUCT_FIELDS = ['code', 'name', 'description', 'category', 'unit_price', 'cost_price', 'min_stock', 'max_stock', 'location'];
const CUSTOMER_FIELDS = ['code', 'name', 'email', 'phone', 'address', 'city', 'postal_code', 'country', 'tax_id', 'payment_terms', 'credit_limit'];
const NUMBERS = ['unit_price', 'cost_price', 'min_stock', 'max_stock', 'payment_terms', 'credit_limit'];
function toggleItem(row, path, fields) {
  return { label: row.active ? 'Archiver' : 'Réactiver', icon: row.active ? 'archive' : 'archive-restore', run: async () => {
    const send = (active) => api(`/${path}/${row.id}`, { method: 'PUT', body: { ...Object.fromEntries(fields.map((f) => [f, row[f] ?? (f === 'min_stock' ? 0 : NUMBERS.includes(f) ? null : '')])), active } });
    try { await send(!row.active); changed(row.active ? `${row.name} archivé` : `${row.name} réactivé`); } catch (error) { fail(error); }
  } };
}
const MOVES = { in: ['Entrée', 'good', 'arrow-down-to-line', '+'], out: ['Sortie', 'info', 'arrow-up-from-line', '−'], adjustment: ['Inventaire', 'warn', 'clipboard-check', '='] };
export async function openProduct(id) {
  let p;
  try { p = await api(`/products/${id}`); } catch (error) { fail(error); return; }
  const state = stockState(p);
  const margin = p.cost_price && p.unit_price ? ((p.unit_price - p.cost_price) / p.unit_price) * 100 : null;
  const move = can('stock') && menuButton(button('Mouvement', { icon: 'arrow-down-to-line', kind: 'primary' }), () => productMenu(p).slice(1, 4).map((i) => ({ ...i, run: () => { dialog.close(); i.run(); } })));
  const dialog = openDialog({ title: p.name, drawer: true, body: [
    h('div', { class: 'row between wrap' }, h('div', null, h('p', { class: 'muted small' }, 'En stock'), h('p', { class: 'big' }, num(p.current_stock))), chip(state.label, state.tone, state.icon)),
    h('div', null, meter(stockRatio(p), state.tone), h('p', { class: 'muted small', style: 'margin-top:6px' }, p.min_stock ? `Seuil d’alerte : ${num(p.min_stock)}${p.max_stock ? ` · maximum : ${num(p.max_stock)}` : ''}` : 'Aucun seuil d’alerte')),
    h('dl', { class: 'facts' }, fact('Code', p.code), fact('Catégorie', p.category || '–'), fact('Emplacement', p.location || '–'), fact('Prix de vente', money(p.unit_price)), fact('Prix d’achat', p.cost_price == null ? '–' : money(p.cost_price)), fact('Marge', margin == null ? '–' : `${num(margin, 1)} %`), fact('Vendus en 30 jours', num(p.sold_30)), fact('Performance', `${num(p.score)}/100`), fact('Valeur du stock', p.cost_price == null ? '–' : money(p.cost_price * p.current_stock))),
    p.description && h('p', null, p.description),
    orderPlan(p),
    h('div', null, h('h3', null, 'Derniers mouvements'), p.movements.length ? h('table', { class: 'mini' }, h('tbody', null, p.movements.map((m) => { const [label, tone, name, sign] = MOVES[m.movement_type]; return h('tr', null, h('td', null, chip(label, tone, name)), h('td', { style: 'text-align:left' }, m.reason || '–', m.reference && ` · ${m.reference}`, h('div', { class: 'muted small' }, dateTime(m.created_at))), h('td', null, `${sign}${num(m.quantity)}`)); }))) : h('p', { class: 'muted' }, 'Aucun mouvement.'))],
  foot: can('stock') && [button('Modifier', { icon: 'pencil', onclick: () => { dialog.close(); editProduct(p); } }), move] });
}
export function editProduct(p) {
  const { settings } = session.data;
  const optional = (values, names) => names.forEach((n) => { if (values[n] === '') values[n] = null; });
  formDialog({ title: p ? 'Modifier le produit' : 'Nouveau produit', width: 680, submitLabel: p ? 'Enregistrer' : 'Ajouter le produit', fields: [
    { name: 'name', label: 'Nom', value: p?.name, required: true, maxlength: '200' }, { name: 'code', label: 'Code', value: p?.code, required: true, hint: 'Unique, par exemple P001' },
    { name: 'unit_price', label: 'Prix de vente HT', type: 'number', value: p?.unit_price, required: true }, { name: 'cost_price', label: 'Prix d’achat', type: 'number', value: p?.cost_price, hint: 'Sert à calculer la marge' },
    ...(p ? [] : [{ name: 'initial_stock', label: 'Stock de départ', type: 'number', step: '1', value: 0, required: true }]),
    { name: 'min_stock', label: 'Seuil d’alerte', type: 'number', step: '1', value: p?.min_stock ?? settings.stock_alert_threshold, required: true, hint: '0 : pas d’alerte' }, { name: 'max_stock', label: 'Stock maximum', type: 'number', step: '1', value: p?.max_stock },
    { name: 'category', label: 'Catégorie', value: p?.category }, { name: 'location', label: 'Emplacement', value: p?.location }, { name: 'description', label: 'Description', type: 'textarea', value: p?.description, wide: true }],
  submit: async (values) => {
    optional(values, ['cost_price', 'max_stock']);
    await api(p ? `/products/${p.id}` : '/products', { method: p ? 'PUT' : 'POST', body: { ...values, ...(p ? { active: Boolean(p.active) } : {}) } });
    changed(p ? 'Produit enregistré' : 'Produit ajouté');
  } });
}
export async function stockMovement(product, type = 'in', quantity = '') {
  let products = product ? [product] : [];
  if (!product) { try { products = (await api('/products')).filter((p) => p.active); } catch (error) { fail(error); return; } }
  if (!products.length) { toast('Ajoutez d’abord un produit', 'bad'); editProduct(); return; }
  const preview = h('p', { class: 'muted wide', 'aria-live': 'polite' });
  formDialog({ title: 'Mouvement de stock', width: 520, fields: [
    { name: 'product', label: 'Produit', type: 'select', options: products.map((p) => [p.id, p.name]), wide: true }, { name: 'type', label: 'Type', type: 'select', value: type, options: [['in', 'Entrée'], ['out', 'Sortie'], ['adjustment', 'Correction après inventaire']] },
    { name: 'quantity', label: 'Quantité', type: 'number', step: '1', value: quantity, required: true }, { name: 'reason', label: 'Motif', hint: 'Livraison, casse, retour…' }, { name: 'reference', label: 'Référence', hint: 'Bon de livraison' }, preview],
  before: (form) => {
    const update = () => {
      const p = products.find((x) => String(x.id) === form.elements.product.value), kind = form.elements.type.value, n = Number(form.elements.quantity.value || 0);
      const after = kind === 'in' ? p.current_stock + n : kind === 'out' ? p.current_stock - n : n;
      form.elements.quantity.labels[0].firstChild.textContent = kind === 'adjustment' ? 'Quantité comptée' : 'Quantité';
      preview.className = `wide ${after < 0 ? 'bad' : 'muted'}`;
      preview.textContent = after < 0 ? `Impossible : il n’y a que ${num(p.current_stock)} en stock.` : `Stock actuel : ${num(p.current_stock)}. Après : ${num(after)}.`;
    };
    form.addEventListener('input', update);
    update();
  },
  submit: async ({ product: id, ...values }) => { const { current_stock: left } = await api(`/products/${id}/movements`, { method: 'POST', body: values }); changed(`Stock à jour : ${num(left)}`); } });
}

/* ---------- Clients ---------- */
export const scoreTone = (n) => (n >= 70 ? 'good' : n >= 45 ? 'warn' : 'bad');
export function customerMenu(c) {
  return [{ label: 'Ouvrir', icon: 'user', run: () => openCustomer(c.id) }, ...(can('sell') ? [Boolean(c.active) && { label: 'Nouvelle facture', icon: 'receipt-text', run: () => newInvoice(c.id) }, 'separator', { label: 'Modifier', icon: 'pencil', run: () => editCustomer(c) }, toggleItem(c, 'customers', CUSTOMER_FIELDS)] : [])];
}
export async function openCustomer(id) {
  let c;
  try { c = await api(`/customers/${id}`); } catch (error) { fail(error); return; }
  const over = c.credit_limit > 0 && c.balance > c.credit_limit;
  const dialog = openDialog({ title: c.name, drawer: true, body: [
    h('div', { class: 'row between wrap' }, h('div', null, h('p', { class: 'muted small' }, 'Solde dû'), h('p', { class: 'big' }, money(c.balance))), c.score !== null && chip(`Fiabilité ${c.score}/100`, scoreTone(c.score), 'heart-pulse')),
    over && h('div', { class: 'alert' }, icon('triangle-alert'), `Plafond de crédit dépassé (${money(c.credit_limit)})`),
    h('dl', { class: 'facts' }, fact('Total facturé', money(c.invoiced)), fact('Factures', num(c.invoice_count)), fact('Délai de paiement', plural(c.payment_terms ?? session.data.settings.payment_terms, 'jour')), fact('Téléphone', c.phone || '–'), fact('E-mail', c.email || '–'), fact('Adresse', [c.address, [c.postal_code, c.city].filter(Boolean).join(' '), c.country].filter(Boolean).join(', ') || '–'), fact('N° fiscal', c.tax_id || '–'), fact('Code', c.code)),
    h('div', null, h('h3', null, 'Factures récentes'), c.invoices.length ? h('table', { class: 'mini' }, h('tbody', null, c.invoices.map((i) => h('tr', null, h('td', null, h('button', { type: 'button', class: 'linkish', onclick: () => { dialog.close(); openInvoice(i.id); } }, i.invoice_number), h('div', { class: 'muted small' }, day(i.invoice_date))), h('td', null, invoiceStatus(i)), h('td', null, money(i.total_ttc)))))) : h('p', { class: 'muted' }, 'Aucune facture pour ce client.'))],
  foot: can('sell') && [button('Modifier', { icon: 'pencil', onclick: () => { dialog.close(); editCustomer(c); } }), c.active && button('Nouvelle facture', { icon: 'plus', kind: 'primary', onclick: () => { dialog.close(); newInvoice(c.id); } })].filter(Boolean) });
}
export function editCustomer(c, after) {
  formDialog({ title: c ? 'Modifier le client' : 'Nouveau client', width: 680, submitLabel: c ? 'Enregistrer' : 'Ajouter le client', fields: [
    { name: 'name', label: 'Nom', value: c?.name, required: true }, { name: 'code', label: 'Code', value: c?.code, required: true, hint: 'Unique, par exemple C001' }, { name: 'phone', label: 'Téléphone', type: 'tel', value: c?.phone, hint: 'Avec l’indicatif, pour WhatsApp : +237…' }, { name: 'email', label: 'E-mail', type: 'email', value: c?.email },
    { name: 'address', label: 'Adresse', value: c?.address, wide: true }, { name: 'postal_code', label: 'Code postal', value: c?.postal_code }, { name: 'city', label: 'Ville', value: c?.city }, { name: 'country', label: 'Pays', value: c?.country }, { name: 'tax_id', label: 'N° fiscal', value: c?.tax_id },
    { name: 'payment_terms', label: 'Délai de paiement (jours)', type: 'number', step: '1', value: c?.payment_terms, hint: `Vide : ${session.data.settings.payment_terms} jours` }, { name: 'credit_limit', label: 'Plafond de crédit', type: 'number', value: c?.credit_limit }],
  submit: async (values) => {
    const { id } = await api(c ? `/customers/${c.id}` : '/customers', { method: c ? 'PUT' : 'POST', body: { ...values, active: c ? Boolean(c.active) : true } });
    changed(c ? 'Client enregistré' : 'Client ajouté');
    after?.(id);
  } });
}
export { can };
