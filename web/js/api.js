// Appels au serveur local. Les erreurs portent déjà un message lisible.
export const session = { data: null, onExpired: () => {} };

export class ApiError extends Error {
  constructor(message, status, fields = []) { super(message); this.status = status; this.fields = fields; }
}

export async function api(path, { method = 'GET', body, raw, signal } = {}) {
  let response;
  try {
    response = await fetch('/api' + path, {
      method, signal,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: raw ?? (body ? JSON.stringify(body) : undefined),
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError("Atlas ne répond pas. Vérifiez qu'il est toujours lancé sur l'ordinateur.", 0);
  }
  if (response.ok) return response.json();
  const detail = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== '/login') session.onExpired();
  throw new ApiError(detail.detail || "Une erreur est survenue. Réessayez.", response.status, detail.fields);
}

export async function download(path) {
  const response = await fetch('/api' + path);
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new ApiError(detail.detail || 'Le fichier n’a pas pu être créé.', response.status);
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'atlas';
  const url = URL.createObjectURL(await response.blob());
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  return name;
}
