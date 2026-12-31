import { api, session } from '../api.js';
import { exportFile } from '../actions.js';
import { savePrefs } from '../prefs.js';
import { bindForm, busy, button, card, field, formDialog, h, segmented, toast } from '../ui.js';

const ACCENTS = [['orange', 'Orange Gemula', '#ff5a10'], ['bleu', 'Bleu', '#3b82f6'], ['vert', 'Vert', '#15925a'], ['violet', 'Violet', '#8b5cf6']];
const setting = (title, hint, control) => h('div', { class: 'setting' }, h('div', null, h('strong', null, title), hint && h('p', { class: 'muted small' }, hint)), control);

export async function render(page) {
  const admin = session.data.can.admin;
  const values = admin && await api('/settings');
  page.append(h('div', { class: 'cols' }, h('div', { class: admin ? 'c7' : 'c8' }, admin ? company(values) : look()), admin && h('div', { class: 'c5 stack', style: 'gap:18px' }, look(), logo(values), security(admin)), !admin && h('div', { class: 'c4' }, security(admin))));
}
function look() {
  const p = window.atlasPrefs;
  const pick = (key, label, options) => segmented(label, options, p[key], (value) => savePrefs({ [key]: value }));
  const swatches = h('div', { class: 'swatches', role: 'group', 'aria-label': 'Couleur principale' }, ACCENTS.map(([key, name, color]) => h('button', { type: 'button', 'aria-label': name, title: name, 'aria-pressed': String(p.accent === key), style: `--c:${color}`,
    onclick: (event) => { savePrefs({ accent: key }); for (const b of event.currentTarget.parentElement.children) b.setAttribute('aria-pressed', String(b === event.currentTarget)); } })));
  return card('Apparence', null, h('p', { class: 'muted small', style: 'margin:-8px 0 6px' }, 'Pour vous seul, sur cet appareil.'),
    setting('Thème', null, pick('theme', 'Thème', [['auto', 'Auto'], ['light', 'Clair'], ['dark', 'Sombre']])), setting('Couleur', null, swatches),
    setting('Menu', 'Fenêtre étroite : toujours le dock', pick('nav', 'Menu', [['side', 'Latéral'], ['dock', 'Dock']])), setting('Densité', null, pick('density', 'Densité', [['confort', 'Confort'], ['compact', 'Compacte']])),
    setting('Animations', null, h('input', { type: 'checkbox', class: 'switch', 'aria-label': 'Animations', checked: p.motion, onchange: (e) => savePrefs({ motion: e.target.checked }) })));
}
function company(v) {
  const problem = h('div', { class: 'alert', role: 'alert', hidden: true });
  const save = h('button', { type: 'submit', class: 'btn primary' }, 'Enregistrer');
  const group = (title, fields) => h('div', { class: 'stack' }, h('h3', null, title), h('div', { class: 'grid2' }, fields.map((f) => field({ ...f, value: v[f.name] }))));
  const n = (name, label, more) => ({ name, label, type: 'number', step: '1', required: true, ...more });
  const form = h('form', { class: 'stack', style: 'gap:24px' }, group('Coordonnées, affichées sur les factures', [{ name: 'company_name', label: 'Nom', required: true }, { name: 'company_tax_id', label: 'N° fiscal' }, { name: 'company_phone', label: 'Téléphone' }, { name: 'company_email', label: 'E-mail' }, { name: 'company_address', label: 'Adresse', wide: true }]),
    group('Facturation', [{ name: 'currency', label: 'Monnaie', required: true, maxlength: '8', hint: 'FCFA, XAF, €…' }, n('vat_rate', 'TVA (%)', { step: 'any', max: '100' }), n('payment_terms', 'Délai de paiement (jours)', { max: '365' }), n('reminder_delay', 'Relancer après (jours de retard)', { max: '365' })]),
    group('Stock et prévisions', [n('stock_alert_threshold', 'Seuil d’alerte par défaut', { hint: 'Proposé pour les nouveaux produits' }), n('forecast_horizon', 'Durée de prévision (jours)', { min: '7', max: '90' }), n('supplier_delay', 'Délai de livraison fournisseur (jours)', { max: '60', hint: 'Entre la commande et la réception' }), n('order_cover', 'Jours couverts par une commande', { min: '1', max: '60', hint: 'Le temps entre deux commandes' })]), problem, h('div', null, save));
  bindForm(form, save, problem, async (values) => { await api('/settings', { method: 'PUT', body: values }); toast('Paramètres enregistrés'); dispatchEvent(new Event('atlas:identity')); });
  return card('Entreprise', null, form);
}
function logo(v) {
  const preview = h('img', { class: 'logo-preview', alt: 'Logo de l’entreprise', src: v.has_logo ? `/api/logo?${Date.now()}` : '', hidden: !v.has_logo });
  const input = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, onchange: () => busy(choose, async () => {
    if (!input.files[0]) return;
    await api('/logo', { method: 'PUT', raw: input.files[0] });
    input.value = '';
    preview.src = `/api/logo?${Date.now()}`;
    preview.hidden = false;
    toast('Logo enregistré');
  }) });
  const choose = button(v.has_logo ? 'Changer' : 'Choisir une image', { icon: 'upload', onclick: () => input.click() });
  return card('Logo sur les factures', null, h('div', { class: 'row wrap' }, preview, choose, input), h('p', { class: 'muted small', style: 'margin-top:10px' }, 'PNG, JPEG ou WebP, 5 Mo au maximum.'));
}
function security(admin) {
  const backup = button('Télécharger', { icon: 'download', small: true, onclick: () => exportFile('/backup', backup) });
  return card('Sécurité', null, setting('Mot de passe', null, button('Changer', { icon: 'lock', small: true, onclick: () => formDialog({ title: 'Changer de mot de passe', width: 460, fields: [
    { name: 'current', label: 'Mot de passe actuel', type: 'password', autocomplete: 'current-password', required: true, wide: true }, { name: 'new', label: 'Nouveau mot de passe', type: 'password', required: true, minlength: '8', hint: 'Au moins 8 caractères', wide: true }],
  submit: async (values) => { await api('/password', { method: 'POST', body: values }); toast('Mot de passe modifié'); } }) })),
  admin && setting('Sauvegarde', 'Toute la base dans un fichier. Gardez-en une copie ailleurs que sur cet ordinateur.', backup), h('p', { class: 'muted small', style: 'margin-top:12px' }, `Gemula Atlas ${session.data.version}`));
}
