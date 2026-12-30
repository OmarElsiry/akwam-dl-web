// Group search hits by the work a viewer chooses. Keep each original item
// intact for playback, sharing and saving, including its language edition.
const SearchTitles = (() => {
    const cache = new WeakMap();
    const digits = value => String(value ?? '').replace(/[٠-٩۰-۹]/g, ch =>
        String(ch.charCodeAt(0) - (ch < '۰' ? 1632 : 1776)));
    const fold = value => digits(value).normalize('NFKD').toLowerCase().replace(/[\p{M}ـ]/gu, '')
        .replace(/[أإآٱ]/g, 'ا').replace(/['’]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
    const stripPrefix = /^(?:(?:مشاهدة|تحميل|فيلم|مسلسل|انمي|أنمي|برنامج)\s+)+/;
    const stripTail = /(?:\s+(?:مترجم[ةه]?|مدبلج[ةه]?(?: (?:بالمصري|مصري|بالعامية المصرية|للعربية))?|اون لاين|أون لاين|كامل[ةه]?|والاخير[ةه]?|والأخير[ةه]?|(?:full\s*)?hd|(?:2160|1080|720|480|360)p|web[ .-]?dl|bluray))+$/i;
    const ordinals = new Map([
        'الاول', 'الثاني', 'الثالث', 'الرابع', 'الخامس', 'السادس', 'السابع', 'الثامن', 'التاسع', 'العاشر',
        'الحادي عشر', 'الثاني عشر', 'الثالث عشر', 'الرابع عشر', 'الخامس عشر', 'السادس عشر', 'السابع عشر',
        'الثامن عشر', 'التاسع عشر', 'العشرون'
    ].map((word, i) => [word, i+1]));
    ordinals.set('الاولى', 1);
    ordinals.set('الثانى', 2);
    ordinals.set('العشرين', 20);
    const ordinalWords = [...ordinals.keys()].sort((a,b) => b.length - a.length).join('|');
    const seasonLabel = new RegExp(String.raw`(?:^|[\s·:._–—-])(?:الموسم|موسم|الجزء|جزء|season|part|s|م)\s*[-.#:]?\s*(\d{1,3}|${ordinalWords})(?![\p{L}\p{N}])`, 'iu');
    const episodeLabel = /(?:^|[\s·:._–—-])(?:(?:ال)?حلق[ةه]|episode|ep|e|ح)\s*[-.#:]?\s*(\d{1,5})(?!\d)/iu;
    function numbers(value) {
        const raw = digits(value).replace(/[أإآٱ]/g, 'ا').replace(/ـ/g, ' ');
        const pair = raw.match(/(?:^|[\s·:._–—-])(?:s|م)\s*(\d{1,3})[\s._-]*(?:e|ح)\s*(\d{1,5})(?!\d)/i);
        const season = pair || raw.match(seasonLabel);
        const episode = pair || raw.match(episodeLabel);
        return {
            season:season ? ordinals.get(season[1]) ?? Number(season[1]) : null,
            episode:episode ? Number(pair ? pair[2] : episode[1]) : null,
            offset:Math.min(season?.index ?? raw.length, episode?.index ?? raw.length)
        };
    }
    function labelNumber(value) {
        const text = fold(value);
        return numbers(value).season ?? ordinals.get(text) ?? (/^\d{1,3}$/.test(text) ? Number(text) : null);
    }
    function parsed(item) {
        if (cache.has(item)) return cache.get(item);
        const raw = digits(item.name).normalize('NFC').replace(/\s+/g, ' ').trim();
        const show = ['series','season','episode'].includes(item.type);
        const lang = /مدبلج/.test(raw) ? 'dubbed' : /مترجم/.test(raw) ? 'subtitled' : '';
        const label = raw.replace(stripPrefix, '').replace(stripTail, '').trim() || raw;
        const chapters = show ? numbers(label) : {};
        let name = show ? label.slice(0, chapters.offset).replace(/[\s:·._–—-]+$/, '').trim() : label;
        // Some episode links repeat the episode number before the season label.
        if (item.source === 'wecima' && chapters.season != null) {
            const tail = name.match(/\s+(\d{1,3})$/);
            if (tail && (+tail[1] === chapters.season || +tail[1] === chapters.episode)) name = name.slice(0,tail.index);
        }
        const supplied = digits(item.year);
        let year = /^(?:19|20)\d\d$/.test(supplied) ? supplied : '';
        const ending = name.match(/^(.+?)\s+[(\[]?((?:19|20)\d\d)[)\]]?$/);
        if (ending && (year ? year === ending[2] : +ending[2] <= new Date().getFullYear())) {
            name = ending[1];
            year = ending[2];
        }
        name = name.replace(stripTail, '').trim();
        const type = show ? 'series' : item.type;
        let season = chapters.season ?? numericField(item.season_number ?? item.seasonNumber);
        let episode = chapters.episode ?? numericField(item.episode_number ?? item.episode);
        // The home feed shortens season names. Some Shahid4u cards even
        // point at a particular episode, which its sibling list then omits.
        if (show && ['akwam','sahid4u'].includes(item.source) && (season == null || episode == null)) {
            try {
                const path = decodeURIComponent(new URL(item.url).pathname).split('/').slice(item.source === 'akwam' ? 3 : 1).join(' ');
                const hint = numbers(path.replace(/-/g,' '));
                season ??= hint.season;
                // Akwam's first-season listing can have a bare series name
                // and an exact "<title>-1" slug beside a numbered sequel.
                // Never treat a digit already in the title as a season.
                if (item.source === 'akwam' && item.type === 'series' && season == null &&
                    fold(name) && fold(path) === fold(name) + ' 1') season = 1;
                if (item.source === 'sahid4u') episode ??= hint.episode;
            } catch { /* Only the supplied label can be used. */ }
        }
        // A later season's year isn't necessarily the first broadcast year.
        const premiere = show && (season > 1 || season === 0) ? '' : year;
        const key = fold(name);
        const mixed = name.match(/^[^a-z]*[\u0621-\u064a][^a-z]*\s+([a-z][a-z\d '’.,:&!?_-]+)$/i);
        const alias = mixed && fold(mixed[1]);
        const info = {name:name || label, type, key, lang, year, premiere, season, episode,
            alias:alias && alias.includes(' ') ? alias : ''};
        cache.set(item, info);
        return info;
    }
    function numericField(value) {
        const text = digits(value);
        return /^\d{1,5}$/.test(text) ? Number(text) : null;
    }
    function titleQuery(query) {
        const parsedQuery = parsed({name:query, type:'series'});
        if ((parsedQuery.episode != null || parsedQuery.season != null) &&
            parsedQuery.key && !/\bpart\s*\d+/i.test(query)) return parsedQuery.name;
        return query;
    }
    const address = row => new URL(row.url).href.replace(/%[a-f\d]{2}/gi, code => code.toUpperCase());
    function moreSpecific(previous, item) {
        if (item.source !== previous.source || parsed(item).type !== parsed(previous).type) return false;
        if (parsed(item).type !== 'series') return false;
        return (item.type === 'episode' && previous.type === 'series' && parsed(item).episode != null) ||
            (parsed(previous).season == null && parsed(item).season != null);
    }
    // Share a work only when a bilingual alias has an exact standalone hit.
    // Remakes with conflicting years never share an episode list or a player.
    function group(items, query) {
        const names = new Set(), numbered = new Set();
        for (const item of items) {
            const {type,key,season} = parsed(item);
            names.add(type + '|' + key);
            if (season != null) numbered.add(key + ' ' + season);
        }
        const buckets = new Map();
        for (const item of items) {
            const info = parsed(item);
            let title = info.alias && names.has(info.type + '|' + info.alias) ? info.alias : info.key;
            // Royal Drama can use "Title 2 مترجمة الحلقة 7". Accept that
            // shortcut only if an explicit Season 2 for that title also exists.
            let season = info.season;
            if (item.source === 'royaldrama' && info.episode != null && season == null &&
                numbered.has(title) && /\d\s+مترجم[ةه]?\s+الحلق[ةه]/.test(digits(item.name))) {
                const match = title.match(/^(.+) (\d{1,2})$/);
                if (match) {
                    title = match[1];
                    season = Number(match[2]);
                }
            }
            const id = title && ['movie','series'].includes(info.type) ? info.type + '|' + title : item.url;
            if (!buckets.has(id)) buckets.set(id, {title, years:new Set(), items:[]});
            const bucket = buckets.get(id);
            const premiere = season > 1 ? '' : info.premiere;
            if (premiere) bucket.years.add(premiere);
            bucket.items.push({item, season, premiere});
        }
        const needle = fold(titleQuery(query));
        const groups = new Map();
        for (const [id, bucket] of buckets) {
            const onlyYear = bucket.years.size === 1 ? [...bucket.years][0] : '';
            for (const {item, season, premiere} of bucket.items) {
                const meta = parsed(item);
                const year = premiere || onlyYear;
                const key = id + '|' + year;
                let entry = groups.get(key);
                if (!entry) {
                    const name = bucket.title;
                    const rank = name === needle || name + ' ' + year === needle ? 0 :
                        name.startsWith(needle + ' ') ? 1 : (' ' + name + ' ').includes(' ' + needle + ' ') ? 1.25 :
                        name.startsWith(needle) ? 1.5 : name.includes(needle) ? 2 : 3;
                    entry = {key, type:meta.type, group:[], title:meta.name, year, rank:rank + 4,
                        providers:new Set(), seasons:new Set(), seasonByItem:new Map(), originalName:meta.key};
                    groups.set(key, entry);
                }
                if (meta.key === bucket.title && entry.originalName !== bucket.title) {
                    entry.title = meta.name;
                    entry.originalName = meta.key;
                }
                if (!item.catalogue_only && entry.rank >= 4) entry.rank -= 4;
                entry.group.push(item);
                entry.providers.add(item.source);
                if (season != null) {
                    entry.seasons.add(season);
                    entry.seasonByItem.set(item,season);
                }
            }
        }
        return groups;
    }
    return {digits, fold, numbers, labelNumber, parsed, group, titleQuery, address, moreSpecific};
})();
