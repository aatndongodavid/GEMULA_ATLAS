import { api } from '../api.js';
import { isoDay, longDay, stamp, time } from '../format.js';
import { empty, fail, h, icon, pager } from '../ui.js';

const ACTIONS = { login: ['Connexion', 'key-round'], password_changed: ['Mot de passe modifié', 'lock'], stock_movement: ['Mouvement de stock', 'arrow-down-to-line'], product_created: ['Produit ajouté', 'package'], product_updated: ['Produit modifié', 'pencil'], customer_created: ['Client ajouté', 'user-plus'], customer_updated: ['Client modifié', 'pencil'],
  invoice_created: ['Facture créée', 'receipt-text'], invoice_export_pdf: ['Facture exportée', 'file-text'], payment_recorded: ['Paiement enregistré', 'banknote'], user_created: ['Utilisateur ajouté', 'user-plus'], user_updated: ['Utilisateur modifié', 'shield-user'], settings_updated: ['Paramètres modifiés', 'settings'], analytics_export_pdf: ['Rapport exporté', 'file-text'], backup: ['Sauvegarde', 'database'], demo: ['Démonstration', 'flask-conical'] };

export async function render(page) {
  const users = await api('/users');
  let user = '', current = 1;
  const list = h('section', { class: 'card tablecard' });
  const load = async () => {
    const data = await api(`/activity?page=${current}${user && `&user_id=${user}`}`);
    if (!data.items.length) { list.replaceChildren(empty('history', 'Aucune activité', 'Les actions de l’équipe apparaîtront ici.')); return; }
    let last = '';
    const rows = data.items.flatMap((e) => {
      const at = stamp(e.created_at), key = isoDay(at), [label, name] = ACTIONS[e.action] || [e.action, 'info'];
      const head = key !== last && h('h2', { class: 'day' }, longDay(at));
      last = key;
      return [head, h('div', { class: 'event' }, h('span', { class: 'muted' }, icon(name)), h('div', { class: 'grow' }, h('p', null, h('strong', null, label), ` par ${e.full_name || e.username || 'inconnu'}`), e.details && e.details !== label && h('p', { class: 'muted small clip' }, e.details)), h('span', { class: 'muted small num' }, time(at)))].filter(Boolean);
    });
    const pages = pager(data, (n) => { current = n; load().then(() => scrollTo(0, 0), fail); });
    list.replaceChildren(...rows, ...(pages ? [h('div', { class: 'tablefoot' }, h('span'), pages)] : []));
  };
  page.append(h('div', { class: 'toolbar' }, h('select', { class: 'input', style: 'width:auto', 'aria-label': 'Utilisateur', onchange: (e) => { user = e.target.value; current = 1; load().catch(fail); } }, h('option', { value: '' }, 'Toute l’équipe'), users.map((u) => h('option', { value: String(u.id) }, u.full_name || u.username)))), list);
  await load();
}
