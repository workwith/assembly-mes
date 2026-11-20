const cacheName = 'assembly-mes-offline-v1'
const offlineUrl = new URL('offline.html', self.registration.scope)

self.addEventListener('install', event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.add(offlineUrl)))
})

self.addEventListener('activate', event => {
  event.waitUntil(Promise.all([
    self.clients.claim(),
    caches.keys().then(keys => Promise.all(
      keys.filter(key => key.startsWith('assembly-mes-offline-') && key !== cacheName)
        .map(key => caches.delete(key)),
    )),
  ]))
})

self.addEventListener('fetch', event => {
  if (event.request.mode === 'navigate' && event.request.url.startsWith(self.registration.scope)) {
    event.respondWith(fetch(event.request).catch(async () =>
      (await caches.match(offlineUrl)) || Response.error(),
    ))
  }
})
