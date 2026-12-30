// Unreported capabilities stay on the regular layout.
const lightMode = !!navigator.connection?.saveData || navigator.deviceMemory <= 2 || navigator.hardwareConcurrency <= 2;
document.documentElement.classList.toggle('light-mode', lightMode);

// Keep in sync with api/release_quality.py. A quality tag can be next to an
// Arabic title or a resolution. Don't match words like Camera or HDTV.
function hasCameraQuality(value) {
    if (Array.isArray(value)) return value.some(hasCameraQuality);
    if (value && typeof value === 'object') {
        return ['name','title','slug','quality','quality_label','video_quality','label','badge','badges']
            .some(key => hasCameraQuality(value[key]));
    }
    if (typeof value !== 'string') return false;
    const text = value.normalize('NFKC').replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, '');
    return /(?:^|[^a-z])(?:(?:hd[\s._–—-]*)?cam(?:[\s._–—-]*rip)?|hd[\s._–—-]*t[\s._–—-]*[sc])(?![a-z])/i.test(text);
}

function isDiscoveryPick(item) {
    if (!item || hasCameraQuality(item)) return false;
    // Publishers also list announcements. Only trust an explicit year here,
    // since a number at the end of a film title can be part of its name.
    if (/^20\d\d$/.test(item.year) && Number(item.year) > new Date(cairoDay() * 86400000).getUTCFullYear()) return false;
    // A hostname ending in .cam or a poster filename is not a release label.
    try { return !hasCameraQuality(decodeURIComponent(new URL(item.url).pathname)); }
    catch { return false; }
}

// A calendar day in Cairo, independent of the viewer's time zone. Using a date
// ordinal (rather than elapsed 24-hour periods) also covers Egypt's DST changes.
const cairoDate = new Intl.DateTimeFormat('en-GB', {
    timeZone:'Africa/Cairo', day:'2-digit', month:'2-digit', year:'numeric'
});
function cairoDay(ms = Date.now()) {
    const [date, month, year] = cairoDate.format(ms).split('/').map(Number);
    return Date.UTC(year, month - 1, date) / 86400000;
}

function rotate(items, index) {
    if (!items.length) return [];
    const start = index % items.length;
    return items.slice(start).concat(items.slice(0, start));
}

// The API caches public metadata per provider. Keep the last good copy of each
// section on this device so a slow page, a reload or a short outage costs no blank rows.
function createDiscovery(sources, onChange) {
    const MINUTE = 60000;
    const FRESH = 15 * MINUTE;
    const RETRY = 2 * MINUTE;
    const MAX_AGE = 24 * 60 * MINUTE;
    // v1 dropped poster badges, so those rows cannot be checked after an upgrade.
    const STORAGE = 'vortexDiscovery.v2.';
    // Akwam's Arabic catalogue can take many seconds longer than its main
    // listings. It can arrive and retry independently of movies and shows.
    const listings = sources.flatMap(source => source === 'akwam' ? [
        {source, key:source, path:source + '?group=main'},
        {source, key:source + '.arabic', path:source + '?group=arabic'},
    ] : [{source, key:source, path:source}]);
    const feeds = new Map();
    const due = new Map();
    let timer, loading = false, active = false, restored = false, firstVisit = true;
    let dayTimer;

    // The next date boundary is independent of network retries. On a day when
    // clocks change, midnight need not be exactly 24 hours from the previous one.
    function scheduleDay() {
        clearTimeout(dayTimer);
        if (!active || document.hidden) return;
        const now = Date.now();
        const today = cairoDay(now);
        let low = now, high = now + 27 * 3600000;
        while (high - low > 100) {
            const mid = Math.floor((low + high) / 2);
            if (cairoDay(mid) === today) low = mid;
            else high = mid;
        }
        dayTimer = setTimeout(() => {
            if (active && !document.hidden) onChange();
            scheduleDay();
        }, high - now);
    }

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
                typeof item.name === 'string' && item.name.trim() && !item.catalogue_only && isDiscoveryPick(item) &&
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
        const delay = Math.min(...listings.map(({key}) => (due.get(key) || 0) - Date.now()));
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
            async function pull() {
                while (pending.length && active && !document.hidden) {
                    const listing = pending.shift();
                    await load(listing);
                    if (!batch && feeds.has(listing.key)) {
                        batch = setTimeout(() => { batch = null; notify(); }, lightMode ? 650 : 250);
                    }
                }
            }
            const slots = lightMode ? Math.min(2, pending.length) : pending.length;
            await Promise.all(Array.from({length:slots}, pull));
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
        scheduleDay();
        if (active) refresh();
        else clearTimeout(timer);
    }

    function resume() {
        scheduleDay();
        if (active && !document.hidden) onChange();
        refresh();
    }
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('pageshow', resume);
    window.addEventListener('online', () => {
        for (const {key} of listings) {
            if (!feeds.has(key) || nextCheck(feeds.get(key)) <= Date.now()) due.delete(key);
        }
        refresh();
    });

    // The home page merges duplicate films. Keep the underlying catalogue
    // links available for a later search or a different playback source.
    function recent(source, sections) {
        if (!restored) restore();
        const result = [];
        for (const section of sections) {
            const row = feeds.get(source + '.' + section)?.[section] || feeds.get(source)?.[section];
            if (row && Date.now() - row.updated * 1000 < MAX_AGE) result.push(...row.items);
        }
        return result;
    }

    function selection() {
        const now = Date.now();
        const day = cairoDay(now);
        const order = rotate(sources, day);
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
            const queues = order.map(source => {
                const row = rows(source, section);
                return forBanner ? rotate(row, day) : row.slice();
            });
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
        // Rotate both the leading provider and each provider's film, so the
        // whole lineup changes even when no new releases arrive overnight.
        const featured = mix(movies.length ? 'movies' : 'arabic', 1, new Set(), true);
        const shown = new Set();
        for (const item of featured) {
            shown.add(release(item));
            shown.add(item.url);
        }
        const local = mix('arabic', 6, shown);
        const picks = mix('movies', 3, shown);
        const shows = mix('series', 3);
        const allMovies = [...movies, ...mix('arabic', 12, movieKeys)];
        return {
            day, featured, movies:allMovies, series, arabic,
            picks, shows, local,
            offline:!movies.length && !series.length && !arabic.length,
            updated:Math.max(0, ...[...feeds.values()].flatMap(sections =>
                Object.values(sections).map(row => row.updated * 1000).filter(time => now - time < MAX_AGE))),
        };
    }

    return {setActive, selection, recentMovies:source => recent(source, ['movies','arabic']),
        recentSeries:source => recent(source, ['series'])};
}
