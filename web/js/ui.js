// Briques d'interface. Tout le texte passe par textContent : aucune donnée n'est interprétée comme du HTML.
import { ICONS } from './icons.js';
import { api, ApiError } from './api.js';

export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'style') el.style.cssText = value;
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (key in el && !['list', 'form', 'popover', 'width', 'height'].includes(key) && typeof value !== 'string') el[key] = value;
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = ICONS[name]; // constantes du projet, jamais des données
  return svg;
}

let ids = 0;
export const uid = (prefix = 'a') => `${prefix}${++ids}`;
export const button = (label, { icon: name, kind = '', small, ...props } = {}) =>
  h('button', { type: 'button', class: `btn ${kind} ${small ? 'sm' : ''}`, ...props }, name && icon(name), h('span', null, label));
export const iconButton = (label, name, props = {}) =>
  h('button', { type: 'button', class: 'iconbtn', 'aria-label': label, title: label, ...props }, icon(name));
export const chip = (label, tone, name) => h('span', { class: `chip ${tone}` }, name && icon(name), label);
export const initials = (name) => (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
export const avatar = (name) => h('span', { class: 'avatar soft', 'aria-hidden': 'true' }, initials(name));
export const empty = (name, title, text, action) => h('div', { class: 'empty' }, icon(name), h('h2', null, title), h('p', null, text), action);
export const skeleton = (height = 160) => h('div', { class: 'skeleton', style: `min-height:${height}px`, role: 'status' }, h('span', { class: 'sr' }, 'Chargement'));
export const card = (title, action, ...body) => h('section', { class: 'card' }, title && h('header', null, h('h2', null, title), action), body);
export const meter = (ratio, tone) => h('div', { class: 'meter', 'aria-hidden': 'true' }, h('i', { style: `width:${Math.max(0, Math.min(1, ratio)) * 100}%;${tone ? `--c:var(--${tone})` : ''}` }));

/* ---------- Messages ---------- */
export function toast(message, tone = 'good') {
  const host = document.getElementById('toasts');
  const item = h('div', { class: 'toast' }, h('span', { class: tone }, icon(tone === 'good' ? 'circle-check' : 'circle-alert')), message);
  host.replaceChildren(item);
  if (host.matches(':popover-open')) host.hidePopover(); // repasse au-dessus d'un dialogue ouvert
  host.showPopover();
  setTimeout(() => { item.remove(); if (!host.children.length) host.hidePopover(); }, tone === 'good' ? 3500 : 6500);
}
export const fail = (error) => { if (error.name !== 'AbortError' && error.status !== 401) toast(error.message, 'bad'); };

export async function busy(btn, task) {
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  try { return await task(); } catch (error) { if (!(error instanceof ApiError)) console.error(error); fail(error); } finally { btn.disabled = false; btn.removeAttribute('aria-busy'); }
}

/* ---------- Menus ---------- */
// items : { label, hint, icon, run, checked } | 'separator' | { head }
export function openMenu(trigger, items) {
  const menu = h('div', { class: 'menu glass', popover: 'auto', role: 'menu' });
  for (const item of items.filter(Boolean)) {
    if (item === 'separator') menu.append(h('hr'));
    else if (item.head) menu.append(h('div', { class: 'menu__head' }, item.head));
    else menu.append(h('button', {
      type: 'button', class: 'menu__item', role: item.checked === undefined ? 'menuitem' : 'menuitemradio',
      'aria-checked': item.checked === undefined ? null : String(item.checked), tabindex: '-1',
      onclick: () => { menu.hidePopover(); item.run(); },
    }, item.icon && icon(item.icon), h('span', { class: 'grow' }, item.label, item.hint && h('small', null, item.hint)), item.checked && icon('circle-check')));
  }
  // Dans un dialogue modal, le menu doit en faire partie pour rester utilisable
  (trigger.closest('dialog') || document.body).append(menu);
  menu.showPopover();
  const place = () => {
    const t = trigger.getBoundingClientRect(), w = menu.offsetWidth, m = menu.offsetHeight;
    const alignRight = t.left + w > innerWidth - 10;
    const above = t.bottom + m + 8 > innerHeight && t.top > innerHeight - t.bottom;
    menu.style.left = `${Math.max(10, alignRight ? Math.min(t.right, innerWidth - 10) - w : t.left)}px`;
    menu.style.top = `${Math.max(10, above ? t.top - m - 8 : Math.min(t.bottom + 8, innerHeight - m - 10))}px`;
    menu.style.transformOrigin = `${above ? 'bottom' : 'top'} ${alignRight ? 'right' : 'left'}`;
  };
  place();
  trigger.setAttribute('aria-expanded', 'true');
  const entries = [...menu.querySelectorAll('.menu__item')];
  (entries.find((e) => e.getAttribute('aria-checked') === 'true') || entries[0])?.focus();
  menu.addEventListener('keydown', (event) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    const index = entries.indexOf(document.activeElement);
    if (step) entries[(index + step + entries.length) % entries.length].focus();
    else if (event.key === 'Home') entries[0].focus();
    else if (event.key === 'End') entries.at(-1).focus();
    else if (event.key === 'Tab') { menu.hidePopover(); return; } else return;
    event.preventDefault();
  });
  menu.addEventListener('toggle', (event) => {
    if (event.newState !== 'closed') return;
    trigger.setAttribute('aria-expanded', 'false');
    if (menu.contains(document.activeElement) || document.activeElement === document.body) trigger.focus();
    menu.remove();
  });
}
export const menuButton = (trigger, items) => {
  trigger.setAttribute('aria-haspopup', 'menu');
  trigger.setAttribute('aria-expanded', 'false');
  trigger.addEventListener('click', (event) => { event.stopPropagation(); openMenu(trigger, typeof items === 'function' ? items() : items); });
  return trigger;
};

/* ---------- Onglets glissants ---------- */
export function segmented(label, options, value, onchange) {
  const pill = h('span', { class: 'seg__pill', 'aria-hidden': 'true' });
  const root = h('div', { class: 'seg', role: 'group', 'aria-label': label }, pill);
  const buttons = options.map(([key, text, count]) => {
    const counter = count === undefined ? null : h('span', null, count);
    return h('button', { type: 'button', 'data-key': key, onclick: () => { if (value !== key) { value = key; mark(); onchange(key); } } }, text, counter);
  });
  root.append(...buttons);
  const mark = () => {
    for (const b of buttons) {
      const on = b.dataset.key === String(value);
      b.setAttribute('aria-pressed', String(on));
      if (on) { pill.style.width = `${b.offsetWidth}px`; pill.style.transform = `translateX(${b.offsetLeft}px)`; }
    }
  };
  mark();
  new ResizeObserver(mark).observe(root);
  root.setCounts = (counts) => { for (const b of buttons) if (counts[b.dataset.key] !== undefined) b.querySelector('span').textContent = counts[b.dataset.key]; mark(); };
  return root;
}

/* ---------- Dialogues ---------- */
export function openDialog({ title, body, foot, drawer = false, width, onclose }) {
  const id = uid('t');
  const close = () => {
    if (dialog.classList.contains('closing')) return;
    dialog.classList.add('closing');
    setTimeout(() => dialog.close(), document.documentElement.dataset.motion === 'on' ? 140 : 0);
  };
  const dialog = h('dialog', { class: `${drawer ? 'drawer' : 'dialog'} glass`, 'aria-labelledby': id, style: width ? `--w:${width}px` : null },
    h('div', { class: 'dlg__head' }, h('h2', { id }, title), iconButton('Fermer', 'x', { onclick: close })),
    h('div', { class: 'dlg__body' }, body), foot && h('div', { class: 'dlg__foot' }, foot));
  dialog.addEventListener('cancel', (event) => { if (event.target === dialog) { event.preventDefault(); close(); } });
  let pressedOutside = false;
  dialog.addEventListener('pointerdown', (event) => { pressedOutside = event.target === dialog; });
  dialog.addEventListener('click', (event) => { if (drawer && event.target === dialog && pressedOutside) close(); });
  dialog.addEventListener('close', () => { dialog.remove(); onclose?.(); });
  document.body.append(dialog);
  dialog.showModal();
  dialog.dismiss = close;
  return dialog;
}

/* ---------- Formulaires ---------- */
// champ : { name, label, type, value, required, hint, options, wide, ...attributs }
export function field({ name, label, type = 'text', value, hint, options, wide, ...rest }) {
  const id = uid('f');
  const props = { id, name, class: 'input', 'aria-describedby': hint ? id + 'h' : null, ...rest };
  let input;
  if (type === 'select') {
    input = h('select', props, options.map(([v, text]) => h('option', { value: String(v) }, text)));
    if (value !== undefined) input.value = String(value ?? '');
  } else if (type === 'textarea') input = h('textarea', props, value ?? '');
  else if (type === 'password') input = h('input', { type, autocomplete: 'new-password', ...props, value: value ?? '' });
  else input = h('input', { type, ...(type === 'number' ? { inputmode: 'decimal', step: 'any', min: '0' } : {}), ...props, value: value === null || value === undefined ? '' : String(value) });
  const control = type === 'password' ? h('div', { class: 'pwd' }, input, iconButton('Afficher le mot de passe', 'eye', { onclick: (e) => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    e.currentTarget.replaceChildren(icon(show ? 'eye-off' : 'eye'));
    e.currentTarget.setAttribute('aria-label', show ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
  } })) : input;
  return h('div', { class: `field ${wide ? 'wide' : ''}` }, h('label', { for: id }, label, rest.required && h('span', { class: 'muted', 'aria-hidden': 'true' }, ' *')), control, hint && h('span', { class: 'hint', id: id + 'h' }, hint));
}

export function readForm(form) {
  const values = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === 'checkbox') values[el.name] = el.checked;
    else if (el.type === 'number') values[el.name] = el.value === '' ? null : Number(el.value);
    else values[el.name] = el.value;
  }
  return values;
}

// Un formulaire dans une fenêtre : validation, erreurs près des champs, envoi
export function formDialog({ title, fields, submit, submitLabel = 'Enregistrer', intro, width, before }) {
  const id = uid('form');
  const problem = h('div', { class: 'alert', role: 'alert', hidden: true });
  const form = h('form', { id, class: 'stack' }, intro, h('div', { class: 'grid2' }, fields.map((f) => (f instanceof Node ? f : field(f)))), problem);
  const save = h('button', { type: 'submit', form: id, class: 'btn primary' }, submitLabel);
  save.setAttribute('form', id);
  const dialog = openDialog({ title, body: form, width, foot: [button('Annuler', { kind: 'quiet', onclick: () => dialog.dismiss() }), save] });
  before?.(form);
  bindForm(form, save, problem, async (values) => { await submit(values, dialog); dialog.dismiss(); });
  form.querySelector('.input:not([readonly])')?.focus();
  return dialog;
}

export function bindForm(form, save, problem, submit) {
  form.addEventListener('input', () => { problem.hidden = true; });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    problem.hidden = true;
    for (const el of form.elements) el.removeAttribute('aria-invalid');
    save.disabled = true;
    try { await submit(readForm(form)); } catch (error) {
      if (!(error instanceof ApiError)) console.error(error);
      const names = (error.fields || []).map((f) => form.elements[f]).filter((el) => el instanceof HTMLElement);
      names.forEach((el) => el.setAttribute('aria-invalid', 'true'));
      const labels = names.map((el) => el.labels?.[0]?.textContent.replace(' *', '')).filter(Boolean);
      problem.replaceChildren(icon('circle-alert'), h('span', null, error.message + (labels.length ? ` : ${labels.join(', ')}` : '')));
      problem.hidden = false;
      problem.scrollIntoView({ block: 'nearest' });
      names[0]?.focus();
    } finally { save.disabled = false; }
  });
}

/* ---------- Tableaux ---------- */
// columns : { key, label, right, sort, cell(row), optional (caché sur petit écran), wide ('lg' ou 'md' : caché aussi quand la fenêtre se réduit) }
export function dataTable({ label, columns, rows, onopen, actions, sort, onsort }) {
  const head = columns.map((c) => h('th', { scope: 'col', class: `${c.right ? 'r' : ''} ${c.wide ? `wide-${c.wide}` : ''}`, 'aria-sort': c.sort && sort?.key === c.sort ? (sort.desc ? 'descending' : 'ascending') : null },
    c.sort ? h('button', { type: 'button', onclick: () => onsort(c.sort) }, c.label, sort?.key === c.sort && icon(sort.desc ? 'arrow-down' : 'arrow-up')) : c.label));
  const body = rows.map((row) => h('tr', {
    class: onopen ? 'link' : null,
    onclick: (event) => { if (onopen && !event.target.closest('button, a') && !getSelection().toString()) onopen(row); },
    oncontextmenu: (event) => { // clic droit : le menu d'actions de la ligne
      const trigger = event.currentTarget.querySelector('.act button');
      if (trigger) { event.preventDefault(); trigger.click(); }
    },
  }, columns.map((c) => h('td', { class: `${c.right ? 'r num' : ''} ${c.optional ? 'opt' : ''} ${c.wide ? `wide-${c.wide}` : ''}`, style: c.order ? `order:${c.order}` : null }, c.cell(row))),
  actions && h('td', { class: 'act r' }, menuButton(iconButton(`Actions pour ${actions.name(row)}`, 'ellipsis'), () => actions.items(row)))));
  return h('div', { class: 'scroll' }, h('table', { class: 'data' }, h('caption', { class: 'sr' }, label),
    h('thead', null, h('tr', null, head, actions && h('th', { scope: 'col' }, h('span', { class: 'sr' }, 'Actions')))), h('tbody', null, body)));
}
export const opener = (text, sub, run) => h('div', null, h('button', { type: 'button', class: 'open', onclick: run }, text), sub && h('small', null, sub));

export const searchBox = (label, value, oninput) => {
  let timer;
  return h('div', { class: 'search' }, icon('search'), h('input', { class: 'input', type: 'search', value, placeholder: label, 'aria-label': label,
    oninput: (event) => { clearTimeout(timer); timer = setTimeout(() => oninput(event.target.value), 180); } }));
};
export const pager = ({ page, page_size: size, count }, go) => count > size && h('div', { class: 'row' },
  h('span', { class: 'num' }, `${(page - 1) * size + 1}–${Math.min(count, page * size)} sur ${count}`),
  iconButton('Page précédente', 'chevron-left', { disabled: page === 1, onclick: () => go(page - 1) }),
  iconButton('Page suivante', 'chevron-right', { disabled: page * size >= count, onclick: () => go(page + 1) }));

export { api };
