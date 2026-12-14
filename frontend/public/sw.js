// Minimal privacy-safe PWA Service Worker:
// NEVER caches /api/* requests or private clinical images in browser Cache Storage.
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith("/api/")) {
    // Always bypass service-worker cache for API and private image endpoints
    return;
  }
});
