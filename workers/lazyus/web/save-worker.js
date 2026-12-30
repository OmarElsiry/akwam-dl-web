// This service worker controls only /save/. A one-use, random, local URL gives
// the browser's download manager a stream. No file URL or bytes go to the site.
const pending = new Map();
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('message', event => {
    const {id, stream, name, length} = event.data || {};
    if (event.origin !== self.location.origin || !event.ports[0] || !/^[a-f0-9-]{36}$/.test(id) ||
        !(stream instanceof ReadableStream) || typeof name !== 'string' || name.length > 180 ||
        !/\.(?:mp4|mkv|webm|mov|m4v|ts)$/i.test(name) || pending.has(id)) return;
    const port = event.ports[0];
    const headers = new Headers({
        'Content-Type':'application/octet-stream',
        'Content-Disposition':"attachment; filename*=UTF-8''" + encodeURIComponent(name).replace(/['()*]/g, s => '%' + s.charCodeAt(0).toString(16)),
        'Cache-Control':'private, no-store',
        'X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"default-src 'none'; sandbox"
    });
    if (Number.isSafeInteger(length) && length > 0) headers.set('Content-Length', length);
    const expiry = setTimeout(() => {
        pending.delete(id);
        stream.cancel().catch(() => {});
        port.postMessage('expired');
    }, 30000);
    pending.set(id, {stream, headers, expiry, port});
    port.postMessage('ready');
});
self.addEventListener('fetch', event => {
    const u = new URL(event.request.url);
    if (u.origin !== self.location.origin || !u.pathname.startsWith('/save/')) return;
    const id = u.pathname.slice(6);
    const item = pending.get(id);
    if (!item || event.request.method !== 'GET' || u.search) {
        event.respondWith(new Response(null, {status:404}));
        return;
    }
    pending.delete(id);
    clearTimeout(item.expiry);
    item.port.postMessage('claimed');
    event.respondWith(new Response(item.stream, {headers:item.headers}));
});
