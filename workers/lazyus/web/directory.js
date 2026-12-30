// Catalogue responses go into inert templates. Only text and validated URLs
// leave the template. No publisher markup is mounted in the document.
const PublicDirectory = (() => {
    const sites = {
        akwam:'akwam.ss', egydead:'egydead.ca', sahid4u:'shahid4u.fans',
        faselhd:'faselhd.online', wecima:publishedWecimaHosts[0][0], royaldrama:'w13.royal-drama.com'
    };
    const imageHosts = new Set([...Object.values(sites), 'img-akwam.dl365s.com',
        'image.tmdb.org', 'images.metahub.space', ...publishedWecimaHosts.flat(), 'www.faselhd.si']);
    // Keep the full search index separate from the rotating offline picks.
    const entries = Object.values(publishedListings).flatMap(group => Object.values(group).flat());
    const backups = new Map();
    function saved(source, section) {
        const row = publishedListings[source]?.[section];
        if (!row) return [];
        if (!backups.has(row)) {
            const available = row.filter(isDiscoveryPick);
            // Announced titles can leave a hole in a saved Akwam section.
            // Top it up with the same site's curated releases, without changing
            // the underlying snapshot or making another network request.
            if (source === 'akwam' && available.length < 12) {
                for (const item of offlinePicks[section === 'arabic' ? 'egypt' : section] || []) {
                    if (!available.some(other => other.url === item.url)) available.push(item);
                    if (available.length === 12) break;
                }
            }
            backups.set(row, available.slice(0, 12));
        }
        return backups.get(row);
    }
    let releases;
    function index() {
        if (!releases) releases = fetch('/releases.json', {signal:AbortSignal.timeout(7500)}).then(r => {
            if (!r.ok) throw new Error('Unavailable release index');
            return r.json();
        }).catch(() => { releases = null; return []; });
        return releases;
    }
    function url(raw, base) {
        if (typeof raw !== 'string' || !raw || raw.length > 4096 || /[\\\u0000-\u001f]/.test(raw)) return '';
        try {
            const u = new URL(raw, base);
            if (u.protocol !== 'https:' || u.username || u.password || u.port || !/^[a-z0-9.-]+\.[a-z]{2,}$/.test(u.hostname)
                || /(^|\.)(local|localhost|internal|lan|home|invalid|test|onion|vercel\.app|vercel\.com|now\.sh)$/.test(u.hostname)
                || u.origin === location.origin) return '';
            return u.href;
        } catch { return ''; }
    }
    function title(source, raw) {
        const value = url(raw, 'https://' + sites[source] + '/');
        if (!value || value.length > 2048) return '';
        const u = new URL(value);
        const {hostname:host, search} = u;
        let path;
        try { path = decodeURIComponent(u.pathname); } catch { return ''; }
        if (/[\\?#\u0000-\u001f]/.test(path)) return '';
        u.hash = '';
        if (source === 'wecima' || source === 'royaldrama') {
            const current = source === 'wecima' ? wecimaOrigins.get(host) : host === sites[source] && host;
            if (!current || path !== '/watch.php' || !/^\?vid=[\w-]{1,64}$/.test(search)) return '';
            u.hostname = current;
            return u.href;
        }
        if (search) return '';
        if (source === 'akwam' && /^(?:ak\.sv|akwam\.(?:ss|to|it))$/.test(host)
            && /^\/(?:movie|series|episode)\/\d+(?:\/|$)/.test(path)) return u.href;
        if (source === 'faselhd' && host === 'www.faselhd.si'
            && /^\/(?:movie|series)\/[a-z0-9-]+-\d+\/(?:season-\d+\/episode-\d+\/)?$/.test(path)) return u.href;
        if (host !== sites[source]) return '';
        if (source === 'sahid4u' && /^\/(?:series\/|مشاهدة-|فيلم-|مسلسل-|انمي-|حلقة-)[^/]+\/?$/u.test(path)) return u.href;
        if (source === 'faselhd' && /^\/(?:مسلسل|فيلم|انمي|أنمي|برنامج|حلقة)-[^/]+\/?$/u.test(path)) return u.href;
        if (source === 'egydead' && /^\/titles\/\d+\/[^/]+(?:\/season\/\d+(?:\/episode\/\d+)?)?\/?$/.test(path)) return u.href;
        return '';
    }
    function picture(raw, source, wide = false) {
        const image = url(raw, 'https://' + sites[source] + '/');
        if (!image || !imageHosts.has(new URL(image).hostname)) return '';
        return image.replace(/^(https:\/\/image\.tmdb\.org\/t\/p\/)(original|w\d+)\//,
            (_, base) => base + (wide ? 'w1280/' : 'w342/'));
    }
    function template(html) {
        const body = document.createElement('template');
        body.innerHTML = html;
        return body.content;
    }
    async function request(source, action, params, signal) {
        const query = params ? '?' + new URLSearchParams(params) : '';
        const r = await fetch('/catalogue/' + source + '/' + action + query, {
            credentials:'omit', signal:signal || AbortSignal.timeout(action === 'edition' ? 14500 : 11500)
        });
        if (!r.ok) throw Object.assign(new Error('Catalogue unavailable'), {status:r.status});
        const {page, updated} = await r.json();
        return {page:typeof page.html === 'string' ? Object.assign(template(page.html), {
            players:page.players || [], removedPlayers:new Set(page.removedPlayers || [])
        }) : page, updated};
    }
    const clean = text => (text || '').trim().replace(/\s+/g, ' ').slice(0, 240);
    const yearOf = text => String(text || '').match(/(?:19|20)\d\d/)?.[0] || '';
    function uniq(rows) {
        const unique = new Map();
        for (const row of rows) {
            const key = row.source === 'wecima' ? title(row.source, row.url) || row.url : row.url;
            if (!unique.has(key)) unique.set(key, key === row.url ? row : {...row, url:key});
        }
        return [...unique.values()];
    }
    function cameraBadge(box) {
        // Don't concatenate a badge into the neighboring title when the
        // publisher sends e.g. <span>CAM</span><span>Movie</span>.
        const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
        const text = [];
        while (walker.nextNode()) text.push(walker.currentNode.data);
        if (hasCameraQuality(text.join(' '))) return true;
        const attributes = ['data-quality','data-label','data-badge','title','aria-label','alt'];
        const labels = box.querySelectorAll('[data-quality],[data-label],[data-badge],[title],[aria-label],[alt]');
        return [box, ...labels].some(node => attributes.some(key => hasCameraQuality(node.getAttribute(key))));
    }
    function egypt(page) {
        const data = page.channel?.content?.data?.flatMap(row => row.content?.data || []) || page.results || [page.title];
        return data.flatMap(row => {
            if (!row || !row.name || !Number.isSafeInteger(row.id) || row.model_type !== 'title') return [];
            const camera = hasCameraQuality(row);
            if (page.channel && camera) return [];
            const year = yearOf(row.year || row.release_date);
            const name = clean(row.name).replace(/^(?:(?:HD|4K)\s*-\s*|متر[جح]م\s+|فيلم\s+|مسلسل\s+)+/i, '')
                .replace(/(?:\s+(?:فيلم|مسلسل|مترجم))+$/, '').replace(year ? new RegExp(' ' + year + '$') : /$^/, '');
            const slug = name.toLowerCase().replace(/[^\p{L}\p{N}_]+/gu, '-').replace(/^-|-$/g, '');
            if (!name) return [];
            return [{name, year, source:'egydead', type:row.is_series ? 'series' : 'movie',
                url:'https://egydead.ca/titles/' + row.id + '/' + encodeURIComponent(slug || row.id),
                poster:picture(row.poster, 'egydead'), backdrop:picture(row.backdrop, 'egydead', true),
                summary:clean(row.description), runtime:row.runtime, ...(camera ? {quality:'CAM'} : {})}];
        });
    }
    function cards(source, page, group) {
        if (source === 'egydead') return uniq(egypt(page));
        const selectors = {
            akwam:'.entry-box a[href], .bg-primary2 a[href], a[href*="/movie/"], a[href*="/series/"]',
            wecima:'#pm-grid .pm-video-thumb a[href*="watch.php?vid="][title]',
            royaldrama:'li a[href*="watch.php?vid="]',
            sahid4u:'.Thumb--GridItem a[href]',
            faselhd:'.list-movie .list-title[href], .item a.poster[href], .cinema-card-caption h3 a[href]'
        };
        const result = new Map();
        for (const a of page.querySelectorAll(selectors[source])) {
            const href = title(source, a.getAttribute('href'));
            if (!href || result.has(href)) continue;
            const box = a.closest('.entry-box,.bg-primary2,.Thumb--GridItem,.list-movie,.cinema-card')
                || a.closest(source === 'faselhd' ? '.item' : 'li') || a.closest('.pm-video-thumb') || a;
            const camera = cameraBadge(box);
            if (group !== 'search' && camera) continue;
            const img = box.querySelector('img, .media-cover[data-src], [data-lazy-style]');
            const raw = img?.dataset.src || img?.dataset.original || img?.dataset.lazySrc ||
                img?.dataset.lazyStyle?.match(/url\(\s*["']?([^)"']+)/)?.[1] || img?.getAttribute('src');
            let name = clean(box.querySelector('.entry-title,.list-title')?.textContent ||
                a.getAttribute('title') || a.querySelector('.title')?.textContent || img?.getAttribute('alt') || a.textContent);
            if (source === 'sahid4u') name = name.replace(/\s+شاهد فور يو\s*$/, '');
            if (!name) continue;
            const chapter = SearchTitles.numbers(name);
            let type = /الحلق[ةه]|\bepisode\b/i.test(name) || chapter.episode != null ? 'episode' :
                /مسلسل|الموسم|\b(?:series|season)\b/i.test(name) || href.includes('/series/') ||
                chapter.season != null && !/فيلم|\bpart\b/i.test(name) ? 'series' : 'movie';
            if (group === 'series') type = 'series';
            if (group === 'movies' || group === 'arabic') type = 'movie';
            if (source === 'akwam') {
                type = new URL(href).pathname.split('/')[1];
                if (group === 'arabic' && (name.includes('مدبلج') || !/[ء-ي]/.test(name))) continue;
            }
            if (source === 'sahid4u' && group === 'series') {
                name = name.split(/\s+(?:الموسم|الحلق[ةه]|حلقة|Episode)\s*/i)[0];
                if ([...result.values()].some(item => item.name === name)) continue;
            }
            const year = yearOf(box.querySelector('.badge-secondary,.year')?.textContent || name);
            const item = {source, name, url:href, poster:picture(raw, source), type, year};
            if (camera) item.quality = 'CAM';
            if (source === 'faselhd') item.slug = new URL(href).pathname.slice(1).replace(/\/$/, '');
            result.set(href, item);
            if (result.size >= 60) break;
        }
        return [...result.values()];
    }

    async function fresh(source, path) {
        let keys = ['movies','series'];
        if (source === 'egydead') keys = ['home'];
        if (source === 'faselhd') keys = ['home','trending'];
        if (source === 'akwam' && path.endsWith('=arabic')) keys = ['arabic'];
        if (source === 'sahid4u' || source === 'wecima') keys.push('arabic');
        const pulled = await Promise.allSettled(keys.map(async key => {
            const {page, updated} = await request(source, key);
            const items = cards(source, page, key).filter(item => item.poster && isDiscoveryPick(item));
            if (!items.length) throw new Error('Empty listing');
            return {key, updated, items};
        }));
        const sections = {};
        for (const result of pulled) {
            if (result.status !== 'fulfilled') continue;
            const {key, updated, items} = result.value;
            for (const item of items) {
                const name = key === 'arabic' ? key : item.type === 'movie' ? 'movies' : item.type === 'series' ? 'series' : '';
                if (!name) continue;
                const group = sections[name] ||= {updated, items:[]};
                if (group.items.length < 12 && !group.items.some(t => t.url === item.url)) group.items.push(item);
            }
        }
        return {source, sections, partial:pulled.some(result => result.status === 'rejected')};
    }
    const normalize = raw => String(raw || '').normalize('NFKD').toLowerCase().replace(/\p{M}+/gu, '')
        .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
    // Show exact movie matches without waiting for the search endpoint.
    // The normal live requests still run and contribute new URLs.
    function exactMovies(query, sources) {
        const needle = normalize(query);
        if (!needle) return [];
        const matches = [];
        const recent = sources.flatMap(source => discovery.recentMovies(source));
        for (const item of [...recent, ...entries, ...allPicks]) {
            if (item.type !== 'movie' || !sources.includes(item.source) || item.catalogue_only) continue;
            const {title:name, year} = titleMeta(item);
            if (!/^(?:19|20)\d\d$/.test(year)) continue;
            const label = normalize(name);
            if (label !== needle && label + ' ' + year !== needle) continue;
            const canonical = title(item.source, item.url);
            if (canonical && isDiscoveryPick(item)) matches.push({...item, url:canonical});
        }
        return uniq(matches);
    }
    function exactSeries(query, sources, records = null) {
        const needle = SearchTitles.fold(query);
        if (!needle) return [];
        const matches = [];
        const available = records || [...sources.flatMap(source => discovery.recentSeries(source)), ...entries, ...allPicks];
        for (const item of available) {
            if (!sources.includes(item.source) || item.type !== 'series' || item.catalogue_only) continue;
            const {key, year, alias} = SearchTitles.parsed(item);
            if (key !== needle && alias !== needle && key + ' ' + year !== needle) continue;
            const canonical = title(item.source, item.url);
            if (!canonical || !isDiscoveryPick(item)) continue;
            // A release index can contain hundreds of episodes. Keep that
            // data in the index, out of result cards and saved bookmarks.
            const {seasons, ...card} = item;
            matches.push({...card, url:canonical});
        }
        return uniq(matches);
    }
    async function search(source, query, type, signal) {
        const q = query.trim();
        const link = /^https?:\/\//i.test(q) ? title(source, q) : '';
        const matches = [...entries, ...(await index())].filter(row => row.source === source &&
            (source !== 'akwam' || type === row.type));
        if (link) {
            const found = matches.find(item => title(source, item.url) === link);
            if (found) return [{...found, url:link}];
            const {page} = await request(source,'title',{url:link});
            const label = source === 'egydead' ? page.title?.name : page.querySelector('h1')?.textContent;
            return [{name:clean(label || decodeURIComponent(new URL(link).pathname.split('/').filter(Boolean).pop()).replace(/-/g,' ')),
                url:link, type:page.title?.is_series || link.includes('/series/') ? 'series' : type, source}];
        }
        if (/^https?:/i.test(q)) return [];
        const terms = normalize(q).split(' ').filter(Boolean);
        const local = terms.length ? matches.filter(item => {
            const name = normalize(item.name + ' ' + (item.year || ''));
            return terms.every(word => name.includes(word));
        }) : [];
        // These catalogues can return different seasons for the same title
        // with and without a colon. Only add exact matches from the second query.
        const plain = q.replace(/\s*[:：]+\s*/g, ' ').trim();
        const alternate = plain && plain !== q && ['sahid4u','royaldrama'].includes(source);
        const lookup = term => request(source, 'search', source === 'akwam' ? {q:term,type} : {q:term}, signal)
            .then(({page}) => cards(source, page, 'search'));
        const [primary, secondary] = await Promise.allSettled((alternate ? [q, plain] : [q]).map(lookup));
        if (!local.length && primary.status === 'rejected' && !secondary?.value) throw primary.reason;
        let result = primary.value || [];
        if (secondary?.value) {
            const exact = SearchTitles.fold(plain);
            result.push(...secondary.value.filter(item => {
                const {key, year} = SearchTitles.parsed(item);
                return key === exact || key + ' ' + year === exact;
            }));
        }
        if (source === 'faselhd' && result.length === 0 && terms.length > 1) {
            const word = [...terms].sort((a,b) => b.length - a.length)[0];
            if (word.length >= 3) {
                const secondary = await request(source, 'search', {q:word}, signal).catch(() => null);
                if (secondary) result = cards(source, secondary.page, 'search')
                    .filter(card => (' ' + normalize(card.name) + ' ').includes(' ' + terms.join(' ') + ' '));
            }
        }
        return uniq([...result.filter(item => source !== 'akwam' || item.type === type), ...local]);
    }
    // A failed embed must not silently substitute a different release. Reuse
    // the site's grouping rules and exclude camera copies as on the homepage.
    async function matchingMovie(item, source, signal) {
        const {title:query, year} = titleMeta(item);
        if (item.type !== 'movie' || !/^(19|20)\d{2}$/.test(year) || source === item.source ||
            !Object.hasOwn(sites, source) || !query || query.length > 140 || signal.aborted) return;
        const key = groupKey(item);
        const match = row => row.source === source && row.type === 'movie' && !row.catalogue_only &&
            groupKey(row) === key && isDiscoveryPick(row) && !!title(source, row.url);
        const known = state.results.find(match) || discovery.recentMovies(source).find(match) ||
            entries.find(match) || allPicks.find(match) ||
            (['egydead','faselhd'].includes(source) && (await index()).find(match));
        if (known || signal.aborted) return known || undefined;
        const params = source === 'akwam' ? {q:query,type:'movie'} : {q:query};
        const result = await request(source, 'search', params, signal);
        return cards(source, result.page, 'alternate').find(match);
    }
    return {request, saved, fresh, search, exactMovies, exactSeries, matchingMovie, index, url, title, template, clean};
})();
