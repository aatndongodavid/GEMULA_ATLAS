import { api, session } from '../api.js';
import { can, createItems, openCustomer, openInvoice, openProduct, orderAdvice, remind, stockMovement } from '../actions.js';
import { chart } from '../charts.js';
import { day, longDay, money, num, percent, plural, shortDay } from '../format.js';
import { button, card, chip, h, icon, meter, skeleton } from '../ui.js';

const HEALTH = [[80, 'Excellente', 'good'], [60, 'Solide', 'good'], [40, 'Fragile', 'warn'], [0, 'Critique', 'bad']];
const more = (href, text) => h('a', { href, class: 'btn quiet sm' }, text, icon('chevron-right'));

export async function render(page) {
  const d = await api('/dashboard');
  const name = (session.data.user.full_name || session.data.user.username).split(' ')[0];
  page.append(h('div', null, h('p', { class: 'hello' }, `Bonjour ${name}`), h('p', { class: 'muted' }, `${longDay(new Date())}. ${todayLine(d)}`)));
  if (!d.has_sales) { page.append(firstSteps(d)); if (!d.to_order.length) return; }

  page.append(h('div', { class: 'cols' }, h('div', { class: 'c6' }, reminders(d)), h('div', { class: 'c6' }, orders(d))));
  if (!d.has_sales) return;
  page.append(kpis(d));

  const forecast = h('div', { class: 'c4' }, skeleton(330));
  page.append(h('div', { class: 'cols' }, h('div', { class: 'c8' }, card('Facturé et encaissé, 30 jours', null, chart({
    label: 'Montants facturés et encaissés par jour sur 30 jours', labels: d.chart.map((r) => shortDay(r.day)), titles: d.chart.map((r) => day(r.day)), format: money,
    series: [{ name: 'Facturé', color: 'var(--series-1)', area: true, values: d.chart.map((r) => r.issued) }, { name: 'Encaissé', color: 'var(--series-2)', values: d.chart.map((r) => r.received) }] }))), forecast));
  api('/forecast?horizon=30').then((f) => forecast.replaceChildren(forecastCard(f)), () => forecast.replaceChildren(card('Les 30 prochains jours', null, h('p', { class: 'muted' }, 'La prévision n’a pas pu être calculée.'))));

  page.append(h('div', { class: 'cols' },
    h('div', { class: 'c4' }, ranking('Produits les plus vendus', d.top_products, (p) => p.total_qty, (p) => plural(p.total_qty, 'vendu'), openProduct)),
    h('div', { class: 'c4' }, ranking('Meilleurs clients', d.top_customers, (c) => c.total_spent, (c) => money(c.total_spent), openCustomer)),
    h('div', { class: 'c4' }, card('En bref', null, h('div', { class: 'stack' }, d.signals.map((text) => h('p', { class: 'note' }, icon('info'), h('span', null, text))), h('p', { class: 'muted' }, d.summary))))));
}

function todayLine(d) {
  const parts = [d.to_remind.length && plural(d.to_remind.length, 'facture à relancer', 'factures à relancer'), urgent(d).length && plural(urgent(d).length, 'produit à commander', 'produits à commander')].filter(Boolean);
  return parts.length ? `${parts.join(' et ')}.` : d.has_sales ? 'Rien d’urgent aujourd’hui.' : 'Mettons Atlas en route.';
}
function reminders(d) {
  if (!d.to_remind.length) return card('À relancer', null, h('p', { class: 'note' }, icon('circle-check'), h('span', null, d.late_count ? `${plural(d.late_count, 'facture en retard', 'factures en retard')} depuis moins de ${plural(d.reminder_delay, 'jour')}.` : 'Aucune facture en retard.')));
  return card(`À relancer · ${num(d.to_remind.length)}`, more('#/factures?filtre=late', 'Tout voir'), h('ul', { class: 'todo people' }, d.to_remind.slice(0, 4).map((i) => h('li', null,
    h('div', { class: 'grow' }, h('button', { type: 'button', class: 'linkish clip', onclick: () => openInvoice(i.id) }, i.customer_name), h('p', { class: 'muted small clip' }, `${i.invoice_number} · ${plural(i.days_late, 'jour')} de retard`)),
    h('strong', { class: 'num' }, money(i.remaining)), button('Relancer', { small: true, 'aria-label': `Relancer ${i.customer_name}`, onclick: () => remind(i.id) })))));
}
const urgent = (d) => d.to_order.filter((p) => p.plan.to_order);
function orders(d) {
  if (!d.to_order.length) return card('À commander', null, h('p', { class: 'note' }, icon('circle-check'), h('span', null, 'Rien à commander dans les 7 prochains jours.')));
  return card(urgent(d).length ? `À commander · ${num(urgent(d).length)}` : 'À commander bientôt', more('#/stock?filtre=low', 'Tout voir'), h('ul', { class: 'todo' }, d.to_order.slice(0, 4).map((p) => h('li', null,
    h('div', { class: 'grow' }, h('button', { type: 'button', class: 'linkish clip', onclick: () => openProduct(p.id) }, p.name), h('p', { class: 'muted small' }, orderAdvice(p)), h('div', { style: 'margin-top:6px' }, meter(p.plan.days_left === null ? p.current_stock / Math.max(p.min_stock * 2, 1) : p.plan.days_left / 30, !p.current_stock ? 'bad' : p.plan.to_order ? 'warn' : 'info'))),
    can('stock') && button('Réceptionner', { small: true, 'aria-label': `Enregistrer la réception de ${p.name}`, onclick: () => stockMovement(p, 'in', p.plan.suggested) })))));
}
function kpis({ kpis: k, late_total: late, late_count: count }) {
  const [, word, tone] = HEALTH.find(([min]) => k.health >= min);
  const kpi = (label, value, note) => h('div', { class: 'kpi' }, h('span', { class: 'muted' }, label), h('b', null, value), h('div', { class: 'small muted' }, note));
  return h('section', { class: 'card kpis', 'aria-label': 'Chiffres clés' },
    kpi('Ventes TTC, 30 jours', money(k.month), k.growth === null ? 'Pas encore de période à comparer' : h('span', { class: k.growth >= 0 ? 'good' : 'bad' }, h('span', { class: 'row', style: 'gap:6px' }, icon(k.growth >= 0 ? 'trending-up' : 'trending-down'), `${percent(k.growth)} sur les 30 jours d’avant`))),
    kpi('Aujourd’hui', money(k.today), k.today ? 'Facturé depuis ce matin' : 'Aucune vente pour l’instant'),
    kpi('À encaisser', money(k.receivable), count ? h('span', { class: 'bad' }, `dont ${money(late)} en retard`) : 'Aucun retard'),
    kpi('Santé de l’entreprise', `${k.health}/100`, chip(word, tone, 'heart-pulse')));
}
function forecastCard(f) {
  if (!f.ready) return card('Les 30 prochains jours', null, h('p', { class: 'note' }, icon('sparkles'), h('span', null, `La prévision arrivera après ${f.days_needed} jours d’historique et ${f.active_needed} jours de vente. Vous en avez ${f.days} et ${f.active_days}.`)));
  return card('Les 30 prochains jours', more('#/previsions', 'Détails'), h('div', { class: 'stack' }, h('div', null, h('p', { class: 'muted' }, 'Ventes attendues'), h('p', { class: 'big' }, money(f.total)), h('p', { class: 'muted small' }, `Probablement entre ${money(f.total_low)} et ${money(f.total_high)}`)),
    chart({ label: 'Ventes prévues par jour', labels: f.forecast.map((r) => shortDay(r.day)), titles: f.forecast.map((r) => day(r.day)), format: money, height: 170, table: false, series: [{ name: 'Prévision', color: 'var(--series-1)', area: true, values: f.forecast.map((r) => r.value) }] })));
}
function ranking(title, rows, size, text, open) {
  const top = Math.max(...rows.map(size), 1);
  return card(title, null, h('ol', { class: 'bars' }, rows.map((r) => h('li', null, h('div', { class: 'row between' }, h('button', { type: 'button', class: 'linkish clip', onclick: () => open(r.id) }, r.name), h('span', { class: 'num muted small' }, text(r))), meter(size(r) / top)))));
}
function firstSteps(d) {
  const run = (label) => createItems().find((i) => i.label === label)?.run;
  const step = (done, label, name, action) => h('button', { type: 'button', disabled: done || !action, onclick: action }, h('span', { class: done ? 'good' : '' }, icon(done ? 'circle-check' : name)), label);
  return card('Pour commencer', null, h('div', { class: 'steps' },
    session.data.can.admin && step(session.data.settings.company_name !== 'Mon Entreprise', 'Présenter l’entreprise', 'building-2', () => { location.hash = '#/parametres'; }),
    step(d.has_products, 'Ajouter un produit', 'package', run('Nouveau produit')), step(d.has_customers, 'Ajouter un client', 'user-plus', run('Nouveau client')), step(false, 'Créer une facture', 'receipt-text', run('Nouvelle facture'))));
}
