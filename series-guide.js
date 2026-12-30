// One guide per open title. Network work belongs to the modal, while the
// selection and completed catalogue responses survive a trip to the player.
const SeriesGuide = (() => {
    let active;
    function cancel() {
        active?.abort();
        active = null;
    }
    const node = (tag, cls, text) => {
        const el = document.createElement(tag);
        el.className = cls;
        if (text != null) el.textContent = text;
        if (tag === 'button') el.type = 'button';
        return el;
    };
    const seasonLabel = n => n === 0 ? tr('Specials','حلقات خاصة') :
        n == null ? tr('Other episodes','حلقات أخرى') : tr('Season ','الموسم ') + n;
    const episodeLabel = n => tr('Episode ','الحلقة ') + n;
    const chapterQuery = (title, season, episode) => {
        const part = (letter, n) => n == null ? '' : letter + String(n).padStart(2,'0');
        return (title + ' ' + part('S',season) + part('E',episode)).trim();
    };
    const numeric = n => n !== '' && n != null && Number.isSafeInteger(+n) && +n >= 0 ? +n : null;
    const sourceOrder = ['akwam','sahid4u','wecima','egydead','faselhd','royaldrama'];
    const order = (a,b) => sourceOrder.indexOf(a.source) - sourceOrder.indexOf(b.source);
    const sourceName = item => sourceLabels[item.source] + (item.dubbed ? tr(' · Dubbed',' · مدبلج') : '');
    const sourceKey = item => item.source + (item.dubbed ? '-dub' : '');
    const byNumber = (a, b) => (a ?? Infinity) - (b ?? Infinity);

    async function catalogue(item, signal) {
        if (typeof PublicPlayer !== 'undefined') return PublicPlayer.detail(item, signal, true);
        switch (item.source) {
            case 'akwam': return apiGetEpisodes(item.url);
            case 'egydead': return egyDeadGetList(item.url, item.type === 'season' ? 'episodes' : 'seasons', 0, signal);
            case 'faselhd': return faselhdSeries(item.slug || new URL(item.url).pathname.split('/').filter(Boolean).pop());
            case 'royaldrama': return royaldramaDetail(item.url, signal);
            case 'wecima': return item.post_id && item.type === 'season' ?
                wecimaEpisodes(item.post_id, item.season_number) : wecimaSeries(item.url);
            case 'sahid4u': return item.type === 'series' ? sahid4uGetSeasons(item.url) : sahid4uGetEpisodes(item.url);
        }
    }

    // Combine pages and individual episode hits. Never zip lists by position:
    // one catalogue may skip an episode or list its newest episodes first.
    function collect(entry, responses) {
        const seasons = new Map(), providers = new Map(), tasks = new Map();
        const hasLater = [...entry.seasons].some(n => n > 1);
        const ordinary = hasLater ? null : 1;
        // A search hit can omit the season while a publisher's episode tab
        // identifies it explicitly. Only use that evidence for the same URL.
        const confirmed = new Map();
        for (const [url, data] of responses) {
            if (data.currentSeason != null) confirmed.set(url, data.currentSeason);
            for (const ep of data.episodes || []) {
                if (ep.seasonNumber != null) confirmed.set(ep.url, ep.seasonNumber);
            }
            for (const part of data.seasons || []) {
                if (part.number != null) for (const ep of part.episodes || []) confirmed.set(ep.url, part.number);
            }
        }
        function season(n) {
            if (!seasons.has(n)) seasons.set(n, new Map());
            return seasons.get(n);
        }
        function episode(ep, parent, fallback) {
            const url = remoteMediaUrl(ep.url);
            if (!url) return;
            const number = numeric(ep.number) ?? numeric(ep.episode) ?? numeric(ep.episode_number) ??
                SearchTitles.numbers(ep.name || ep.title).episode;
            const s = numeric(ep.seasonNumber) ?? numeric(ep.season_number) ??
                SearchTitles.numbers(ep.name).season ?? fallback;
            const episodes = season(s);
            // Two unconfirmed seasons can both have an episode 1. Don't
            // silently switch between them in automatic playback.
            const key = number == null ? url : s == null ? sourceKey(parent) + ':' + number : String(number);
            if (!episodes.has(key)) episodes.set(key, {key, number, choices:new Map()});
            const row = episodes.get(key);
            const dubbed = parent.dubbed || /مدبلج/.test(ep.name);
            const label = number == null ? ep.name || ep.title || tr('Episode','حلقة') : episodeLabel(number);
            const item = {...ep, type:'episode', source:parent.source, url, number, dubbed,
                searchQuery:chapterQuery(entry.title, s, number),
                name:[entry.title, seasonLabel(s), label].join(' · ') + (dubbed ? tr(' · Dubbed',' · مدبلج') : '')};
            // Two copies of the same provider's list may come from the index
            // and the current season page. Prefer the live source when known.
            const previous = row.choices.get(sourceKey(item));
            if (!previous || previous.url.startsWith('https://www.faselhd.si/')) row.choices.set(sourceKey(item), item);
        }
        function add(item, s) {
            const data = responses.get(item.url);
            if (!data) {
                if (!item.catalogue_only) tasks.set(item.url, {item, season:s});
                return;
            }
            for (const [i, part] of (data.seasons || []).entries()) {
                const n = numeric(part.number) ?? numeric(part.season_number) ??
                    SearchTitles.labelNumber(part.name) ?? (data.seasons.length === 1 ? s : null) ?? i + 1;
                season(n);
                if (part.episodes?.length) {
                    for (const ep of part.episodes) episode(ep, item, n);
                } else if (part.url || data.post_id) {
                    const child = {...part, source:item.source, type:'season', dubbed:item.dubbed,
                        post_id:data.post_id, season_number:n, url:part.url || item.url + '#season-' + n};
                    if (child.url === item.url) continue;
                    const loaded = responses.get(child.url);
                    if (!loaded) tasks.set(child.url, {item:child, season:n});
                    else for (const ep of loaded.episodes || []) episode(ep, child, n);
                }
            }
            for (const ep of data.episodes || []) episode(ep, item, s ?? ordinary);
        }
        const probes = new Map();
        for (const raw of entry.group) {
            const meta = SearchTitles.parsed(raw);
            const s = entry.seasonByItem.get(raw) ?? confirmed.get(raw.url) ?? null;
            const isEpisode = raw.type === 'episode' || meta.episode != null;
            const item = {...raw, type:isEpisode ? 'episode' : raw.type, dubbed:meta.lang === 'dubbed', seasonNumber:s,
                number:meta.episode ?? numeric(raw.number)};
            const provider = sourceKey(item);
            if (!providers.has(provider)) providers.set(provider,[]);
            providers.get(provider).push(item);
            if (s != null) season(s);
            const key = provider + ':' + (s ?? '');
            if (isEpisode) {
                episode(item, item, s ?? ordinary);
                if (!probes.has(key)) probes.set(key, item);
            } else {
                probes.set(key, null);
                add(item, s);
                for (const ep of raw.searchEpisodes || []) episode(ep, item, s ?? ordinary);
            }
        }
        // When only individual episodes were returned, read at most one
        // episode's sibling list for that provider and season.
        for (const item of probes.values()) {
            if (!item || (typeof PublicPlayer === 'undefined' && item.source !== 'royaldrama')) continue;
            add(item, item.seasonNumber ?? ordinary);
        }
        return {seasons, providers, tasks:[...tasks.values()]};
    }

    // Browsing can start from a single card rather than the search results.
    // Match the selected show locally first. Never request a season on hover.
    function browse(item) {
        const {name} = SearchTitles.parsed(item);
        const sources = Object.keys(searches);
        const selected = SearchTitles.address(item);
        const hits = new Map([[selected,item]]);
        function merge(items) {
            for (const other of items) {
                if (!['episode','series','season'].includes(other.type)) continue;
                const href = PublicDirectory.title(other.source,other.url);
                if (!href) continue;
                const key = SearchTitles.address(other);
                if (!hits.has(key) || SearchTitles.moreSpecific(hits.get(key),other)) hits.set(key,other);
            }
            const groups = SearchTitles.group([...hits.values()],name);
            return [...groups.values()].find(group => group.group.includes(hits.get(selected)));
        }
        const entry = merge(PublicDirectory.exactSeries(name, sources));
        const queue = sources.slice();
        entry.discover = async signal => {
            async function fetchNext() {
                while (!signal.aborted && queue.length) {
                    const source = queue.shift();
                    const request = new AbortController();
                    // Back can reopen the guide before the cancelled fetch settles.
                    const stop = () => {
                        queue.unshift(source);
                        request.abort();
                    };
                    const timer = setTimeout(() => request.abort(), 10000);
                    signal.addEventListener('abort',stop,{once:true});
                    try {
                        const matches = await PublicDirectory.search(source, name, 'series', request.signal);
                        if (signal.aborted) return;
                        const updated = merge(matches);
                        Object.assign(entry,updated);
                        entry.refresh?.();
                    } catch { /* Existing results remain selectable. */ }
                    finally {
                        clearTimeout(timer);
                        signal.removeEventListener('abort',stop);
                    }
                }
            }
            await Promise.all([fetchNext(),fetchNext()]);
            if (!signal.aborted) {
                entry.discover = null;
                entry.refresh?.();
            }
        };
        open(entry);
    }

    function open(entry, view = {}) {
        state.activeItem = null;
        state.modalHistory = [];
        openModal(entry.title);
        const controller = active = new AbortController();
        const signal = controller.signal;
        const hasEpisodePicker = typeof PublicPlayer !== 'undefined';
        const responses = view.responses ||= new Map();
        const running = new Map(), failed = new Set();
        const requested = SearchTitles.numbers(state.view === 'search' ? state.query : '');
        if (!Object.hasOwn(view, 'season') && requested.season == null && !entry.seasons.size) {
            view.unconfirmed = entry.group[0];
        }
        const back = () => open(entry, view);
        const box = node('section', 'series-guide');
        const top = node('div','guide-head');
        const overview = node('div', 'guide-meta');
        const info = node('div', 'guide-info');
        const count = node('span', 'guide-count');
        const providerToggle = node('button','guide-catalogues',tr('Source pages','صفحات المصادر'));
        providerToggle.insertAdjacentHTML('beforeend', icon('next'));
        const sourceList = node('div','guide-links');
        sourceList.hidden = true;
        sourceList.id = 'guide-links';
        providerToggle.setAttribute('aria-controls', sourceList.id);
        providerToggle.setAttribute('aria-expanded','false');
        providerToggle.onclick = () => {
            sourceList.hidden = !sourceList.hidden;
            providerToggle.setAttribute('aria-expanded',String(!sourceList.hidden));
        };
        overview.append(info, count);
        const artwork = new Map();
        for (const hit of entry.group) {
            if ((hit.poster || hit.thumbnail) && !artwork.has(hit.source)) artwork.set(hit.source, hit);
        }
        const art = entry.art || artwork.get('akwam') || artwork.values().next().value;
        if (art) top.append(poster(art, [...artwork.values()].filter(hit => hit !== art).slice(0, 2)));
        top.append(overview);
        const toolbar = node('div','guide-toolbar');
        const selector = node('select','guide-season');
        selector.setAttribute('aria-label', tr('Season','الموسم'));
        const filter = node('input','episode-filter-input');
        filter.type = 'search';
        filter.dir = 'auto';
        filter.placeholder = tr('Find an episode','ابحث عن حلقة');
        filter.setAttribute('aria-label', tr('Find an episode','ابحث عن حلقة'));
        filter.value = view.filter ?? (requested.episode == null ? '' : String(requested.episode));
        toolbar.append(selector, filter);
        const line = node('div', 'guide-status');
        const status = node('span','');
        status.setAttribute('role', 'status');
        const retry = node('button', 'guide-retry', tr('Retry','إعادة المحاولة'));
        retry.onclick = () => { failed.clear(); refresh(); };
        line.append(status,retry);
        const list = node('div','guide-list');
        const pages = node('nav','');
        const downloads = node('div', 'guide-downloads');
        box.append(top, toolbar, line, list, pages, providerToggle, sourceList, downloads);
        dom.modalList.append(box);
        let data, rows = [], automatic = !Object.hasOwn(view, 'season');
        let playing;
        const current = () => !signal.aborted && (box.isConnected || playing?.nav.isConnected);
        const visible = () => {
            const value = SearchTitles.fold(filter.value);
            if (!value) return rows;
            if (/^\d+$/.test(value)) return rows.filter(r => r.number === +value);
            return rows.filter(r => SearchTitles.fold(r.label).includes(value));
        };
        function focusEpisode(key) {
            const el = [...list.querySelectorAll('.guide-episode')].find(button => button.dataset.key === key);
            if (!el) return;
            el.focus({preventScroll:true});
            el.scrollIntoView({block:'nearest',behavior:'instant'});
        }
        function selectSeason() {
            automatic = false;
            view.unconfirmed = null;
            view.season = selector.value === '' ? null : Number(selector.value);
            view.page = 1;
            view.filter = filter.value = '';
            view.expanded = view.focus = null;
            refresh();
        }
        selector.onchange = selectSeason;
        filter.oninput = () => {
            automatic = false;
            view.filter = filter.value;
            view.page = 1;
            view.expanded = view.focus = null;
            renderRows();
        };
        function openOriginal(item) {
            view.focus = null;
            handleItemClick(item, item.type);
            state.modalHistory.unshift(back);
            dom.modalBackBtn.style.display = 'flex';
        }
        function seasonRows(guide, season) {
            const result = [...(guide.seasons.get(season)?.values() || [])].sort((a,b) => byNumber(a.number,b.number));
            for (const row of result) {
                row.items = [...row.choices.values()].sort(order);
                row.label = row.number == null ? row.items[0].name.split(' · ').slice(2).join(' · ') : episodeLabel(row.number);
            }
            return result;
        }
        function launch(row, item) {
            view.focus = view.expanded = row.key;
            if (!hasEpisodePicker) {
                openOriginal(item);
                return;
            }
            // The guide and its in-flight lookups live across this transition.
            // The previous player's requests still stop on every episode change.
            state.modalHistory = [back];
            active = null;
            let picker;
            try { picker = PublicPlayer.episode(item); }
            finally { active = controller; }
            const nav = node('div', 'guide-navigation');
            const chapter = node('span', 'guide-chapter');
            const add = (step, name, arrow) => {
                const button = node('button', 'btn-secondary btn-sm');
                button.innerHTML = icon(arrow);
                button.append(node('span','',name));
                button.setAttribute('aria-label', name);
                button.onclick = () => {
                    const target = rows[rows.findIndex(r => r.key === view.focus) + step];
                    if (!target) return;
                    view.filter = '';
                    view.page = Math.floor(rows.indexOf(target) / titlesPerPage) + 1;
                    const same = target.choices.get(sourceKey(item));
                    if (same) return launch(target, same);
                    view.focus = view.expanded = target.key;
                    back();
                };
                return button;
            };
            const previous = add(-1, tr('Previous','السابقة'), 'back');
            const next = add(1, tr('Next','التالية'), 'next');
            nav.append(previous, chapter, next);
            dom.modalList.prepend(nav);
            playing = {nav, url:item.url, update() {
                const index = rows.findIndex(r => r.key === view.focus);
                const episode = rows[index];
                // Follow late season confirmation by the exact episode URL.
                const match = episode?.items.find(option => option.url === item.url);
                previous.disabled = !match || index === 0;
                next.disabled = !match || index === rows.length - 1;
                if (match) {
                    chapter.textContent = seasonLabel(view.season) + ' · ' + episode.label;
                    dom.modalTitle.textContent = entry.title;
                }
                picker.update(match || item, responses.get(item.url), running.has(item.url));
            }};
            entry.refresh = refresh;
            playing.update();
        }
        function drawEpisode(row) {
            const wrap = node('div','guide-row');
            const open = node('button','guide-episode');
            open.dataset.key = row.key;
            const names = row.items.map(sourceName);
            const summary = names.slice(0,2).join(' · ') + (names.length > 2 ? ' +' + (names.length - 2) : '');
            const hint = node('bdi','guide-providers',summary);
            hint.dir = 'ltr';
            hint.title = names.join(' · ');
            hint.setAttribute('aria-hidden','true');
            open.append(node('strong','',row.label), hint);
            const expand = row.items.length > 1;
            open.insertAdjacentHTML('beforeend', icon(expand ? 'next' : 'play'));
            wrap.append(open);
            if (expand) {
                open.setAttribute('aria-expanded', String(view.expanded === row.key));
                if (view.expanded === row.key) {
                    const choices = node('div', 'guide-choices');
                    for (const item of row.items) {
                        const line = node('div','choice');
                        const play = node('button','list-item');
                        play.dataset.source = sourceKey(item);
                        play.append(node('bdi','',sourceName(item)));
                        play.insertAdjacentHTML('beforeend', icon('play'));
                        play.onclick = () => launch(row,item);
                        line.append(play,saveButton(item));
                        choices.append(line);
                    }
                    wrap.append(choices);
                }
            }
            open.onclick = () => {
                automatic = false;
                if (!expand) return launch(row, row.items[0]);
                view.expanded = view.expanded === row.key ? null : row.key;
                renderRows();
                focusEpisode(row.key);
            };
            return wrap;
        }

        function renderRows() {
            const matches = visible();
            const focused = document.activeElement;
            const old = focused.closest('.guide-row');
            const key = old?.querySelector('.guide-episode')?.dataset.key;
            if (key) {
                const at = matches.findIndex(row => row.key === key);
                if (at !== -1) view.page = Math.floor(at / titlesPerPage) + 1;
            }
            const result = pageItems(matches, pages, view.page, number => {
                view.page = number;
                view.expanded = null;
                renderRows();
                list.querySelector('.guide-episode')?.focus();
            });
            view.page = result.page;
            list.replaceChildren(...result.rows.map(drawEpisode));
            if (!matches.length && rows.length) list.append(node('p', 'guide-empty', tr('No matching episode.','مفيش حلقة مطابقة.')));
            if (old) {
                const replacement = [...list.querySelectorAll('.guide-row')].find(el => el.querySelector('.guide-episode').dataset.key === key);
                const options = [...(replacement?.querySelectorAll('button') || [])];
                const target = options.find(button => button.dataset.source && button.dataset.source === focused.dataset.source ||
                    button.dataset.url && button.dataset.url === focused.dataset.url) || options[0];
                target?.focus({preventScroll:true});
            }
            const n = matches.length;
            const total = filter.value ? n + '/' + rows.length : String(n);
            const loading = running.size || entry.discover || state.searching;
            const unavailable = requested.season != null && view.season === requested.season && !data.seasons.has(view.season);
            status.textContent = (rows.length ? total + tr(n === 1 ? ' episode' : ' episodes', n > 2 && n < 11 ? ' حلقات' : ' حلقة') : '') +
                (loading ? (rows.length ? ' · ' : '') + tr('Checking sources…','بنراجع المصادر…') :
                 rows.length ? '' : unavailable ? tr('This season is unavailable. Choose another season.','الموسم ده مش متاح. اختار موسم تاني.') :
                     tr('No episode list yet. Check the source pages below.','قائمة الحلقات مش متاحة. شوف صفحات المصادر تحت.'));
            retry.hidden = !!running.size || !data.tasks.some(task => failed.has(task.item.url) &&
                (task.season == null || task.season === view.season));
        }

        function renderLinks() {
            // Prefer the whole series, then the selected season. A source
            // that supplied individual episodes must identify its destination.
            function rank(item) {
                if (item.type !== 'episode' && item.seasonNumber == null) return 0;
                const current = item.seasonNumber === view.season;
                return (current ? 1 : 3) + (item.type === 'episode' ? 1 : 0);
            }
            const providers = [...data.providers.values()].map(hits => hits.sort((a,b) => rank(a)-rank(b) ||
                byNumber(a.seasonNumber,b.seasonNumber) || byNumber(a.number,b.number))[0]).sort(order);
            const links = providers.map(item => {
                const line = node('div','choice');
                const source = node('button','list-item');
                const title = node('span','guide-destination');
                title.append(node('bdi','',sourceName(item)));
                const parts = [];
                if (item.seasonNumber != null) parts.push(seasonLabel(item.seasonNumber));
                if (item.type === 'episode') parts.push(item.number != null ? episodeLabel(item.number) : item.name);
                const detail = parts.join(' · ') || tr('Series page','صفحة المسلسل');
                title.append(node('small','',detail));
                source.append(title);
                const target = {...item, name:[entry.title, detail, sourceName(item)].join(' · '),
                    searchQuery:chapterQuery(entry.title, item.seasonNumber, item.number)};
                if (item.type === 'series' && entry.year && SearchTitles.parsed(item).premiere === entry.year) {
                    target.ratingTitle = entry.title;
                    target.year = entry.year;
                }
                source.onclick = () => openOriginal(target);
                source.insertAdjacentHTML('beforeend', icon('next'));
                line.append(source, saveButton(target));
                return line;
            });
            sourceList.replaceChildren(...links);
            downloads.replaceChildren();
            for (const item of providers) {
                if (!['akwam','sahid4u','egydead'].includes(item.source)) continue;
                const episodes = rows.map(row => row.choices.get(sourceKey(item))).filter(Boolean);
                if (!episodes.length) continue;
                const label = [entry.title, seasonLabel(view.season), sourceName(item)].join(' · ');
                Downloads.seasonButton(item.source, episodes, back, null, label, downloads,
                    typeof PublicSave === 'undefined' ? undefined : PublicSave.season);
                const button = downloads.lastElementChild;
                if (button) button.querySelector('span').textContent = tr('Download season','تحميل الموسم') +
                    ' · ' + sourceName(item) + ' (' + episodes.length + ')';
            }
        }

        async function load(task) {
            const {item} = task;
            const job = new AbortController();
            running.set(item.url, job);
            const stop = () => job.abort();
            signal.addEventListener('abort',stop,{once:true});
            const timer = setTimeout(stop, 10500);
            try {
                const response = await catalogue(item, job.signal);
                if (!response || job.signal.aborted) throw new Error('No catalogue data');
                responses.set(item.url,response);
            } catch {
                if (current() && running.get(item.url) === job) failed.add(item.url);
            } finally {
                clearTimeout(timer);
                signal.removeEventListener('abort',stop);
                if (running.get(item.url) === job) {
                    running.delete(item.url);
                    if (current()) refresh();
                }
            }
        }

        function refresh() {
            if (!current()) return;
            data = collect(entry, responses);
            const available = [...data.seasons.keys()].sort(byNumber);
            // A later hit can confirm that a numbered title was a specific
            // season. Follow the card that was opened, including on Back.
            const confirmed = entry.seasonByItem.get(view.unconfirmed);
            if (confirmed != null) {
                view.season = confirmed;
                automatic = false;
                view.unconfirmed = null;
            }
            if (automatic || (!data.seasons.has(view.season) && view.season !== requested.season)) {
                view.season = requested.season ?? available.find(n => n > 0) ?? available[0];
            }
            if (playing) {
                // The same episode may move out of "Other episodes" when
                // its tab arrives. Never follow just a matching number.
                for (const [season, episodes] of data.seasons) {
                    const row = [...episodes.values()].find(r => [...r.choices.values()].some(c => c.url === playing.url));
                    if (!row) continue;
                    view.season = season;
                    view.focus = view.expanded = row.key;
                    break;
                }
            }
            // Stop looking up an unselected season. Top-level catalogue
            // entries remain useful for finding the other season numbers.
            const tasks = data.tasks.filter(task => task.season == null || task.season === view.season);
            for (const [url, job] of running) {
                if (!tasks.some(task => task.item.url === url)) {
                    running.delete(url);
                    job.abort();
                }
            }
            for (const task of tasks) {
                if (running.size >= 2) break;
                if (!running.has(task.item.url) && !failed.has(task.item.url)) load(task);
            }
            rows = seasonRows(data, view.season);
            if (playing) return playing.update();
            dom.modalTitle.textContent = entry.title;
            filmRatings.add(info, {name:entry.title, type:'series', year:entry.year}, 'detail');
            const n = available.length;
            count.textContent = [entry.year, n ? n + tr(n === 1 ? ' season' : ' seasons', n > 2 && n < 11 ? ' مواسم' : ' موسم') :
                tr('Series','مسلسل')].filter(Boolean).join(' · ');
            if (view.season != null && !data.seasons.has(view.season)) {
                available.unshift(view.season);
            }
            const values = available.map(value => String(value ?? ''));
            if (selector.options.length !== available.length || values.some((v,i) => selector.options[i].value !== v)) {
                selector.replaceChildren(...available.map(value => new Option(seasonLabel(value), value ?? '')));
            }
            selector.value = String(view.season ?? '');
            toolbar.hidden = !available.length;
            const previous = document.activeElement;
            const saved = (sourceList.contains(previous) || downloads.contains(previous)) &&
                (previous.dataset.url || previous.textContent);
            renderLinks();
            if (saved) [...box.querySelectorAll('button')].find(b => (b.dataset.url || b.textContent) === saved)?.focus({preventScroll:true});
            renderRows();
        }
        entry.refresh = refresh;
        signal.addEventListener('abort', () => {
            if (entry.refresh === refresh) delete entry.refresh;
        }, {once:true});
        refresh();
        entry.discover?.(signal);
        if (view.focus) focusEpisode(view.focus);
    }

    return {open, browse, cancel};
})();
