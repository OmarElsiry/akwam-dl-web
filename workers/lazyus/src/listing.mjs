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

// Only check known HTML players returned by the publisher, never a visitor's
// URL. A challenge, redirect or timeout says nothing about browser playback.
const publicEmbed = /^https:\/\/(?:vidara\.to|uqload\.is|lulustream\.com|mxdrop\.sx|dood\.yt)\/e\/[a-zA-Z0-9]{8,24}\/?$/;
const wecimaEmbed = /^https:\/\/(?:vidaraa\.cc|vidara\.so|uqload\.is|dhtpre\.com|rubyvidhub\.com|luluvid\.com|dsvplay\.com|hglink\.to)\/(?:e\/[\w-]{6,48}\/?|embed\/[\w-]{6,48}\/?|embed-[\w-]{6,48}\.html)$/;
const missingHeading = /<(?:title|h[12])\b[^>]*>\s*(?:404\s*[-|·:–]?\s*(?:not found\b|<\/)|(?:404\s*[-|·:–]?\s*)?(?:page not found|(?:(?:the|this) )?(?:file|video) (?:not found|was deleted|has been removed|is no longer available|is not available))\b)/i;

async function removedPlayer(href, allowed = publicEmbed, timeout = 6500) {
    if (!allowed.test(href)) return false;
    try {
        const response = await fetch(href, {
            headers:{Accept:'text/html'}, redirect:'manual', signal:AbortSignal.timeout(timeout)
        });
        if (response.status !== 200 || response.headers.has('cf-mitigated') ||
            response.headers.has('Content-Disposition') ||
            !/^text\/html(?:;|$)/i.test(response.headers.get('Content-Type') || '')) {
            await response.body?.cancel();
            return !response.headers.has('cf-mitigated') && (response.status === 404 || response.status === 410);
        }
        // Some expired embeds return a normal HTTP 200 error document.
        const page = await readPage(response, 65536);
        return missingHeading.test(page);
    } catch { return false; }
}

// The visitor can select a public title, never an embed ID or an upstream
// host. Resolve a few player buttons from that same anonymous page, only
// when the publisher explicitly marks its player as unlocked.
async function frames(pageUrl, headers, player) {
    if (!player.unlocked) return [];
    const origin = new URL(pageUrl).origin;
    const cookies = headers.getAll('Set-Cookie').map(line => line.split(';',1)[0]).join('; ');
    const checks = new Map();
    const frames = await Promise.all([...player.ids, ...player.inline].slice(0, 6).map(async id => {
        try {
            if (publicEmbed.test(id)) {
                if (!checks.has(id)) checks.set(id, removedPlayer(id));
                return null; // Retain the original label in the inert markup.
            }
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
            if (!checks.has(url.href)) checks.set(url.href, removedPlayer(url.href));
            return url.href;
        } catch { return null; }
    }));
    for (const [href, check] of checks) if (await check) player.removed.add(href);
    return [...new Set(frames.filter(href => href && !player.removed.has(href)))];
}

export async function inertListing(html, target, pageUrl, headers) {
    const player = {unlocked:false, ids:new Set(), inline:new Set(), removed:new Set(), csrf:''};
    const capture = target.source === 'faselhd' && target.action === 'title';
    const checkWecima = target.source === 'wecima' && ['title','watch'].includes(target.action);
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
            if (player.ids.size < 6 && !el.hasAttribute('disabled') && /^\d{1,12}$/.test(id)) player.ids.add(id);
        }});
        rewriter.on('[data-watch-player] iframe[src], [data-watch-player] [data-embed]', {element(el) {
            const href = attribute(el.getAttribute('src') || el.getAttribute('data-embed')).replace(/^\/\//, 'https://');
            if (player.inline.size < 6 && !el.hasAttribute('disabled') && publicEmbed.test(href)) player.inline.add(href);
        }});
    }
    if (checkWecima) {
        rewriter.on('#Playerholder iframe[src], #player iframe[src], .WatchServersList iframe[src], ' +
            '.WatchServersList [data-watch], [data-embed]', {element(el) {
            const raw = el.getAttribute('data-watch') || el.getAttribute('data-embed') || el.getAttribute('src');
            const href = attribute(raw).trim().replace(/^\/\//, 'https://');
            if (player.inline.size < 6 && !el.hasAttribute('disabled') &&
                (publicEmbed.test(href) || wecimaEmbed.test(href))) player.inline.add(href);
        }});
    }
    const projected = await rewriter.transform(new Response(html)).text();
    const data = {html:projected.replace(/>\s+</g, '><')};
    if (capture) data.players = await frames(pageUrl, headers, player);
    if (checkWecima) {
        await Promise.all([...player.inline].map(async href => {
            if (await removedPlayer(href, wecimaEmbed.test(href) ? wecimaEmbed : publicEmbed, 2200)) player.removed.add(href);
        }));
    }
    // A button and an inline iframe can point to the same missing page.
    if (player.removed.size) data.removedPlayers = [...player.removed];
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
