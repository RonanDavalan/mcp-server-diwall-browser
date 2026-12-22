// Un service worker qui prend la main sur la page sans rien traiter : sa présence suffit à l'essai.
self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (event) { event.waitUntil(self.clients.claim()); });
