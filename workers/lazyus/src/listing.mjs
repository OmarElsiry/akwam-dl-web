// HTMLRewriter returns raw attribute text, including escaped delimiters.
const attribute = text => (text || '').replace(/&(?:amp|#38|#x26);/gi, '&');

// FaselHD publishes its catalogue on a rotating host. A publisher redirect
// may change the host, never the selected title, resource type or query.
export function catalogueRedirect(original, location) {
    if (!location) return null;
    try {
        const from = new URL(original);
        const to = new URL(location, from);
        if (from.origin !== 'https://faselhd.online' || to.protocol !== 'https:' ||
            to.username || to.password || to.port || to.hash ||
            !/^vd[1-9]\d{0,6}\.fasel4hdx\.space$/.test(to.hostname) ||
            decodeURIComponent(from.pathname) !== decodeURIComponent(to.pathname) ||
            from.searchParams.toString() !== to.searchParams.toString()) return null;
        return to.href;
    } catch { return null; }
}

export async function readPage(response, limit = 4 * 1024 * 1024) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let html = '', bytes = 0;
    for (;;) {
        const {done, value} = await reader.read();
        if (done) return html + decoder.decode();
        if ((bytes += value.byteLength) > limit) {
            await reader.cancel();
            throw new Error('Catalogue too large');
        }
        html += decoder.decode(value, {stream:true});
    }
}

// The visitor can select a public title, never an embed ID or an upstream
// host. Resolve a few player buttons from that same anonymous page, only
// when the publisher explicitly marks its player as unlocked.
async function frames(pageUrl, headers, player) {
    if (!player.unlocked || !player.ids.size) return [];
    const origin = new URL(pageUrl).origin;
    const cookies = headers.getAll('Set-Cookie').map(line => line.split(';',1)[0]).join('; ');
    const frames = await Promise.all([...player.ids].map(async id => {
        try {
            const result = await fetch(origin + '/ajax/embed', {
                method:'POST', redirect:'manual', signal:AbortSignal.timeout(3500),
                body:new URLSearchParams({id}),
                headers:{
                    Accept:'text/html', 'X-Requested-With':'XMLHttpRequest',
                    Referer:pageUrl, Origin:origin,
                    ...(cookies ? {Cookie:cookies} : {}),
                    ...(player.csrf ? {'X-CSRF-Token':player.csrf} : {})
                },
            });
            if (result.status !== 200 || !/^text\/html(?:;|$)/i.test(result.headers.get('Content-Type') || '')
                || result.headers.has('Content-Disposition') || result.headers.has('cf-mitigated')) {
                await result.body?.cancel();
                return null;
            }
            const fragment = await readPage(result, 65536);
            if (/<(?:html|body)\b/i.test(fragment)) return null;
            let href = '';
            await new HTMLRewriter().on('iframe[src]', {element(node) {
                href ||= attribute(node.getAttribute('src'));
            }}).transform(new Response(fragment)).text();
            if (!href || !/^(?:https:)?\/\//.test(href)) return null;
            const url = new URL(href, pageUrl);
            if (url.protocol !== 'https:' || url.username || url.password || url.port) return null;
            return url.href;
        } catch { return null; }
    }));
    return [...new Set(frames.filter(Boolean))];
}

export async function inertListing(html, target, pageUrl, headers) {
    const player = {unlocked:false, ids:new Set(), csrf:''};
    const capture = target.source === 'faselhd' && !target.ttl && !target.url.includes('/search?');
    const strip = {element(el) { el.remove(); }};
    const rewriter = new HTMLRewriter();
    // Strip active content and fields unrelated to a title before transport.
    for (const selector of ['script', 'style', 'link', 'base', 'noscript', 'form', 'input', 'object', 'svg',
        'nav','footer','meta','textarea','[hidden][data-secret]']) rewriter.on(selector, strip);
    if (capture) {
        rewriter.on('meta[name="csrf-token"]', {element(el) { player.csrf = el.getAttribute('content') || ''; }});
        rewriter.on('[data-watch-player]', {element(el) {
            player.unlocked = el.getAttribute('data-player-locked') === 'false';
        }});
        rewriter.on('[data-watch-player][data-player-locked="false"] .cinema-server[data-embed]', {element(el) {
            const id = el.getAttribute('data-embed');
            if (player.ids.size < 3 && !el.hasAttribute('disabled') && /^\d{1,12}$/.test(id)) player.ids.add(id);
        }});
    }
    const projected = await rewriter.transform(new Response(html)).text();
    const data = {html:projected.replace(/>\s+</g, '><')};
    if (capture) data.players = await frames(pageUrl, headers, player);
    return data;
}

// Read a literal source from the player's public configuration. Never execute
// third-party code or fetch the playlist, its keys or its segments here.
export function egyBestFiles(html) {
    const files = [];
    for (const script of html.matchAll(/<script\b[^>]*>([^]*?)<\/script\s*>/gi)) {
        if (script[1].length > 65536) continue;
        const source = /["']?\bsources["']?\s*:\s*\[\s*\{\s*["']?file["']?\s*:\s*["'](https:\/\/[\w-]+\.egybestvid\.com\/[^'"\s\\#]{1,4000}\.m3u8(?:\?[^'"\s\\#]*)?)["']/i.exec(script[1]);
        if (!source || source[1].length > 4096) continue;
        const url = new URL(source[1]);
        if (!/^[a-z0-9-]+\.egybestvid\.com$/.test(url.hostname) || !/\.m3u8$/i.test(url.pathname)) continue;
        files.push({url:url.href, quality:''});
        break;
    }
    return {files};
}

// Only the source entries actually declared on an HTML edition page are
// returned. The Worker must never fetch one of these files.
export async function editions(html, pageUrl) {
    const files = new Map();
    const media = {element(node) {
        try {
            const target = new URL(attribute(node.getAttribute('src') || node.getAttribute('href')), pageUrl);
            if (target.protocol !== 'https:' || target.port || target.username || target.password ||
                !/(^|\.)(?:downet\.net|dl365s\.com)$/.test(target.hostname) ||
                !/\.(?:mp4|m4v|mkv|webm|m3u8)$/i.test(target.pathname)) return;
            const size = node.getAttribute('size') || node.getAttribute('res') || node.getAttribute('label') || '';
            const height = size.match(/(?:^|\D)(\d{3,4})p?\b/i)?.[1] ||
                decodeURIComponent(target.pathname).match(/(?:^|\D)(\d{3,4})p\b/i)?.[1];
            if (files.size < 8 && target.href.length <= 4096) files.set(target.href, height ? height + 'p' : '');
        } catch { /* Ignore malformed source tags. */ }
    }};
    const tags = new HTMLRewriter().on('video[src]', media).on('video source[src]', media);
    if (new URL(pageUrl).pathname.startsWith('/download/')) tags.on('a[download][href]', media);
    await tags.transform(new Response(html)).text();
    return {files:Array.from(files, ([url, quality]) => ({url,quality}))};
}
