// Appli pour téléphone : rien n'est mis en cache (les mesures doivent être fraîches),
// mais un message clair s'affiche si le serveur est injoignable.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<body style="margin:0;background:#09090B;color:#ECECF1;font:16px system-ui;display:grid;place-items:center;height:100vh;text-align:center;padding:24px">' +
    '<div><h1 style="font-size:22px">Serveur injoignable</h1><p style="color:#A1A1AA">Vérifie que Tailscale est allumé sur cet appareil,<br>puis réessaie.</p>' +
    '<button onclick="location.reload()" style="min-height:44px;padding:0 18px;border:0;border-radius:12px;background:#8B5CF6;color:#fff;font:600 15px system-ui">Réessayer</button></div>',
    {headers: {'Content-Type': 'text/html; charset=utf-8'}})));
});
