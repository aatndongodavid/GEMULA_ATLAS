import { api, session } from '../api.js';
import { changed } from '../actions.js';
import { dateTime } from '../format.js';
import { avatar, button, chip, dataTable, formDialog, h, opener } from '../ui.js';

const ROLES = [['manager', 'Manager'], ['commercial', 'Commercial'], ['stock_manager', 'Gestionnaire de stock'], ['admin', 'Administrateur']];
const label = (role) => ROLES.find(([key]) => key === role)?.[1] || role;

export async function render(page) {
  const users = await api('/users');
  page.append(h('div', { class: 'toolbar' }, h('p', { class: 'muted lead' }, 'Le manager gère tout sauf l’équipe et les paramètres. Le commercial vend. Le gestionnaire de stock gère les produits.'), button('Ajouter une personne', { icon: 'user-plus', kind: 'primary', onclick: () => edit() })),
    h('section', { class: 'card tablecard' }, dataTable({ label: 'Utilisateurs', rows: users, onopen: edit, actions: { name: (u) => u.full_name || u.username, items: (u) => [{ label: 'Modifier', icon: 'pencil', run: () => edit(u) }] }, columns: [
      { label: 'Personne', cell: (u) => h('div', { class: 'row' }, avatar(u.full_name || u.username), opener(u.full_name || u.username, u.username, () => edit(u))) }, { label: 'Rôle', cell: (u) => label(u.role) }, { label: 'Dernière connexion', optional: true, cell: (u) => dateTime(u.last_login) },
      { label: 'Accès', cell: (u) => (!u.active ? chip('Désactivé', '', 'lock') : u.must_change_password ? chip('Mot de passe provisoire', 'warn', 'key-round') : chip('Actif', 'good', 'circle-check')) }] })));
}
function edit(user) {
  formDialog({ title: user ? `Modifier ${user.full_name || user.username}` : 'Ajouter une personne', submitLabel: user ? 'Enregistrer' : 'Ajouter', fields: [
    { name: 'full_name', label: 'Nom complet', value: user?.full_name, required: true }, ...(user ? [] : [{ name: 'username', label: 'Identifiant', required: true, pattern: '[A-Za-z0-9._\\-]+', hint: 'Lettres, chiffres, point ou tiret', autocapitalize: 'none' }]),
    { name: 'role', label: 'Rôle', type: 'select', value: user?.role ?? 'manager', options: ROLES }, { name: 'email', label: 'E-mail', type: 'email', value: user?.email },
    { name: 'password', label: user ? 'Nouveau mot de passe' : 'Mot de passe provisoire', type: 'password', required: !user, minlength: '8', hint: user ? 'Laisser vide pour ne pas le changer' : 'Au moins 8 caractères. À changer à la première connexion.' },
    h('label', { class: 'row wide' }, h('input', { type: 'checkbox', class: 'switch', name: 'active', checked: user ? Boolean(user.active) : true }), 'Peut se connecter')],
  submit: async (values) => {
    await api(user ? `/users/${user.id}` : '/users', { method: user ? 'PUT' : 'POST', body: values });
    changed(user ? 'Modifications enregistrées' : 'Personne ajoutée');
    if (user?.id === session.data.user.id) dispatchEvent(new Event('atlas:identity'));
  } });
}
