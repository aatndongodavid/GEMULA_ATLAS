export function savePrefs(changes) {
  Object.assign(window.atlasPrefs, changes);
  try { localStorage.setItem('atlas-prefs', JSON.stringify(window.atlasPrefs)); } catch { /* navigation privée : valable pour cette visite */ }
  window.applyAtlasPrefs();
}
