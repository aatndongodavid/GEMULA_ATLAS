// Démarrage, connexion, navigation et menus.
import { api, session } from './api.js';
import { plural } from './format.js';
import { bindForm, button, empty, fail, field, h, icon, iconButton, initials, menuButton, skeleton } from './ui.js';
import { createItems, onDataChange } from './actions.js';
import { openPalette } from './palette.js';
import { savePrefs } from './prefs.js';

const app = document.getElementById('app');
export const VIEWS = {
  accueil: { title: 'Accueil', icon: 'layout-dashboard', group: 'Piloter', load: () => import('./views/home.js') },
  previsions: { title: 'Prévisions', icon: 'chart-line', group: 'Piloter', load: () => import('./views/forecast.js') },
  factures: { title: 'Factures', icon: 'receipt-text', group: 'Gérer', count: 'invoices', load: () => import('./views/invoices.js') },
  stock: { title: 'Stock', icon: 'package', group: 'Gérer', count: 'stock', load: () => import('./views/stock.js') },
  clients: { title: 'Clients', icon: 'users-round', group: 'Gérer', load: () => import('./views/customers.js') },
  activite: { title: 'Activité', icon: 'history', group: 'Administrer', admin: true, load: () => import('./views/activity.js') },
  utilisateurs: { title: 'Utilisateurs', icon: 'shield-user', group: 'Administrer', admin: true, load: () => import('./views/users.js') },
  parametres: { title: 'Paramètres', icon: 'settings', group: 'Administrer', load: () => import('./views/settings.js') },
};
const DOCK = ['accueil', 'factures', 'stock', 'clients'];
const COUNT_LABEL = { invoices: (n) => plural(n, 'facture en retard', 'factures en retard'), stock: (n) => plural(n, 'produit à commander', 'produits à commander') };
const visible = () => Object.entries(VIEWS).filter(([, v]) => !v.admin || session.data.can.admin);
let ui, counts = { invoices: 0, stock: 0 }, renderId = 0;

/* ---------- Connexion ---------- */
function loginScreen() {
  const problem = h('div', { class: 'alert', role: 'alert', hidden: true });
  const save = h('button', { type: 'submit', class: 'btn primary' }, 'Se connecter');
  const form = h('form', { class: 'login__box glass' }, h('img', { src: '/static/img/gemula-logo.webp', alt: 'Gemula' }), h('h1', null, 'Bienvenue sur Atlas'),
    field({ name: 'username', label: 'Identifiant', autocomplete: 'username', required: true, autocapitalize: 'none' }),
    field({ name: 'password', label: 'Mot de passe', type: 'password', autocomplete: 'current-password', required: true }), problem, save);
  bindForm(form, save, problem, async (values) => { session.data = await api('/login', { method: 'POST', body: values }); enter(); });
  app.replaceChildren(h('main', { class: 'login' }, form));
  document.title = 'Connexion · Gemula Atlas';
  form.elements.username.focus();
}
function passwordScreen() {
  const problem = h('div', { class: 'alert', role: 'alert', hidden: true });
  const save = h('button', { type: 'submit', class: 'btn primary' }, 'Enregistrer et continuer');
  const form = h('form', { class: 'login__box glass' }, h('h1', null, 'Choisissez votre mot de passe'), h('p', { class: 'muted' }, 'Le mot de passe actuel est provisoire. Vous seul devez connaître le prochain.'),
    field({ name: 'current', label: 'Mot de passe actuel', type: 'password', autocomplete: 'current-password', required: true }),
    field({ name: 'new', label: 'Nouveau mot de passe', type: 'password', required: true, minlength: '8', hint: 'Au moins 8 caractères' }), problem, save);
  bindForm(form, save, problem, async (values) => { session.data = await api('/password', { method: 'POST', body: values }); enter(); });
  app.replaceChildren(h('main', { class: 'login' }, form));
  form.elements.current.focus();
}
function enter() {
  if (session.data.user.must_change_password) passwordScreen();
  else { shell(); route(); refreshCounts(); }
}
session.onExpired = () => { if (session.data) { session.data = null; document.querySelectorAll('dialog').forEach((d) => d.close()); loginScreen(); } };

/* ---------- Structure ---------- */
function navLink(key, view, place) {
  const count = view.count && h('span', { class: 'count', hidden: true, 'data-count': view.count });
  return place === 'side'
    ? h('a', { class: 'side__link', href: `#/${key}`, 'data-view': key }, icon(view.icon), h('span', { class: 'side__text' }, view.title), count)
    : h('a', { class: 'dock__item', href: `#/${key}`, 'data-view': key, 'aria-label': view.title }, icon(view.icon), h('span', { class: 'dock__label' }, h('span', null, view.title)), count);
}
function userMenu() {
  const theme = window.atlasPrefs.theme;
  return [{ head: session.data.user.role_label },
    { label: 'Thème automatique', icon: 'monitor', checked: theme === 'auto', run: () => savePrefs({ theme: 'auto' }) },
    { label: 'Thème clair', icon: 'sun', checked: theme === 'light', run: () => savePrefs({ theme: 'light' }) },
    { label: 'Thème sombre', icon: 'moon', checked: theme === 'dark', run: () => savePrefs({ theme: 'dark' }) }, 'separator',
    { label: 'Paramètres', icon: 'settings', run: () => { location.hash = '#/parametres'; } },
    { label: 'Se déconnecter', icon: 'log-out', run: async () => { await api('/logout', { method: 'POST' }).catch(() => {}); session.data = null; location.hash = ''; loginScreen(); } }];
}
function shell() {
  const { user, settings } = session.data;
  const groups = Object.groupBy ? Object.groupBy(visible(), ([, v]) => v.group) : visible().reduce((all, e) => { (all[e[1].group] ||= []).push(e); return all; }, {});
  const lens = h('span', { class: 'lens', hidden: true, 'aria-hidden': 'true' });
  const nav = h('nav', { class: 'side__nav', 'aria-label': 'Menu principal' }, lens,
    Object.entries(groups).map(([name, entries]) => h('div', null, h('p', { class: 'side__title' }, h('span', null, name)), entries.map(([key, v]) => navLink(key, v, 'side')))));
  const rail = iconButton('Réduire le menu', 'panel-left', { onclick: () => { savePrefs({ rail: !window.atlasPrefs.rail }); label(); setTimeout(moveLens, 0); } });
  const label = () => { const text = window.atlasPrefs.rail ? 'Agrandir le menu' : 'Réduire le menu'; rail.setAttribute('aria-label', text); rail.title = text; };
  label();
  const me = menuButton(h('button', { type: 'button', class: 'me', 'aria-label': `Compte de ${user.full_name || user.username}` }, h('span', { class: 'avatar' }, initials(user.full_name || user.username)),
    h('span', { class: 'side__text grow' }, h('strong', { class: 'clip', style: 'display:block' }, user.full_name || user.username), h('span', { class: 'muted small' }, user.role_label))), userMenu);
  const side = h('aside', { class: 'side' }, h('div', { class: 'side__panel glass' },
    h('div', { class: 'side__head' }, h('a', { class: 'brand', href: '#/accueil', 'aria-label': 'Atlas, accueil' }, h('img', { src: '/static/img/gemula-drapeau.webp', alt: '' }), h('span', { class: 'grow' }, h('b', null, 'Atlas'), h('small', { class: 'clip' }, settings.company_name))), rail),
    nav, h('div', { class: 'side__foot' }, me)));

  // Grande fenêtre : toutes les pages tiennent dans le dock. Fenêtre étroite : quatre pages, le reste dans « Plus ».
  const extra = visible().filter(([key]) => !DOCK.includes(key));
  const more = menuButton(h('button', { type: 'button', class: 'dock__item dock__more', 'aria-label': 'Plus' }, icon('ellipsis')),
    () => (matchMedia('(max-width: 820px)').matches ? [...extra.map(([key, v]) => ({ label: v.title, icon: v.icon, run: () => { location.hash = `#/${key}`; } })), 'separator', ...userMenu().filter((i) => i.label !== 'Paramètres')] : userMenu()));
  const dock = h('div', { class: 'dock-wrap' }, h('nav', { class: 'dock glass', 'aria-label': 'Menu principal' }, DOCK.map((key) => navLink(key, VIEWS[key], 'dock')), extra.map(([key, v]) => { const link = navLink(key, v, 'dock'); link.classList.add('dock__extra'); return link; }), more));

  const title = h('h1', { class: 'clip' });
  const dot = h('span', { class: 'dot', hidden: true });
  const bell = menuButton(h('button', { type: 'button', class: 'iconbtn', 'aria-label': 'Alertes', title: 'Alertes' }, icon('bell'), dot), () => {
    const items = Object.entries(counts).filter(([, n]) => n > 0).map(([key, n]) => ({ label: COUNT_LABEL[key](n), icon: key === 'stock' ? 'package' : 'clock', hint: 'Ouvrir la liste',
      run: () => { location.hash = key === 'stock' ? '#/stock?filtre=low' : '#/factures?filtre=late'; } }));
    return items.length ? [{ head: 'À traiter' }, ...items] : [{ label: 'Rien à signaler', icon: 'circle-check', run: () => {} }];
  });
  const search = h('button', { type: 'button', class: 'searchbtn', 'aria-label': 'Rechercher', 'aria-keyshortcuts': 'Control+K Meta+K', onclick: () => openPalette(visible()) }, icon('search'), h('span', null, 'Rechercher'), h('kbd', null, /Mac|iP/.test(navigator.platform) ? '⌘ K' : 'Ctrl K'));
  const items = createItems();
  const create = items.length > 0 && menuButton(button('Créer', { icon: 'plus', kind: 'primary create', 'aria-label': 'Créer' }), createItems);
  const main = h('main', { id: 'main', tabindex: '-1' }, h('div', { class: 'topbar glass' }, h('div', { class: 'title' }, h('img', { src: '/static/img/gemula-drapeau.webp', alt: '' }), title), search, bell, create), h('div', { class: 'view' }));
  app.replaceChildren(h('a', { class: 'skip', href: '#main', onclick: (e) => { e.preventDefault(); main.focus(); } }, 'Aller au contenu'), h('div', { class: 'shell' }, side, main), dock);
  ui = { nav, lens, main, title, dot, view: main.lastElementChild };
  railTips(nav);
  new ResizeObserver(moveLens).observe(nav);
}
// La lentille glisse jusqu'à la page active
function moveLens() {
  const active = ui?.nav.querySelector('[aria-current]');
  ui.lens.hidden = !active;
  if (active) ui.lens.style.transform = `translateY(${active.offsetTop}px)`;
}
function railTips(nav) {
  let tip;
  const hide = () => { tip?.remove(); tip = null; };
  const show = (event) => {
    const link = event.target.closest?.('.side__link');
    hide();
    if (!link || !window.atlasPrefs.rail) return;
    const box = link.getBoundingClientRect();
    tip = h('div', { class: 'tip', popover: 'manual', 'aria-hidden': 'true' }, VIEWS[link.dataset.view].title);
    document.body.append(tip);
    tip.showPopover();
    tip.style.left = `${box.right + 14}px`;
    tip.style.top = `${box.top + box.height / 2 - tip.offsetHeight / 2}px`;
  };
  for (const name of ['pointerover', 'focusin']) nav.addEventListener(name, show);
  for (const name of ['pointerleave', 'focusout', 'click']) nav.addEventListener(name, hide);
}

export async function refreshCounts() {
  try { counts = await api('/counts'); } catch { return; }
  document.querySelectorAll('[data-count]').forEach((el) => {
    const n = counts[el.dataset.count];
    el.hidden = !n;
    el.replaceChildren(h('span', { 'aria-hidden': 'true' }, n > 99 ? '99+' : n), h('span', { class: 'sr' }, `, ${COUNT_LABEL[el.dataset.count](n)}`));
    const dock = el.closest('.dock__item');
    dock?.setAttribute('aria-label', VIEWS[dock.dataset.view].title + (n ? `, ${COUNT_LABEL[el.dataset.count](n)}` : ''));
  });
  if (ui) ui.dot.hidden = !(counts.invoices + counts.stock);
}

/* ---------- Routes ---------- */
async function route({ quiet = false } = {}) {
  if (!session.data || session.data.user.must_change_password) return;
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  const known = VIEWS[path] && (!VIEWS[path].admin || session.data.can.admin);
  const key = known ? path : 'accueil', view = VIEWS[key], mine = ++renderId;
  document.title = `${view.title} · Gemula Atlas`;
  ui.title.textContent = view.title;
  document.querySelectorAll('[data-view]').forEach((el) => (el.dataset.view === key ? el.setAttribute('aria-current', 'page') : el.removeAttribute('aria-current')));
  document.querySelector('.dock__more').classList.toggle('active', !DOCK.includes(key));
  moveLens();
  const page = h('div', { class: 'view', style: quiet ? 'animation:none' : null });
  const wait = quiet ? 0 : setTimeout(() => { if (mine === renderId) ui.view.replaceChildren(skeleton(90), skeleton(320)); }, 150);
  try { await (await view.load()).render(page, new URLSearchParams(query)); } catch (error) {
    if (error.status === 401) return;
    console.error(error);
    page.replaceChildren(h('div', { class: 'card' }, empty('circle-alert', 'La page ne s’est pas chargée', error.message, button('Réessayer', { onclick: () => route() }))));
  }
  clearTimeout(wait);
  if (mine !== renderId || !session.data) return;
  ui.view.replaceWith(page);
  ui.view = page;
  if (!quiet) { scrollTo(0, 0); if (document.activeElement === document.body || document.activeElement?.closest('.side, .dock')) ui.main.focus({ preventScroll: true }); }
}
addEventListener('hashchange', () => route());
onDataChange(() => { route({ quiet: true }); refreshCounts(); });
addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && session.data && !session.data.user.must_change_password) {
    event.preventDefault();
    if (!document.querySelector('dialog[open]')) openPalette(visible());
  }
});
addEventListener('atlas:identity', async () => { session.data = await api('/me'); shell(); route({ quiet: true }); refreshCounts(); });

try { session.data = await api('/me'); } catch (error) { if (error.status !== 401) fail(error); }
if (session.data) enter(); else loginScreen();
