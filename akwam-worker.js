// Akwam browser fallback when the server adapter is unavailable.
const AkwamWorker = (() => {
    // ── Config ────────────────────────────────────────────────
    const ENTRY_URL = 'https://akwam.ss/';
    let BASE_URL = null;

    const corsFetch = url => requestProviderPage(url);

    async function resolveBaseUrl() {
        if (BASE_URL) return BASE_URL;
        try {
            const html = await corsFetch(ENTRY_URL);
            const canonical = html.match(/<link[^>]+rel=["']canonical["'][^>]+href=["']([^"']+)["']/i);
            if (canonical) {
                try {
                    const parsed = new URL(canonical[1]);
                    BASE_URL = parsed.origin;
                } catch {
                    let u = canonical[1];
                    if (u.endsWith('/')) u = u.slice(0, -1);
                    BASE_URL = u.replace(/\/[^/]*$/, '').replace(/\/$/, '');
                }
            }
            if (!BASE_URL) {
                const domainMatch = html.match(/https?:\/\/((?:www\.)?akwam\.[a-z.]+)/i);
                if (domainMatch) BASE_URL = 'https://' + domainMatch[1];
            }
            if (!BASE_URL) BASE_URL = 'https://akwam.ss';
        } catch {
            BASE_URL = 'https://akwam.ss';
        }
        if (BASE_URL.endsWith('/')) BASE_URL = BASE_URL.slice(0, -1);
        return BASE_URL;
    }

    // The same title often appears as a photo link and again as a heading.
    function cards(html, base, type) {
        const template = document.createElement('template');
        template.innerHTML = html;
        const links = new Map();
        for (const anchor of template.content.querySelectorAll('a[href]')) {
            let url;
            try { url = new URL(anchor.getAttribute('href'), base); } catch { continue; }
            url.hash = '';
            const [, section, id] = url.pathname.split('/');
            if (url.origin !== new URL(base).origin || section !== type || !/^\d+$/.test(id)) continue;
            if (links.has(url.href)) continue;
            const element = anchor.closest(type === 'episode' ? '.bg-primary2' : '.entry-box') || anchor;
            const heading = element.querySelector(type === 'episode' ? 'h2' : '.entry-title');
            const img = element.querySelector('img');
            const name = heading?.textContent.trim() || img?.alt || anchor.textContent.trim() ||
                url.pathname.split('/').filter(Boolean).pop().replace(/-/g, ' ');
            const entry = {name, url:url.href, source:'akwam', type};
            const year = element.querySelector('.badge-secondary')?.textContent.trim();
            if (/^(19|20)\d{2}$/.test(year)) entry.year = year;
            const src = img?.dataset.src || img?.dataset.lazySrc || img?.dataset.original || img?.getAttribute('src');
            if (src) {
                try {
                    const poster = new URL(src, base);
                    if (['https:','http:'].includes(poster.protocol)) entry.poster = poster.href;
                } catch { /* Keep the title even without artwork. */ }
            }
            if (type === 'episode') {
                const number = name.match(/(?:الحلقة|حلقة|Episode)\s*(\d+)/i) || img?.alt.match(/^\s*(\d+)\s*:/);
                if (number) entry.episode = Number(number[1]);
                const subtitle = img?.alt.replace(/^\s*\d+\s*:\s*/, '').trim();
                if (subtitle) entry.name = subtitle;
            }
            links.set(url.href, entry);
        }
        return Array.from(links.values());
    }

    async function search(query, type = 'movie') {
        const base = await resolveBaseUrl();
        const listing = async (term, page) => {
            const url = `${base}/search?q=${encodeURIComponent(term)}&section=${type}&page=${page}`;
            return cards(await corsFetch(url), base, type);
        };
        const start = Date.now();
        const rows = await listing(query, 1);
        const key = query.toLowerCase().trim();
        const words = key.match(/[a-z0-9_\u0600-\u06ff]+/g) || [];
        const exact = item => Number(item.name.toLowerCase() === key);
        const ranked = items => items.sort((a, b) => exact(b) - exact(a));
        if (words.length < 2) return ranked(rows);
        const relevant = items => ranked(items.filter(item => {
            const text = item.name.toLowerCase() + ' ' + (item.year || '');
            return words.every(word => text.includes(word));
        }));
        const matches = relevant(rows);
        if (matches.length) return matches;
        if (rows.length && rows.length < 20) return rows;
        const term = words.sort((a, b) => b.length - a.length)[0];
        let previous = '';
        for (let page = 1; page <= 4 && Date.now() - start < 12000; page++) {
            let items;
            try { items = await listing(term, page); }
            catch { return page === 1 ? rows : []; }
            const found = relevant(items);
            if (found.length || items.length < 20 || items[0].url === previous) return found;
            previous = items[0].url;
        }
        return [];
    }

    async function getEpisodes(seriesUrl) {
        const episodes = cards(await corsFetch(seriesUrl), seriesUrl, 'episode');
        return episodes.every(ep => ep.episode) ? episodes.sort((a,b) => a.episode - b.episode) : episodes.reverse();
    }


    function providerPage(raw, base, route) {
        try {
            const url = new URL(raw, base);
            if (!/^https?:$/.test(url.protocol) || url.username || url.password ||
                !/^(?:ak\.sv|akwam\.(?:to|it|ss))$/i.test(url.host) || !route.test(url.pathname)) return '';
            url.hash = '';
            url.search = '';
            url.protocol = 'https:';
            return url.href;
        } catch { return ''; }
    }

    function titleLink(query) {
        if (!/^https?:\/\//i.test(query) || query.length > 2048) return '';
        return providerPage(query, undefined, /^\/(?:movie|series|episode)\/\d+(?:\/|$)/);
    }

    async function title(link) {
        const template = document.createElement('template');
        template.innerHTML = await corsFetch(link);
        const root = template.content;
        const heading = root.querySelector('h1.entry-title');
        const name = heading?.textContent.replace(/\s+/g, ' ').trim();
        if (!name) return [];
        const canonical = titleLink(root.querySelector('link[rel="canonical"]')?.getAttribute('href') || '');
        const path = value => new URL(value).pathname.split('/').slice(1, 3).join('/');
        if (canonical && path(canonical) !== path(link)) return [];
        const item = {name, url:canonical || link, source:'akwam', type:path(link).split('/')[0]};
        const year = heading.parentElement?.textContent.match(/السنة\s*[:：]?\s*((?:19|20)\d{2})\b/);
        if (year) item.year = year[1];
        const img = heading.closest('.row')?.querySelector('img');
        const src = img?.dataset.src || img?.getAttribute('src') ||
            root.querySelector('meta[property="og:image"]')?.content;
        if (src) {
            try {
                const poster = new URL(src, item.url);
                if (/^https?:$/.test(poster.protocol)) item.poster = poster.href;
            } catch { /* A missing poster should not hide the video. */ }
        }
        return [item];
    }

    async function getQualities(contentUrl) {
        const template = document.createElement('template');
        template.innerHTML = await corsFetch(contentUrl);
        const root = template.content;
        const options = new Map();
        const read = (link, type) => providerPage(link.getAttribute('href'), contentUrl, type);
        const file = /^\/(?:download|link)\/\d+(?:\/|$)/;
        const watch = /^\/watch\/\d+(?:\/|$)/;
        function add(label, download, player) {
            const download_url = download && read(download, file) || '';
            const link_id = download_url || player;
            if (!link_id || options.has(link_id)) return;
            options.set(link_id, {
                quality:label.trim() || 'Original', link_id,
                watch_url:player, download_url,
                size:download?.querySelector('.mr-auto')?.textContent.trim() || ''
            });
        }
        // Tabs may contain a torrent alongside the video. HTML nesting and
        // attribute order differ between recent pages and older releases.
        for (const tab of root.querySelectorAll('a[href^="#tab-"]')) {
            const block = root.getElementById(tab.getAttribute('href').slice(1));
            if (!block) continue;
            let download;
            let player = '';
            for (const a of block.querySelectorAll('a[href]:not(.link-torrent)')) {
                if (read(a, file) && (!download || a.classList.contains('link-download'))) download = a;
                if (!player) player = read(a, watch);
            }
            add(tab.textContent, download, player);
        }
        if (!options.size) {
            for (const a of root.querySelectorAll('a[href]:not(.link-torrent)')) {
                const label = a.dataset.quality || a.textContent.match(/\b(?:\d{3,4}\s*p|4k)\b/i)?.[0] || '';
                add(label, a, '');
            }
        }
        return [...options.values()];
    }

    // ── Resolve Direct URL ────────────────────────────────────
    // Fetches a watch/download page and extracts the direct MP4 URL.
    async function resolveDirectUrl(targetUrl) {
        if (!targetUrl) return null;
        if (!targetUrl.startsWith('http')) targetUrl = 'https://' + targetUrl;

        try {
            const html = await corsFetch(targetUrl);

            // <source src="...mp4" ...>
            const srcMatch = html.match(/<source\s+src=["']([^"']+\.mp4)["']/);
            if (srcMatch) return srcMatch[1];

            // <a href="...mp4" download>
            const hrefMatch = html.match(/href=["']([^"']+\.mp4)["'][^>]*download/);
            if (hrefMatch) return hrefMatch[1];

            // Any .mp4 href
            const anyMp4 = html.match(/href=["']([^"']+\.mp4)["']/);
            if (anyMp4) return anyMp4[1];

            // Any .mkv href
            const anyMkv = html.match(/href=["']([^"']+\.mkv)["']/);
            if (anyMkv) return anyMkv[1];

            return null;
        } catch {
            return null;
        }
    }

    // ── Resolve Stream URL ────────────────────────────────────
    async function resolveStream(targetUrl) {
        const directUrl = await resolveDirectUrl(targetUrl);
        if (directUrl) {
            return { url: directUrl, referer: targetUrl };
        }
        return { url: null, referer: null };
    }

    return {
        search,
        titleLink,
        title,
        getEpisodes,
        getQualities,
        resolveDirectUrl,
        resolveStream,
        resolveBaseUrl,
        corsFetch,
    };
})();
