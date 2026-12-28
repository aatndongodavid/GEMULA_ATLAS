// Appliqué avant le premier affichage, pour éviter un flash du mauvais thème.
(() => {
  const defaults = { theme: 'auto', accent: 'orange', density: 'confort', nav: 'side', rail: false, motion: true };
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem('atlas-prefs')) || {}; } catch { /* réglages illisibles : valeurs par défaut */ }
  window.atlasPrefs = { ...defaults, ...saved };
  window.applyAtlasPrefs = () => {
    const p = window.atlasPrefs, root = document.documentElement;
    const light = p.theme === 'light' || (p.theme === 'auto' && matchMedia('(prefers-color-scheme: light)').matches);
    root.dataset.theme = light ? 'light' : 'dark';
    root.dataset.accent = p.accent;
    root.dataset.density = p.density;
    root.dataset.nav = p.nav;
    root.dataset.rail = p.rail;
    root.dataset.motion = p.motion && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 'on' : 'off';
  };
  window.applyAtlasPrefs();
  matchMedia('(prefers-color-scheme: light)').addEventListener('change', window.applyAtlasPrefs);
  matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', window.applyAtlasPrefs);
})();
