// Garde l'habillage du site en cache et affiche une page claire quand il est injoignable.
// Les vidéos et les pages personnelles ne sont jamais mises en cache.
const CACHE = "anime-channel-2";
const HORS_LIGNE = "/static/hors-ligne.html";

self.addEventListener("install", (e) => {
    e.waitUntil(caches.open(CACHE).then((c) => c.addAll([HORS_LIGNE, "/static/img/logo.png"])));
    self.skipWaiting();
});

self.addEventListener("activate", (e) => {
    e.waitUntil(caches.keys().then((noms) => Promise.all(noms.filter((n) => n !== CACHE).map((n) => caches.delete(n)))));
    self.clients.claim();
});

self.addEventListener("fetch", (e) => {
    const { request } = e;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== location.origin) return;
    if (request.mode === "navigate") {
        e.respondWith(fetch(request).catch(() => caches.match(HORS_LIGNE)));
    } else if (url.pathname.startsWith("/static/")) {
        // Réseau d'abord : une mise à jour du site est visible tout de suite.
        e.respondWith(fetch(request).then((reponse) => {
            if (reponse.ok) {
                const copie = reponse.clone();
                e.waitUntil(caches.open(CACHE).then((c) => c.put(request, copie)));
            }
            return reponse;
        }).catch(async () => (await caches.match(request)) || Response.error()));
    }
});
