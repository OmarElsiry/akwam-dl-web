// This worker controls only navigations to Akwam attachments. The player,
// ordinary API calls and download managers retain native HTTP range handling.
self.addEventListener('fetch', event => {
    const {request} = event;
    const url = new URL(request.url);
    if (request.method !== 'GET' || request.mode !== 'navigate' || request.headers.has('range') ||
        url.origin !== self.location.origin || url.pathname !== '/api/akwam-stream' ||
        !url.searchParams.get('download')) return;
    event.respondWith(download(url).catch(() => new Response(JSON.stringify({
        detail: 'Couldn’t start the download. Try again or choose another quality.'
    }), {status: 502, headers: {'Content-Type': 'application/json'}})));
});

async function download(url) {
    // Let the browser start saving after a small initial read. Keep at most
    // one additional block per file in memory, including during a retry.
    const block = 4 * 1024 * 1024;
    let offset = 0, size, etag, pending, cancelled = false;

    async function part(end) {
        for (let attempt = 0; attempt < 2; attempt++) {
            if (cancelled) throw new Error('Cancelled');
            pending = new AbortController();
            const timer = setTimeout(() => pending.abort(), 90000);
            try {
                const response = await fetch(url, {
                    headers: {Range: `bytes=${offset}-${end}`},
                    signal: pending.signal, cache: 'no-store', redirect: 'error'
                });
                const h = response.headers;
                if (response.status !== 206) {
                    if (!attempt && [500, 502, 503, 504].includes(response.status) && !h.has('retry-after')) {
                        await response.body?.cancel();
                        continue;
                    }
                    // Allow a server that sends the full file to stream normally.
                    // Pass the first API error through to the dialog as well.
                    if (!offset && (!response.ok || (response.status === 200 && h.has('content-disposition')))) {
                        return {response};
                    }
                    pending.abort();
                    break;
                }
                const total = Number(h.get('content-range')?.split('/')[1]);
                const last = Math.min(end, total - 1);
                const length = last - offset + 1;
                if (!Number.isSafeInteger(total) || length < 1 ||
                    h.get('content-range') !== `bytes ${offset}-${last}/${total}` ||
                    !h.get('content-disposition')?.startsWith('attachment;') ||
                    (h.has('content-length') && Number(h.get('content-length')) !== length) ||
                    (size && (total !== size || (etag && h.get('etag') !== etag)))) {
                    pending.abort();
                    break;
                }
                const bytes = new Uint8Array(await response.arrayBuffer());
                if (bytes.length !== length) continue;
                if (!offset) {
                    size = total;
                    etag = h.get('etag');
                }
                offset += length;
                return {bytes, headers: h};
            } catch (error) {
                if (attempt || cancelled) throw error;
            } finally {
                clearTimeout(timer);
            }
        }
        throw new Error('Incomplete or changed file');
    }

    const first = await part(65535);
    if (first.response) return first.response;
    const stream = new ReadableStream({
        start(controller) {
            controller.enqueue(first.bytes);
            if (offset === size) controller.close();
        },
        async pull(controller) {
            const result = await part(Math.min(offset + block, size) - 1);
            if (cancelled) return;
            controller.enqueue(result.bytes);
            if (offset === size) controller.close();
        },
        cancel() {
            cancelled = true;
            pending.abort();
        }
    });
    return new Response(stream, {headers: {
        'Content-Disposition': first.headers.get('content-disposition'),
        'Content-Type': first.headers.get('content-type') || 'application/octet-stream',
        'Content-Length': String(size),
        'Cache-Control': 'no-store'
    }});
}
