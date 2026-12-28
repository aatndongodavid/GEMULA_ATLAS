import { api, session } from '../api.js';
import { exportFile } from '../actions.js';
import { chart } from '../charts.js';
import { day, money, month, num, percent, plural, shortDay } from '../format.js';
import { button, card, empty, fail, h, icon, segmented, skeleton } from '../ui.js';

const WEEK = ['Lun.', 'Mar.', 'Mer.', 'Jeu.', 'Ven.', 'Sam.', 'Dim.'];
const LONG = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
const state = { metric: 'revenue', horizon: null };

export async function render(page) {
  const preferred = session.data.settings.forecast_horizon;
  state.horizon ??= String(preferred);
  const horizons = [...new Set([14, 30, 60, 90, preferred])].sort((a, b) => a - b);
  const [flow, months] = await Promise.all([api('/cashflow'), api('/monthly')]);
  const main = h('div', { class: 'stack', style: 'gap:18px' });
  const pdf = button('Rapport PDF', { icon: 'file-text', onclick: () => exportFile(`/report.pdf?horizon=${state.horizon}`, pdf) });
  let turn = 0;
  const load = async () => {
    const mine = ++turn;
    main.replaceChildren(skeleton(420));
    try { const f = await api(`/forecast?metric=${state.metric}&horizon=${state.horizon}`); if (mine === turn) main.replaceChildren(...sales(f)); } catch (error) { if (mine === turn) main.replaceChildren(card(null, null, empty('circle-alert', 'Prévision indisponible', error.message))); fail(error); }
  };
  page.append(h('div', { class: 'toolbar' }, segmented('Mesure', [['revenue', 'Ventes TTC'], ['quantity', 'Quantités vendues']], state.metric, (m) => { state.metric = m; load(); }),
    segmented('Durée', horizons.map((n) => [String(n), `${n} jours`]), state.horizon, (n) => { state.horizon = n; load(); }), h('span', { class: 'grow' }), pdf), main,
  h('div', { class: 'cols' }, h('div', { class: 'c7' }, card('Ventes TTC par mois', null, chart({ label: 'Ventes TTC des 12 derniers mois', kind: 'bar', labels: months.map((m) => month(m.month)), format: money, series: [{ name: 'Ventes TTC', color: 'var(--series-2)', values: months.map((m) => m.total) }] }))),
    h('div', { class: 'c5' }, card('Encaissements attendus', null, chart({ label: 'Encaissements attendus par mois', kind: 'bar', labels: flow.map((m) => month(m.month)), format: money,
      series: [{ name: 'Factures émises', color: 'var(--series-2)', values: flow.map((m) => m.due) }, { name: 'Ventes estimées', color: 'var(--series-1)', values: flow.map((m) => m.estimated) }] }), h('p', { class: 'muted small', style: 'margin-top:8px' }, 'Les retards comptent dans le premier mois. Ventes estimées : 80 % de la moyenne des 90 derniers jours, encaissées après le délai de paiement habituel de vos clients.')))));
  load();
}

function sales(f) {
  const show = state.metric === 'revenue' ? money : (v) => num(v);
  if (!f.ready) return [card(null, null, empty('sparkles', 'Encore un peu de patience', `Il faut au moins ${f.days_needed} jours d’historique, dont ${f.active_needed} avec des ventes. Vous en avez ${f.days}, dont ${f.active_days} avec des ventes.`))];
  const past = f.history.slice(-60), future = f.forecast, gap = Array(past.length).fill(null), all = [...past, ...future];
  const change = f.previous_total ? ((f.total - f.previous_total) / f.previous_total) * 100 : null;
  const best = f.weekday.indexOf(Math.max(...f.weekday));
  return [card(`Ventes attendues sur ${plural(f.horizon, 'jour')}`, null,
    h('p', { class: 'big' }, show(f.total)), h('p', { class: 'muted', style: 'margin:4px 0 16px' }, `Probablement entre ${show(f.total_low)} et ${show(f.total_high)} (8 chances sur 10).`, change !== null && ` Soit ${percent(change)} par rapport aux ${f.horizon} derniers jours.`),
    chart({ label: 'Ventes des 60 derniers jours et prévision', labels: all.map((r) => shortDay(r.day)), titles: all.map((r) => day(r.day)), format: show, height: 300,
      series: [{ name: 'Ventes', color: 'var(--series-2)', values: [...past.map((r) => r.value), ...future.map(() => null)] }, { name: 'Prévision', color: 'var(--series-1)', dash: true, values: [...gap, ...future.map((r) => r.value)] }],
      band: { name: 'Fourchette probable', color: 'var(--series-1)', low: [...gap, ...future.map((r) => r.low)], high: [...gap, ...future.map((r) => r.high)] } })),
  h('div', { class: 'cols' }, h('div', { class: 'c6' }, card('Votre semaine type', null, h('p', { class: 'muted', style: 'margin-bottom:12px' }, `Le meilleur jour est le ${LONG[best]}, avec ${show(f.weekday[best])} en moyenne.`), chart({ label: 'Ventes moyennes par jour de la semaine', kind: 'bar', labels: WEEK, titles: LONG, format: show, height: 200, series: [{ name: 'Moyenne', color: 'var(--series-2)', values: f.weekday }] }))),
    h('div', { class: 'c6' }, card('Peut-on s’y fier ?', null, h('div', { class: 'stack' }, h('p', null, f.check.error_pct === null ? 'Aucune vente récente : la prévision ne peut pas être vérifiée.' : `Atlas a rejoué ${plural(f.check.periods, 'période passée', 'périodes passées')} de ${f.check.days} jours sans regarder la suite : il s’est trompé de ${num(f.check.error_pct)} % en moyenne. Sur la dernière, ${show(f.check.predicted)} prévus pour ${show(f.check.actual)} réalisés.`),
      f.softened.length > 0 && h('p', { class: 'note' }, icon('info'), h('span', null, `Vente exceptionnelle limitée dans le calcul : ${f.softened.slice(-3).map(day).join(', ')}. Elle ne se répétera sans doute pas.`)),
      h('p', { class: 'muted' }, 'C’est une indication, pas une promesse : le modèle ne connaît ni vos promotions, ni les jours fériés, ni les gros contrats à venir.'), expert(f.expert, show)))))];
}
function expert(e, show) {
  const p = (v) => (v === null ? '–' : num(v, 3));
  const row = (label, value) => h('tr', null, h('td', null, label), h('td', null, value));
  return h('details', { class: 'expert' }, h('summary', null, 'Détails pour les experts'), h('div', { class: 'stack' }, h('div', { class: 'scroll' }, h('table', { class: 'mini' }, h('tbody', null, row('Modèle principal', e.model), row('AIC', e.aic === null ? '–' : num(e.aic, 1)), row('Stationnarité, ADF (p)', p(e.adf_p)), row('Stationnarité, KPSS (p)', p(e.kpss_p)), row('Résidus, Ljung-Box (p)', p(e.ljung_box_p))))),
    h('h3', null, 'Erreur moyenne par jour et poids dans la prévision'), h('div', { class: 'scroll' }, h('table', { class: 'mini' }, h('tbody', null, e.ranking.map((r) => row(r.model, `${show(r.mae)} · ${num(r.weight * 100)} %`))))),
    e.acf.length > 0 && [h('h3', null, 'Autocorrélation, décalages 1 à 21'), chart({ label: 'Autocorrélation en valeur absolue', kind: 'bar', labels: e.acf.slice(1).map((_, i) => String(i + 1)), titles: e.acf.slice(1).map((_, i) => `Décalage ${i + 1}`), format: (v) => num(v, 2), height: 150, table: false, series: [{ name: 'Valeur absolue', color: 'var(--series-2)', values: e.acf.slice(1).map((v) => Math.abs(v ?? 0)) }] })]));
}
