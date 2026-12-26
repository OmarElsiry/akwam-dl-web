// The API caches public metadata per provider. Keep the last good copy of each
// section on this device so a slow page, a reload or a short outage costs no blank rows.
function createDiscovery(sources, onChange) {
    const MINUTE = 60000;
    const FRESH = 15 * MINUTE;
    const RETRY = 2 * MINUTE;
    const MAX_AGE = 24 * 60 * MINUTE;
    const STORAGE = 'vortexDiscovery.v1.';
    // Akwam's Arabic catalogue can take many seconds longer than its main
    // listings. It can arrive and retry independently of movies and shows.
    const listings = sources.flatMap(source => source === 'akwam' ? [
        {source, key:source, path:source + '?group=main'},
        {source, key:source + '.arabic', path:source + '?group=arabic'},
    ] : [{source, key:source, path:source}]);
    const feeds = new Map();
    const due = new Map();
    let timer, loading = false, active = false, restored = false, firstVisit = true;

    function validFeed({source, key}, data) {
        if (data?.source !== source) return {};
        const sections = {};
        for (const name of ['movies', 'series', 'arabic']) {
            if (source === 'akwam' && (name === 'arabic') !== (key === 'akwam.arabic')) continue;
            const section = data.sections?.[name];
            const updated = section?.updated * 1000;
            if (!Number.isFinite(updated) || updated > Date.now() + 5 * MINUTE ||
                Date.now() - updated >= MAX_AGE || !Array.isArray(section.items)) continue;
            const items = section.items.filter(item => item?.source === source &&
                item.type === (name === 'series' ? 'series' : 'movie') &&
                typeof item.name === 'string' && item.name.trim() && !item.catalogue_only &&
                remoteMediaUrl(item.url).startsWith('https://') && remoteMediaUrl(item.poster).startsWith('https://')
            ).slice(0, 12);
            if (items.length) sections[name] = {updated:section.updated, items};
        }
        return sections;
    }

    function nextCheck(sections) {
        return Math.min(...Object.values(sections).map(s => s.updated * 1000 + FRESH));
    }

    function restore() {
        for (const {source, key} of listings) {
            try {
                const data = JSON.parse(localStorage.getItem(STORAGE + key) || localStorage.getItem(STORAGE + source));
                const sections = validFeed({source, key}, data);
                if (!Object.keys(sections).length) continue;
                feeds.set(key, sections);
                due.set(key, Math.min(nextCheck(sections), data.retryAt || Infinity));
            } catch { /* Storage may be disabled or full. */ }
        }
        restored = true;
        if (feeds.size) firstVisit = false;
    }

    async function load({source, key, path}) {
        try {
            const timeout = source === 'sahid4u' || key === 'akwam.arabic' ? 27000 : 16000;
            const response = await fetch('/api/discover/' + path, {signal:AbortSignal.timeout(timeout)});
            if (!response.ok) throw new Error();
            const data = await response.json();
            const incoming = validFeed({source, key}, data);
            if (!Object.keys(incoming).length) throw new Error();
            const sections = validFeed({source, key}, {source, sections:feeds.get(key)});
            for (const [name, row] of Object.entries(incoming)) {
                if (!sections[name] || row.updated >= sections[name].updated) sections[name] = row;
            }
            feeds.set(key, sections);
            const next = nextCheck(sections);
            const retryAt = data.partial || next <= Date.now() ? Date.now() + RETRY : undefined;
            due.set(key, retryAt || next);
            try { localStorage.setItem(STORAGE + key, JSON.stringify({source, sections, retryAt})); } catch {}
        } catch {
            // An unavailable source must not renew or erase its earlier result.
            due.set(key, Date.now() + RETRY);
        }
    }

    function schedule() {
        clearTimeout(timer);
        if (!active || document.hidden || loading) return;
        const hour = 60 * MINUTE;
        const delay = Math.min(hour - Date.now() % hour, ...listings.map(({key}) => (due.get(key) || 0) - Date.now()));
        timer = setTimeout(refresh, Math.max(100, delay));
    }

    async function refresh() {
        clearTimeout(timer);
        if (!active || document.hidden || loading) return;
        const pending = listings.filter(({key}) => !(due.get(key) > Date.now()));
        if (pending.length) {
            loading = true;
            // Coalesce fast answers into one paint. Don't make a cold visit wait
            // for a provider that takes the entire timeout to answer.
            let batch;
            const notify = () => { if (active && !document.hidden) onChange(); };
            const fallback = firstVisit && setTimeout(() => { firstVisit = false; notify(); }, 2500);
            await Promise.all(pending.map(async listing => {
                await load(listing);
                if (!batch && feeds.has(listing.key)) {
                    batch = setTimeout(() => { batch = null; notify(); }, 250);
                }
            }));
            clearTimeout(batch);
            clearTimeout(fallback);
            loading = false;
            firstVisit = false;
        }
        if (active && !document.hidden) onChange();
        schedule();
    }

    function setActive(value) {
        active = value;
        if (active && !restored) restore();
        if (active) refresh();
        else clearTimeout(timer);
    }

    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('pageshow', refresh);
    window.addEventListener('online', () => {
        for (const {key} of listings) {
            if (!feeds.has(key) || nextCheck(feeds.get(key)) <= Date.now()) due.delete(key);
        }
        refresh();
    });

    function selection() {
        const now = Date.now();
        const hour = Math.floor(now / (60 * MINUTE));
        const offset = hour % sources.length;
        const order = [...sources.slice(offset), ...sources.slice(0, offset)];
        const rows = (source, section) => {
            const row = feeds.get(source + '.' + section)?.[section] || feeds.get(source)?.[section];
            return row && now - row.updated * 1000 < MAX_AGE ? row.items : [];
        };
        // Reconcile providers that omit the release year. Keep separate editions
        // whenever we have two distinct years, or when a dub is explicitly marked.
        const years = new Map();
        const identities = new Map();
        const covers = new Map();
        for (const source of order) {
            for (const section of ['movies', 'series', 'arabic']) {
                for (const item of rows(source, section)) {
                    const {title, year} = titleMeta(item);
                    const name = movieKey(title).replace(/[أإآ]/g, 'ا') || item.url;
                    const key = JSON.stringify([item.type, name, /مدبلج/.test(item.name)]);
                    if (year && !years.has(key)) years.set(key, year);
                    identities.set(item.url, {key, name, year});
                    if (year && item.type === 'movie' && ['akwam', 'egydead', 'faselhd', 'sahid4u'].includes(source)) {
                        covers.set(key + year, item.poster);
                    }
                }
            }
        }
        const release = item => {
            const {key, year} = identities.get(item.url);
            return key + (year || years.get(key) || '');
        };
        const mix = (section, limit, seen = new Set(), forBanner = false) => {
            const queues = (forBanner ? sources : order).map(source => rows(source, section).slice());
            const result = [];
            for (let round = 0; round < limit; round++) {
                for (const queue of queues) {
                    while (queue.length) {
                        const item = queue.shift();
                        const key = release(item);
                        const {name, year} = identities.get(item.url);
                        // Keep remakes and dubs in the galleries but avoid putting
                        // the same headline on the banner twice in a day.
                        const identity = forBanner ? name : key;
                        if (seen.has(identity) || seen.has(item.url)) continue;
                        seen.add(identity);
                        seen.add(item.url);
                        // Some catalogues publish only landscape thumbnails. Use a
                        // portrait from an exact edition for the card, retaining
                        // the original artwork for the banner and all title links.
                        const wide = ['wecima', 'royaldrama'].includes(item.source);
                        const cover = wide && year && covers.get(key);
                        result.push(cover ? {...item, poster:cover, backdrop:item.poster} : item);
                        break;
                    }
                }
            }
            return result;
        };

        const movieKeys = new Set();
        const movies = mix('movies', 12, movieKeys);
        const series = mix('series', 12);
        const arabic = mix('arabic', 12);
        if (firstVisit && !movies.length && !series.length && !arabic.length) return null;
        // Allocate a full day's distinct releases in stable provider order first.
        // Every six hours the lead returns to a provider with its next movie.
        const slots = mix(movies.length ? 'movies' : 'arabic', 4, new Set(), true);
        const turn = Math.floor(hour / sources.length) + offset;
        const featured = [];
        const shown = new Set();
        for (const source of order) {
            const choices = slots.filter(item => item.source === source);
            if (!choices.length) continue;
            const item = choices[turn % choices.length];
            featured.push(item);
            shown.add(release(item));
            shown.add(item.url);
        }
        const local = mix('arabic', 6, shown);
        const picks = mix('movies', 3, shown);
        const shows = mix('series', 3);
        const allMovies = [...movies, ...mix('arabic', 12, movieKeys)];
        return {
            featured, movies:allMovies, series, arabic,
            picks, shows, local,
            offline:!movies.length && !series.length && !arabic.length,
        };
    }

    return {setActive, selection};
}
