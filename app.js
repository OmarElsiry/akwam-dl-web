// ============================================================
//  State
// ============================================================
const state = {
    results:       [],
    refreshSearchText: null,
    sessionLibrary: false,
    groups:        new Map(),
    openResult:    null,
    searching:     false,
    searchPage:    1,
    drawerPage:    1,
    view:          'home',
    browseFilters: {},
    query:         '',
    provider:      'all',
    currentUrl:    '',
    currentEpisodes: [],
    favorites:     [],
    modalHistory:  [],
    storageKey:    'vortexFavorites',
    activeItem:    null,      // Track currently active item for sharing
    lastFocus:     null
};

// ============================================================
//  DOM References
// ============================================================
const dom = {
    searchBtn:       document.getElementById('searchBtn'),
    searchInput:     document.getElementById('searchInput'),
    resultsGrid:     document.getElementById('resultsGrid'),
    resultsPages:    document.getElementById('resultsPages'),
    loading:         document.getElementById('loading'),
    overlay:         document.getElementById('overlay'),
    mainModal:       document.getElementById('mainModal'),
    modalTitle:      document.getElementById('modalTitle'),
    modalList:       document.getElementById('modalList'),
    modalLoading:    document.getElementById('modalLoading'),
    closeModal:      document.getElementById('closeModal'),
    modalBackBtn:    document.getElementById('modalBackBtn'),
    modalExpandBtn:  document.getElementById('modalExpandBtn'),
    shareModalBtn:   document.getElementById('shareModalBtn'),
    finalUrl:        document.getElementById('finalUrl'),
    favoritesBtn:    document.getElementById('favoritesBtn'),
    resultsTitle: document.getElementById('resultsTitle'),
    results: document.getElementById('results'),
    discover: document.getElementById('discover'),
    searchForm: document.getElementById('searchForm'),
    recent: document.getElementById('recent'),
    sourceToggle: document.getElementById('sourceToggle'),
    filterType: document.getElementById('filterType'),
    filterSort: document.getElementById('filterSort'),
    searchStatus: document.getElementById('searchStatus'),
    noMatches: document.getElementById('noMatches'),
    providerSwitch:  document.getElementById('providerSwitch'),
    providerOpts:    document.querySelectorAll('.provider-opt'),
    drawer:          document.getElementById('drawer'),
    drawerOverlay:   document.getElementById('drawerOverlay'),
    favoritesList:   document.getElementById('favoritesList'),
    libraryFilter:   document.getElementById('libraryFilter'),
    closeDrawer:     document.getElementById('closeDrawer'),
    shareFavoritesBtn:document.getElementById('shareFavoritesBtn'),
    donateBtn:       document.getElementById('donateBtn'),
    donationOverlay: document.getElementById('donationOverlay'),
    closeDonation:   document.getElementById('closeDonation'),
    brandName:       document.getElementById('brandName'),
    pageTitle:       document.getElementById('pageTitle'),
    toastContainer:  document.getElementById('toastContainer'),
    favCountBadge:   document.getElementById('favCountBadge'),
    drawerCountLabel:document.getElementById('drawerCountLabel'),
    clearSearchBtn:  document.getElementById('clearSearchBtn'),
    resultsFilterBar:document.getElementById('resultsFilterBar'),
    skeletonGrid:    document.getElementById('skeletonGrid'),
    scrollTopBtn:    document.getElementById('scrollTopBtn')
};

const RECENT_KEY = 'vortexRecentSearches';


function loadRecentSearches() {
    try {
        const list = JSON.parse(localStorage.getItem(RECENT_KEY));
        return Array.isArray(list) ? list.filter(x => typeof x === 'string' && x.trim()).slice(0, 6) : [];
    } catch { return []; }
}

function saveRecentSearch(query) {
    const clean = (query || '').trim();
    if (!clean) return;
    const next = [clean, ...loadRecentSearches().filter(q => q.toLowerCase() !== clean.toLowerCase())].slice(0, 6);
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(next)); } catch {}
}

function syncClearBtn() {
    dom.clearSearchBtn.hidden = !dom.searchInput.value;
}

function setSkeletons(show) {
    if (show && !dom.skeletonGrid.children.length) {
        dom.skeletonGrid.innerHTML = '<div class="skeleton"></div>'.repeat(6);
    }
    dom.skeletonGrid.hidden = !show;
}

const sourceLabels = Object.fromEntries([...dom.providerOpts].map(opt => [opt.dataset.value, opt.textContent]));
const allPicks = Object.values(catalog).flat();
const offlinePicks = Object.fromEntries(Object.entries(catalog).map(([key, items]) =>
    [key, items.filter(isDiscoveryPick)]));
// Pages and the Python catalogue use api/wecima_hosts.json. Keep the
// standalone HTML fallback in sync for saved links and direct searches.
const wecimaCatalogues = typeof publishedWecimaHosts !== 'undefined' ? publishedWecimaHosts : [
    ['mywecima1.boats','mywecima1.lat','mywecima1.lol','mywecima1.homes','mywecima1.cam','myweciima.cam','myweecima.boats','myweecima.site'],
    ['wemycima1.lol','wemycima1.quest','wemycima1.living','wemycima1.cam','wemycimaa.lifestyle','wemycimaa.pics']
];
const wecimaOrigins = new Map(wecimaCatalogues.flatMap(hosts => hosts.map(host => [host, hosts[0]])));
const wecimaSites = [...wecimaOrigins.keys()];

function catalogueHost(item) {
    const url = remoteMediaUrl(item && savedUrl(item));
    if (!url) return '';
    const host = new URL(url).hostname.replace(/^www\./, '');
    return ['egydead.ca', 'shfu.cam', 'shahid4u.fans', 'shahid4u2.net', ...wecimaSites].includes(host) ? host : '';
}

function titleMeta(item) {
    const raw = String(item.name || 'Untitled').trim();
    const label = raw.replace(/^(?:مشاهدة |تحميل )?(?:فيلم|مسلسل|انمي) +/, '')
        .replace(/(?: +(?:مترجم[ةه]?|مدبلج[ةه]?(?: (?:بالمصري|مصري))?|اون لاين|كامل[ةه]?|(?:Full )?HD))+$/i, '').trim() || raw;
    const match = label.match(/^(.+?)\s+[(\[]?((?:19|20)\d{2})[)\]]?$/);
    // A year that is part of the title (e.g. Blade Runner 2049) should stay there.
    if (match && (item.year ? String(item.year) === match[2] : +match[2] <= new Date().getFullYear())) {
        return { title: match[1], year: match[2] };
    }
    return { title: label, year: item.year || '' };
}

function applyResultFilters(requested = state.searchPage, arriving = false) {
    const type = dom.filterType.value;
    const sort = dom.filterSort.value;
    const entries = [...state.groups.values()];
    const matching = entries.filter(entry => type === 'all' || entry.type === type ||
        entry.group.some(item => item.type === type));
    const byTitle = sort === 'az' && new Intl.Collator(tr('en','ar'), {sensitivity:'base'});
    matching.sort((a,b) => {
        if (byTitle) return byTitle.compare(a.title, b.title);
        if (sort === 'year') return (+b.year || 0) - (+a.year || 0);
        return a.rank - b.rank;
    });
    // Keep a remote user's current card or open dialog's return target on
    // screen when a later source inserts a better match before it.
    if (arriving) {
        const anchor = dom.resultsGrid.contains(document.activeElement) ? document.activeElement : state.lastFocus;
        if (anchor && dom.resultsGrid.contains(anchor)) {
            const at = matching.findIndex(entry => entry.shell?.contains(anchor));
            if (at >= 0) requested = 1 + Math.floor(at / titlesPerPage);
        }
    }
    const {rows, page} = pageItems(matching, dom.resultsPages, requested, number => {
        applyResultFilters(number);
        focusPage(dom.resultsGrid);
    });
    state.searchPage = page;
    const focused = dom.resultsGrid.contains(document.activeElement) ? document.activeElement : null;
    const visible = new Set(rows);
    for (const entry of entries) {
        if (!entry.shell || visible.has(entry)) continue;
        clearArtwork(entry.shell);
        entry.shell.remove();
        entry.shell = null;
    }
    rows.forEach((entry, index) => {
        if (!entry.shell) {
            entry.shell = titleCard(entry.group[0], 'result-item');
            updateGroup(entry);
        }
        const {shell} = entry;
        if (shell !== dom.resultsGrid.children[index]) dom.resultsGrid.insertBefore(shell, dom.resultsGrid.children[index]);
    });
    if (focused && document.activeElement !== focused) {
        (focused.isConnected ? focused : dom.resultsGrid.querySelector('.result-item'))?.focus({preventScroll:true});
    }
    dom.noMatches.hidden = !entries.length || matching.length > 0;
    if (!dom.noMatches.hidden) {
        dom.noMatches.innerHTML = `<p>${tr('No results of this type.','مفيش نتائج من النوع ده.')}</p><button class="btn-secondary">${tr('Show all types','عرض كل الأنواع')}</button>`;
        dom.noMatches.querySelector('button').onclick = () => {
            dom.filterType.value = 'all';
            applyResultFilters();
            dom.filterType.focus();
        };
    }
}

dom.filterType.onchange = dom.filterSort.onchange = () => applyResultFilters(1);

function updateFavBadge() {
    const count = state.favorites.length;
    if (dom.favCountBadge) {
        dom.favCountBadge.textContent = String(count);
        dom.favCountBadge.hidden = count === 0;
    }
    if (dom.drawerCountLabel) {
        dom.drawerCountLabel.textContent = tr(`${count} saved`, `${count} محفوظ`);
    }
}

function updatePageTitle() {
    const name = dom.brandName.textContent;
    const title = state.view === 'home' ? tr('Movies & series','أفلام ومسلسلات') : pageName(state.view);
    document.title = name + ' · ' + title;
    document.getElementById('donationTitle').textContent = tr('Support ', 'ادعم ') + name;
}

function updateBranding() {
    const host = window.location.hostname;
    let name = 'Vortex';
    if (host.includes('lazyus')) name = 'Lazyus';
    else if (host.includes('zilos')) name = 'Zilos';
    if (dom.brandName) dom.brandName.innerText = name;
    document.querySelector('.footer-brand').textContent = name;
    updatePageTitle();
    state.storageKey = `${name.toLowerCase()}Favorites`;
    readFavorites();
    updateFavBadge();
}
updateBranding();

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>'"]/g, char => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
    })[char]);
}

function safeRemoteUrl(value) {
    if (typeof value !== 'string' || !value.trim()) return '';
    try {
        const url = new URL(value, window.location.origin);
        return ['http:', 'https:'].includes(url.protocol) ? url.href : '';
    } catch (_) {
        return '';
    }
}

function remoteMediaUrl(raw, base) {
    if (typeof raw !== 'string' || !raw.trim() || raw.startsWith('#')) return '';
    try {
        const url = new URL(raw, base || undefined);
        if (url.username || url.password || url.origin === location.origin) return '';
        return ['http:', 'https:'].includes(url.protocol) ? url.href : '';
    } catch { return ''; }
}

function isMediaFile(url) {
    return /(?:\.(?:mp4|webm|mkv|mov|m4v|m3u8?)|\/master\.txt)$/i.test(new URL(url).pathname);
}

function directMediaUrl(raw) {
    const remote = remoteMediaUrl(raw);
    if (!remote.startsWith('https://')) return '';
    const host = new URL(remote).hostname.replace(/\.$/, '');
    // Provider data must not make the browser open a local or credentialed URL.
    if (!host.includes('.') || /(?:^|\.)(?:local|localhost|internal)$/.test(host) ||
            /^(?:0|10|127|169\.254|172\.(?:1[6-9]|2\d|3[01])|192\.168)\./.test(host)) return '';
    return remote;
}

function publishedMedia(url) {
    const {hostname, searchParams} = new URL(url);
    return isMediaFile(url) || (hostname === 'mycima-my.com' && searchParams.has('secure_stream'));
}

function isFileMirror(url) {
    return ['www.mp4upload.com', 'mp4upload.com', 'mp4plus.org'].includes(new URL(url).hostname) ||
        /^https:\/\/mp4plus\.(?:cyou|space)\/embed-[a-zA-Z0-9]{12}\.html$/.test(url);
}

function isStreamtapePlayer(url) {
    return /^https:\/\/streamtape\.cc\/e\/[a-zA-Z0-9_-]{8,32}\/?$/.test(url);
}

function isVidaraPlayer(url) {
    return new URL(url).hostname === 'vidara.to' ||
        /^https:\/\/(?:vidara\.so|vidaraa\.cc)\/e\/[a-zA-Z0-9]{12}\/?$/.test(url);
}

function isFaselMovie(url) {
    return /^https:\/\/www\.faselhd\.si\/movie\/[a-z0-9-]{1,160}-[1-9]\d{0,9}\/$/.test(url) ||
        /^https:\/\/www\.fasel-hd\.com\/video\/watch-[a-z0-9-]{1,220}-translated\/$/.test(url);
}

function isFaselPlayer(url) {
    return /^https:\/\/www\.faselhd\.si\/watch\/[a-z0-9-]{1,160}-[1-9]\d{0,9}\/$/.test(url) ||
        /^https:\/\/www\.faselhd\.si\/series\/[a-z0-9-]{1,160}-[1-9]\d{0,9}\/season-[1-9]\d{0,3}\/episode-[1-9]\d{0,4}\/$/.test(url);
}

function hasNativePlayer(url) {
    const {hostname, pathname} = new URL(url);
    return hostname === 'mycima-my.com' || isVidaraPlayer(url) || isFaselPlayer(url) || isStreamtapePlayer(url) ||
        (hostname === 'ok.ru' && /^\/videoembed\/\d+/.test(pathname)) ||
        (['hgcloud.to', 'streamwish.fun'].includes(hostname) && /^\/e\/[a-zA-Z0-9]{12}\/?$/.test(pathname)) ||
        (/^uqload\.(?:is|vc|bz|cx|com)$/.test(hostname) && /^\/(?:embed-|e\/)/.test(pathname));
}

function playableServers(data, pageUrl) {
    const seen = new Set();
    const entries = [
        ...(data.direct_urls || []).map(url => typeof url === 'string' ? { name: 'Direct', url } : url),
        ...(data.servers || [])
    ];
    const wecima = wecimaSites.includes(catalogueHost({url: pageUrl}));
    const priority = ({url, quality}) => {
        if (isMediaFile(url)) return quality === '480p' ? -1 : 0;
        const host = new URL(url).hostname;
        // This player publishes a browser-readable HLS playlist on Wecima.
        if (wecima && host.startsWith('uqload.') && hasNativePlayer(url)) return 0.4;
        // Prefer a native, seekable stream with prompt failover over a stalled
        // cross-origin frame. An OK embed also works without a separate resolver.
        if (wecima && /(^|\.)vidmoly\./i.test(host)) return 0.5;
        if (host.startsWith('uqload.') && hasNativePlayer(url) && new URL(url).pathname.startsWith('/embed-')) return 0.6;
        if (isFileMirror(url)) {
            if (host === 'mp4plus.cyou' || host === 'mp4plus.space') return 1.07;
            return host === 'mp4plus.org' ? 0.8 : 0.7;
        }
        if (wecima && /(^|\.)ok\.ru$/i.test(host)) return 1.5;
        if (host === 'mycima-my.com') {
            const params = new URL(url).searchParams;
            if (params.has('secure_stream')) return 0;
            return params.has('edn_player') ? 0.5 : 1;
        }
        // Start on the published HGCloud movie file when available.
        if (host === 'hgcloud.to' && hasNativePlayer(url)) return 0.9;
        if (isFaselPlayer(url)) return 1;
        if (host === 'streamwish.fun' && hasNativePlayer(url)) return 1.05;
        if (isStreamtapePlayer(url)) return 1.1;
        if (isVidaraPlayer(url)) return 1.2;
        if (wecima && host === 'upzur.com') return 1.3;
        if (/(^|\.)uqload\./i.test(host)) return 1;
        if (needsHostPage(url)) return host === 'egybestvid.com' || /(^|\.)voe\.sx$/.test(host) ? 2 : 7;
        if (/(^|\.)vidmoly\./i.test(host)) return 3;
        if (/(^|\.)(?:hgcloud|morencius|bysezoxexe)\./i.test(host)) return 6;
        if (/(^|\.)ok\.ru$/i.test(host)) return 5;
        return 4;
    };
    return entries.flatMap((entry, index) => {
        const raw = typeof entry === 'string' ? entry : entry?.embed_url || entry?.url;
        const url = remoteMediaUrl(raw, pageUrl);
        if (!url || seen.has(url)) return [];
        // This former host now redirects to a parked search domain.
        if (/(^|\.)strmup\.cc$/i.test(new URL(url).hostname)) return [];
        seen.add(url);
        const name = String(entry?.name || `Server ${index + 1}`);
        const quality = Downloads.resolution(entry?.resolution || entry?.quality) || Downloads.resolution(name);
        return [{ name, url, quality, direct: index < (data.direct_urls?.length || 0) }];
    }).sort((a,b) => priority(a) - priority(b));
}

// These hosts refuse sandboxed frames. Keep the sandbox for all embedded players
// and offer the publisher's own page if native playback is unavailable.
function needsHostPage(url) {
    const host = new URL(url).hostname;
    return host === 'egybestvid.com' ||
        /(^|\.)(?:voe\.sx|okhd\.site|film77\.xyz|vidspeeds?\.org|vidoba\.org|mp4plus\.org|anafast\.org)$/.test(host);
}

function renderPlayerFrame(id, url, title, referer, serverName = tr('Selected server','الخادم المحدد'), nativeFile = false) {
    const direct = nativeFile || prefersDirect(url);
    const src = direct ? 'about:blank' : url;
    const subText = direct
        ? tr('Preparing video…','جارٍ تجهيز الفيديو…')
        : tr('Connecting to player…','جارٍ الاتصال بالمشغّل…');
    return `<div class="embed-frame-wrap">
        <div class="embed-frame-stage">
            <div class="player-standby" aria-hidden="true">
                <div class="player-standby-ring">
                    <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg>
                </div>
                <div class="player-standby-title">${escapeHtml(serverName)}</div>
                <div class="player-standby-sub">${escapeHtml(subText)}</div>
            </div>
            <iframe id="${escapeHtml(id)}" src="${escapeHtml(src)}" title="${escapeHtml(title)}"
                sandbox="allow-scripts allow-same-origin allow-presentation"
                allow="autoplay; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="origin"></iframe>
        </div>
        <div class="player-resolve-tools">
            <button type="button" class="btn-secondary btn-sm player-resolve-btn"
                data-frame-id="${escapeHtml(id)}" data-src="${escapeHtml(url)}" data-referer="${escapeHtml(referer)}">${tr('Play direct','تشغيل مباشر')}</button>
            <button type="button" class="btn-secondary btn-sm player-download-btn">${tr('Download video','تحميل الفيديو')}</button>
            <a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"
                class="btn-secondary btn-sm player-open-link">${tr('Open host ↗','فتح المصدر ↗')}</a>
            <span class="player-resolve-status" role="status"></span>
        </div>
    </div>`;
}

function renderServerPicker(servers) {
    if (servers.length < 2) return '';
    if (servers.length > 4) {
        const options = servers.map((server, index) =>
            `<option value="${index}">${escapeHtml(server.name)}</option>`).join('');
        return `<div class="server-row server-picker">
            <label for="videoServer">Server</label>
            <select id="videoServer">${options}</select>
            <span class="server-position"></span>
        </div>`;
    }
    const buttons = servers.map((server, index) =>
        `<button type="button" class="server-btn ${index ? '' : 'active'}" aria-pressed="${!index}">${escapeHtml(server.name)}</button>`
    ).join('');
    return `<div class="server-row"><span class="server-count-label">Server</span>${buttons}</div>`;
}

function qualityPicker(parent, label, values, onChange) {
    const field = document.createElement('label');
    field.className = 'playback-picker';
    field.textContent = label;
    const select = document.createElement('select');
    for (const value of values) select.add(new Option(value || 'Unlisted', value));
    select.onchange = () => onChange(select.value);
    field.append(select);
    parent.prepend(field);
    return select;
}

// One direct source can offer several files. Keep its quality separate from
// the host choice, and remember the last edition when returning from a mirror.
function directFilePicker(wrap, servers, selected, select) {
    const files = servers.filter(server => server.direct && server.quality);
    if (files.length < 2) return null;
    const mirrors = servers.filter(server => !files.includes(server));
    const row = document.createElement('div');
    row.className = 'server-row server-editions';
    let current = files[0];
    let host;
    if (mirrors.length) {
        const label = document.createElement('label');
        label.textContent = tr('Server','الخادم');
        host = document.createElement('select');
        host.id = 'videoServer';
        host.add(new Option('Direct', ''));
        mirrors.forEach(server => host.add(new Option(server.name, servers.indexOf(server))));
        host.onchange = () => select(host.value === '' ? servers.indexOf(current) : Number(host.value));
        label.append(host);
        row.append(label);
        wrap._nextServer = () => {
            host.selectedIndex = (host.selectedIndex + 1) % host.length;
            host.onchange();
        };
    }
    const sizes = [...new Set(files.map(file => file.quality))].sort((a, b) => parseInt(b, 10) - parseInt(a, 10));
    const size = qualityPicker(row, 'Quality', sizes, value =>
        select(servers.indexOf(files.find(file => file.quality === value))));
    wrap.before(row);
    const mark = index => {
        const direct = files.includes(servers[index]);
        if (direct) current = servers[index];
        if (host) host.value = direct ? '' : String(index);
        size.value = current.quality;
        size.parentElement.hidden = !direct;
    };
    mark(selected);
    return mark;
}

function adaptiveQualities(wrap, video, Hls) {
    const hls = video._hls;
    hls.on(Hls.Events.MANIFEST_PARSED, (_event, data) => {
        if (video._tearingDown || !video.isConnected) return;
        const heights = [...new Set(data.levels.map(level => level.height).filter(Boolean))].sort((a,b) => b - a);
        if (isFaselPlayer(wrap.querySelector('.player-resolve-btn')?.dataset.src)) {
            // Keep automatic playback manageable on mobile. Larger editions
            // remain available through the manual quality picker.
            const targetHeight = matchMedia('(max-width: 700px)').matches || navigator.connection?.saveData ? 720 : 1080;
            const cap = data.levels.findIndex(level => level.height === targetHeight);
            if (cap >= 0) hls.autoLevelCapping = cap;
        }
        if (!wrap._selectedHeight && heights.includes(480) && heights.length > 1) wrap._selectedHeight = 480;
        const selected = data.levels.findIndex(level => level.height === wrap._selectedHeight);
        if (wrap._selectedHeight > 0 && selected >= 0) hls.loadLevel = selected;
        else wrap._selectedHeight = 0;
        if (heights.length < 2) return;
        const tools = wrap.querySelector('.player-resolve-tools');
        tools.querySelector('.playback-picker')?.remove();
        const picker = qualityPicker(tools, tr('Playback quality','جودة التشغيل'), [tr('Auto','تلقائي'), ...heights.map(n => n + 'p')], value => {
            wrap._selectedHeight = parseInt(value, 10) || 0;
            hls.nextLevel = wrap._selectedHeight ? hls.levels.findIndex(level => level.height === wrap._selectedHeight) : -1;
        });
        if (wrap._selectedHeight) picker.value = wrap._selectedHeight + 'p';
        video._controls?.setQuality([...picker.options], picker.value, value => {
            picker.value = value;
            picker.onchange();
        });
    });
}

function renderWatchPanel(source, item, data) {
    const pageUrl = remoteMediaUrl(item.url);
    const published = playableServers(data, pageUrl);
    // Some editions redirect to a removed file. Start the preferred file
    // immediately and use the download panel's checks for other resolutions.
    const checkEditions = source === 'sahid4u' && published.filter(s => s.direct).length > 1;
    let servers = checkEditions ? published.filter((s, i) => !s.direct || i === 0) : published;
    if (source === 'faselhd') servers.sort((a, b) => Number(prefersDirect(b.url)) - Number(prefersDirect(a.url)));
    const frameId = source + 'Frame';
    dom.mainModal.classList.add('modal-wide');
    if (dom.modalExpandBtn) dom.modalExpandBtn.style.display = 'inline-flex';
    dom.modalTitle.textContent = data.metadata?.name || data.title || item.name;
    const player = servers.length
        ? renderPlayerFrame(frameId, servers[0].url, item.name, pageUrl, servers[0].name, !!data.filePath)
        : '<p class="player-notice">No player was available for this title.</p>';
    const site = catalogueHost(item);
    const open = pageUrl ? `<a href="${escapeHtml(pageUrl)}" class="btn-secondary btn-open-page"
        target="_blank" rel="noopener noreferrer">Open ${escapeHtml(site || 'original page')} ↗</a>` : '';
    dom.modalList.innerHTML = `<div class="watch-container">
        ${player}${open}
    </div>`;
    const playlist = state.activeItem?.playlist;
    if (playlist) {
        renderEpisodeNavigation(playlist.episodes, playlist.index, index => playlist.openAt(index, data.quality),
            playlist.pagination);
    }
    if (!servers.length) {
        Downloads.attachPanel(source, item, false);
        dom.modalList.querySelector('.player-notice').after(otherSourcesButton(item));
        return;
    }
    const wrap = dom.modalList.querySelector('.embed-frame-wrap');
    wrap._autoAdvance = ['faselhd', 'sahid4u'].includes(source);
    if (!data.filePath) wrap._titleDownload = Downloads.titlePath(source, item, servers[0]);
    const alternatives = document.createElement('div');
    alternatives.className = 'player-alternatives';
    const others = otherSourcesButton(state.activeItem || item);
    others.className = 'btn-secondary btn-sm';
    if (open) alternatives.append(dom.modalList.querySelector('.btn-open-page'));
    alternatives.append(others);
    dom.modalList.querySelector('.watch-container').append(alternatives);
    const play = wrap.querySelector('.player-resolve-btn');
    const download = wrap.querySelector('.player-download-btn');
    let selected = 0;
    const pendingRelays = new Map();
    const unavailable = new Set();
    const resetAttempts = () => {
        pendingRelays.clear();
        unavailable.clear();
        wrap._mirrorDeadline = 0;
    };
    const openedAt = performance.now();
    const select = (index, automatic = false) => {
        const server = servers[index];
        if (!server || (index === selected && wrap.querySelector('video.player-direct-video'))) return;
        if (!automatic) resetAttempts();
        selected = index;
        wrap._titleDownload = Downloads.titlePath(source, item, server);
        markSelection();
        const fallback = pendingRelays.get(server);
        pendingRelays.delete(server);
        switchPlayerServer(wrap, server, automatic, fallback);
    };
    let markSelection = () => {};
    const bindPicker = () => {
        if (servers.length < 2) return;
        dom.modalList.querySelector('.server-row')?.remove();
        wrap.querySelector('.next-server')?.remove();
        if (source === 'sahid4u') {
            const mark = directFilePicker(wrap, servers, selected, select);
            if (mark) {
                markSelection = () => mark(selected);
                return;
            }
        }
        wrap.insertAdjacentHTML('beforebegin', renderServerPicker(servers));
        const row = wrap.previousElementSibling;
        const picker = row.querySelector('select');
        const position = row.querySelector('.server-position');
        const buttons = row.querySelectorAll('.server-btn');
        const qualities = [...new Set(servers.map(server => server.quality))]
            .sort((a, b) => (parseInt(b, 10) || 0) - (parseInt(a, 10) || 0));
        const edition = qualities.filter(Boolean).length > 1 && qualityPicker(row, tr('Server quality','جودة الخادم'), qualities,
            value => select(servers.findIndex(server => server.quality === value)));
        markSelection = () => {
            const index = selected;
            if (edition) edition.value = servers[index].quality;
            if (picker) {
                picker.selectedIndex = index;
                position.textContent = `${index + 1} of ${servers.length}`;
            }
            buttons.forEach((button, i) => {
                button.classList.toggle('active', i === index);
                button.setAttribute('aria-pressed', String(i === index));
            });
        };
        markSelection();
        if (picker) picker.onchange = () => select(picker.selectedIndex);
        buttons.forEach((button, i) => { button.onclick = () => select(i); });
        wrap._nextServer = () => select((selected + 1) % servers.length);
        const next = document.createElement('button');
        next.className = 'btn-secondary btn-sm next-server';
        next.textContent = tr('Next server','الخادم التالي');
        next.onclick = wrap._nextServer;
        if (picker) row.append(next);
        else wrap.querySelector('.player-resolve-tools').prepend(next);
    };
    bindPicker();
    const addEditions = files => {
        if (!wrap.isConnected) return;
        const active = servers[selected];
        const checked = published.filter(server => !server.direct || server === published[0] ||
            files.some(file => file.quality === server.quality &&
                new URL(file.url, location.origin).searchParams.get('host') === new URL(server.url).hostname));
        if (checked.length === servers.length) return;
        servers = checked;
        selected = servers.indexOf(active);
        bindPicker();
    };
    if (source !== 'akwam') Downloads.attachPanel(source, item, true, checkEditions ? addEditions : null);
    wrap.addEventListener('playing', resetAttempts, true);
    // Try the same edition on other listed players before sending video
    // through the app. Give alternate lookups a shared startup budget.
    wrap._tryDirectMirror = retry => {
        const current = servers[selected];
        if (wrap._filePath || wrap._selectedHeight || (!retry && !pendingRelays.size)) return false;
        // Publishers can interleave 720p and 480p mirrors. Search the rest of
        // this edition without changing the order in the server picker.
        const next = performance.now() - openedAt < 9000 ? servers.findIndex((server, i) =>
            i > selected && server.quality === current.quality && !pendingRelays.has(server) &&
            !unavailable.has(server) && prefersDirect(server.url) && directMediaUrl(server.url)) : -1;
        if (next < 0 && !pendingRelays.size) return false;
        if (retry) pendingRelays.set(current, retry);
        else unavailable.add(current);
        wrap._mirrorDeadline = next >= 0 ? openedAt + 9000 : 0;
        select(next >= 0 ? next : servers.indexOf(pendingRelays.keys().next().value), true);
        return true;
    };
    // A failed player can only advance to another server from this listing.
    wrap._tryNextServer = () => {
        let next = selected + 1;
        while (unavailable.has(servers[next])) next++;
        if (!servers[next]) return false;
        select(next, wrap._autoAdvance || pendingRelays.has(servers[next]));
        return true;
    };
    if (source === 'faselhd' && (item.type || data.type) === 'movie') {
        // After a seek, a movie CDN can reject the old playlist even when
        // the player itself is still live. Reopen it once at the same time.
        let refreshedAt = 0;
        wrap._refreshMovie = () => {
            if (!wrap.isConnected) return false;
            const now = Date.now();
            if (now - refreshedAt < 60000) {
                if (servers[selected + 1] && prefersDirect(servers[selected + 1].url)) {
                    return wrap._tryNextServer();
                }
                return false;
            }
            refreshedAt = now;
            switchPlayerServer(wrap, servers[selected], true);
            return true;
        };
    }
    play.onclick = () => window.vortexResolvePlayerStream(play);
    download.onclick = () => data.filePath
        ? requestVideoDownload(data.filePath, wrap.querySelector('.player-resolve-status'), wrap)
        : window.vortexResolvePlayerStream(play, true);
    if (data.filePath) wrap._filePath = data.filePath;
    if (data.resumeAt > 0) wrap._resumeAt = data.resumeAt;
    if (data.startupFallback) {
        // A host can keep reporting progress without delivering a single frame.
        // This deadline covers both resolving the stream and decoding the start.
        wrap._startupFallback = data.startupFallback;
        wrap._startupTimer = setTimeout(() => fallbackBeforePlayback(wrap), 12000);
    }
    if (data.filePath || prefersDirect(servers[0].url)) window.vortexResolvePlayerStream(play, false, true);
}

function clearStartupFallback(wrap) {
    clearTimeout(wrap._startupTimer);
    wrap._startupFallback = null;
}

function fallbackBeforePlayback(wrap) {
    if (!wrap.isConnected || !wrap._startupFallback) return false;
    const fallback = wrap._startupFallback;
    clearStartupFallback(wrap);
    fallback();
    return true;
}

function prefersDirect(url) {
    return isMediaFile(url) || isFileMirror(url) || needsHostPage(url) || hasNativePlayer(url) ||
        /(^|\.)vidmoly\.\w+$/i.test(new URL(url).hostname);
}

function teardownPlayerVideo(video) {
    if (!video) return;
    video._tearingDown = true;
    video._controls?.destroy();
    video._controls = null;
    clearTimeout(video._playbackTimer);
    clearTimeout(video._slowTimer);
    clearTimeout(video._reconnectTimer);
    video._playbackTimer = null;
    if (video._hls) {
        try { video._hls.destroy(); } catch (_) { /* Best-effort player cleanup. */ }
        video._hls = null;
    }
    try { video.pause(); } catch (_) { /* Detached media can reject pause. */ }
    video.removeAttribute('src');
    video.querySelectorAll('source').forEach(source => source.removeAttribute('src'));
    // Cancel an in-flight media range immediately when the dialog changes.
    video.load();
}

function teardownPlayerContent(root = dom.mainModal) {
    SeriesGuide.cancel();
    if (state.openResult) delete state.openResult.refresh;
    if (!root) return;
    clearArtwork(root);
    Downloads.cancel();
    movieLookup?.abort();
    root.querySelectorAll('a[download][href^="blob:"]').forEach(link => URL.revokeObjectURL(link.href));
    root.querySelectorAll('.embed-frame-wrap').forEach(wrap => {
        clearStartupFallback(wrap);
        if (wrap._resolveController) wrap._resolveController.abort();
        wrap._resolveController = null;
        wrap._downloadController?.abort();
        wrap._downloadController = null;
    });
    root.querySelectorAll('video').forEach(teardownPlayerVideo);
    root.querySelectorAll('iframe').forEach(frame => { frame.src = 'about:blank'; });
}

function switchPlayerServer(wrap, {name, url}, automatic = false, fallback = null) {
    // Servers were validated and deduplicated by playableServers.
    clearStartupFallback(wrap);
    const frame = wrap.querySelector('iframe');
    const video = wrap.querySelector('video.player-direct-video');
    if (video && video.currentTime > 0 && !video.ended) wrap._resumeAt = video.currentTime;
    wrap._selectedHeight = 0;
    wrap.querySelector('.playback-picker')?.remove();
    teardownPlayerVideo(video);
    video?.remove();
    wrap._resolveController?.abort();
    wrap._resolveController = null;
    wrap._downloadController?.abort();
    wrap._downloadController = null;
    wrap._cachedMedia = null;
    wrap._downloadFrame = null;

    // Replacing the frame immediately stops the old picture and sound, even
    // if the next host takes a long time to start loading.
    const replacement = frame.cloneNode(false);
    const direct = prefersDirect(url);
    replacement.style.display = '';
    replacement.src = direct ? 'about:blank' : url;
    frame.replaceWith(replacement);
    wrap.querySelector('.host-recovery')?.remove();
    wrap.querySelector('.player-standby').hidden = false;
    wrap.querySelector('.player-standby-title').textContent = name;
    wrap.querySelector('.player-standby-sub').textContent = direct
        ? tr('Preparing video…','جارٍ تجهيز الفيديو…') : tr('Connecting to player…','جارٍ الاتصال بالمشغّل…');
    const open = wrap.querySelector('.player-open-link');
    open.hidden = false;
    open.href = url;
    wrap.querySelector('.player-resolve-status').textContent = '';
    wrap.querySelector('.player-download-btn').disabled = false;
    const play = wrap.querySelector('.player-resolve-btn');
    play.dataset.src = url;
    play.disabled = false;
    play.hidden = false;
    play.textContent = tr('Play direct','تشغيل مباشر');
    if (prefersDirect(url)) window.vortexResolvePlayerStream(play, false, automatic, fallback);
}

let hlsLibraryPromise = null;

function loadHlsLibrary() {
    if (window.Hls) return Promise.resolve(window.Hls);
    if (hlsLibraryPromise) return hlsLibraryPromise;
    hlsLibraryPromise = new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = '/static/hls-1.6.13.min.js';
        script.async = true;
        const timeout = setTimeout(() => {
            script.remove();
            reject(new Error('HLS playback support timed out'));
        }, 10000);
        script.onload = () => {
            clearTimeout(timeout);
            window.Hls ? resolve(window.Hls) : reject(new Error('HLS library unavailable'));
        };
        script.onerror = () => {
            clearTimeout(timeout);
            reject(new Error('Could not load HLS playback support'));
        };
        document.head.appendChild(script);
    }).catch(error => {
        hlsLibraryPromise = null;
        throw error;
    });
    return hlsLibraryPromise;
}

// Let the browser stream the attachment to disk. A failed API request loads
// JSON in a same-origin frame so the player can display the error in place.
async function requestVideoDownload(path, status, wrap, title = dom.modalTitle.textContent.trim()) {
    const url = Downloads.fileLink(path, title, wrap._selectedHeight);
    if (new URL(url).pathname === '/api/akwam-stream') {
        status.textContent = tr('Preparing download…','جارٍ تجهيز التحميل…');
        await Promise.race([Downloads.prepareAkwam(), new Promise(resolve => setTimeout(resolve, 1800))]);
    }
    const target = document.createElement('iframe');
    target.hidden = true;
    target.title = tr('Video download','تحميل الفيديو');
    target.setAttribute('sandbox', 'allow-same-origin allow-downloads');
    target.onload = () => {
        if (!target.contentDocument || target.contentWindow.location.href === 'about:blank') return;
        if (wrap._downloadFrame === target) {
            let message = tr('Download failed. Try another server.','فشل التحميل. جرّب خادم تاني.');
            try {
                const data = JSON.parse(target.contentDocument.body.innerText);
                if (typeof data.detail === 'string') message = data.detail;
            } catch { /* Keep the fallback for a non-JSON server error. */ }
            wrap._cachedMedia = null;
            // A video may outlive its serverless playback session. Refresh the
            // title once on the worker that actually handles this download.
            if (wrap.isConnected && wrap._titleDownload && /^\/api\/download\/[\w-]+$/.test(new URL(url).pathname)
                    && /link expired/i.test(message)) {
                requestVideoDownload(wrap._titleDownload, status, wrap, title);
            } else status.textContent = message;
        }
        target.remove();
    };
    wrap._downloadFrame = target;
    target.src = url;
    document.body.append(target);
    status.textContent = tr('Download requested. Check your browser’s downloads.','تم طلب التحميل. راجع التنزيلات في المتصفح.');
    setTimeout(() => target.remove(), 120000);
}

// Reuse playlists already read by the resolver instead of fetching them again.
function faselPlaylistLoader(Hls, playlists) {
    return class extends Hls.DefaultConfig.loader {
        load(context, config, callbacks) {
            const url = new URL(context.url, location.href);
            const data = url.origin === location.origin && playlists[url.pathname + url.search];
            if (typeof data !== 'string' || !data.startsWith('#EXTM3U')) {
                return super.load(context, config, callbacks);
            }
            this.context = context;
            const stats = this.stats;
            stats.loading.start = performance.now();
            queueMicrotask(() => {
                if (stats.aborted || !this.context) return;
                stats.loading.first = stats.loading.end = performance.now();
                stats.loaded = stats.total = data.length;
                callbacks.onSuccess({url: context.url, data, code: 200}, stats, context, null);
            });
        }
    };
}

// A playlist can require the server while the large fragments live on an
// accessible CDN. Try the original fragment once per request. A failed host
// stays on the relay for this player only, without sending our session or ref.
function directFragmentLoader(Hls, setDelivery) {
    const blocked = new Set();
    const Loader = Hls.DefaultConfig.loader;
    return class extends Loader {
        constructor(options) {
            super(options);
            this.options = options;
        }
        load(context, config, callbacks) {
            const url = new URL(context.url, location.href);
            const direct = url.origin === location.origin &&
                ['/api/hls-seg', '/api/media-proxy'].includes(url.pathname) &&
                directMediaUrl(url.searchParams.get('url'));
            const host = direct && new URL(direct).origin;
            if (!host || blocked.has(host)) return super.load(context, config, callbacks);

            this.context = context;
            const cdn = this.cdn = new Loader(this.options);
            // hls.js retains the original stats object for adaptive bitrate.
            const fresh = cdn.stats;
            cdn.stats = this.stats;
            const relay = () => {
                if (this.cdn !== cdn) return;
                this.cdn = null;
                cdn.destroy();
                blocked.add(host);
                setDelivery('fallback');
                Object.assign(this.stats, fresh);
                super.load(context, config, callbacks);
            };
            const loadPolicy = {...config.loadPolicy, maxTimeToFirstByteMs: 5000,
                errorRetry: null, timeoutRetry: null};
            cdn.load({...context, url:direct, headers:{}}, {...config, loadPolicy}, {
                onAbort: callbacks.onAbort, onTimeout: relay, onError: relay,
                onSuccess: (response, stats, _, xhr) => {
                    if (this.cdn !== cdn) return;
                    if (!response.data.byteLength || /^text\/html/i.test(xhr.getResponseHeader('Content-Type')) ||
                            (context.rangeEnd && response.data.byteLength !== context.rangeEnd - context.rangeStart)) {
                        return relay();
                    }
                    setDelivery('hybrid');
                    callbacks.onProgress?.(stats, context, response.data, xhr);
                    callbacks.onSuccess(response, stats, context, xhr);
                }
            });
        }
        abort() {
            if (this.cdn) this.cdn.abort();
            else super.abort();
        }
        destroy() {
            this.cdn?.destroy();
            this.cdn = null;
            super.destroy();
        }
    };
}

async function resolvePlayerMedia(wrap, embedUrl, referer, controller, downloadOnly, fallback) {
    if (fallback?.media.proxy_url) return fallback.media;
    if (wrap._filePath) {
        const path = wrap._filePath;
        const media = {proxy_url: path, download_url: path, ext: 'mp4'};
        if (!downloadOnly && !fallback) {
            // The selected page may list multiple qualities. Ask only for this
            // edition's URL and keep the original range endpoint for recovery.
            try {
                const response = await fetch(path.replace('/api/akwam-stream?', '/api/akwam-resolve-stream?'),
                    {signal: controller.signal, cache:'no-store'});
                if (response.ok) media.url = (await response.json()).url;
            } catch { /* The relay can open a fresh provider session. */ }
        }
        return media;
    }
    if (!downloadOnly && !fallback && publishedMedia(embedUrl) && directMediaUrl(embedUrl)) {
        // Do not start a resolver, a HEAD probe or a download just to play a
        // published URL. Native file playback works even without fetch CORS.
        return {url:embedUrl};
    }
    const cached = wrap._cachedMedia;
    if (cached?.source === embedUrl && Date.now() - cached.at < 60000) return cached.data;
    const request = {url: embedUrl, referer: referer || null};
    if (!downloadOnly && !fallback && (isFaselPlayer(embedUrl) || isStreamtapePlayer(embedUrl))) {
        request.direct_first = true;
    }
    const response = await fetch('/api/resolve-embed', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
        signal: controller.signal
    });
    const data = await response.json();
    if (!response.ok || !(data.proxy_url || data.url)) {
        throw new Error(response.status === 504 ? 'Host timed out' : 'No video returned by this host');
    }
    if (!controller.signal.aborted) {
        wrap._cachedMedia = { source: embedUrl, at: Date.now(), data };
    }
    return data;
}

window.vortexResolvePlayerStream = async function(button, downloadOnly = false, initial = false, fallback = null) {
    const embedUrl = safeRemoteUrl(button.dataset.src);
    const referer = safeRemoteUrl(button.dataset.referer);
    const frameId = button.dataset.frameId;
    const frame = document.getElementById(frameId);
    const wrap = frame?.closest('.embed-frame-wrap');
    const status = wrap?.querySelector('.player-resolve-status');
    if (!embedUrl || !frame || !wrap) return;

    const slot = downloadOnly ? '_downloadController' : '_resolveController';
    wrap[slot]?.abort();
    const controller = new AbortController();
    wrap[slot] = controller;
    if (!downloadOnly) button.disabled = true;
    const download = wrap.querySelector('.player-download-btn');
    download.disabled = true;
    if (!downloadOnly) {
        wrap.querySelector('.host-recovery')?.remove();
        wrap.querySelector('.player-standby').hidden = false;
        wrap.querySelector('.player-open-link').hidden = false;
    }
    status.textContent = downloadOnly ? tr('Preparing download…','جارٍ تجهيز التحميل…') :
        fallback ? tr('Switching to server fallback…','جارٍ تجربة الخادم البديل…') : tr('Connecting to the player…','جارٍ الاتصال بالمشغّل…');
    let cleanupDirect = null;
    let started = false;
    const recover = message => {
        if (wrap._resolveController && wrap._resolveController !== controller) return;
        if (!wrap.isConnected || button.dataset.src !== embedUrl) return;
        wrap._cachedMedia = null;
        if (initial && !started && fallbackBeforePlayback(wrap)) return;
        if (initial && !started && !fallback && wrap._tryDirectMirror?.(null)) return;
        if (needsHostPage(embedUrl) && !isMediaFile(embedUrl)) {
            if (initial && !started && wrap._autoAdvance && wrap._tryNextServer?.()) return;
            frame.src = 'about:blank';
            button.hidden = false;
            button.textContent = tr('Retry playback','إعادة محاولة التشغيل');
            status.textContent = '';
            wrap.querySelector('.player-standby').hidden = true;
            const recovery = document.createElement('div');
            recovery.className = 'host-recovery';
            const note = document.createElement('p');
            note.setAttribute('role', 'status');
            const domain = new URL(embedUrl).hostname;
            const host = domain === 'egybestvid.com' ? 'EgyBestVid' : /(^|\.)voe\.sx$/.test(domain) ? 'Voe' : domain;
            note.textContent = host + tr(' couldn’t play this video here.',' تعذّر عليه تشغيل الفيديو هنا.');
            const open = wrap.querySelector('.player-open-link');
            const link = open.cloneNode(false);
            open.hidden = true;
            link.className = 'btn-primary';
            link.textContent = tr('Open ','فتح ') + host + ' ↗';
            recovery.append(note, link);
            if (wrap._nextServer) {
                const retry = document.createElement('button');
                retry.className = 'btn-secondary';
                retry.textContent = tr('Try next server','تجربة الخادم التالي');
                retry.onclick = wrap._nextServer;
                recovery.append(retry);
            }
            frame.after(recovery);
            return;
        }
        // Only the initial automatic selection may change servers. Never interrupt
        // a stream that has started, a download or a user's explicit selection.
        if (initial && !started && wrap._tryNextServer?.()) return;
        button.hidden = false;
        button.textContent = tr('Retry direct','إعادة التشغيل المباشر');
        const lower = wrap.querySelector('.lower-quality');
        if (lower) lower.hidden = false;
        if (!wrap._filePath && !isMediaFile(embedUrl) && !isFaselPlayer(embedUrl)) {
            frame.style.display = '';
            if (frame.getAttribute('src') === 'about:blank') frame.src = embedUrl;
            status.textContent = tr('Using the host player. Press play in the video.','اضغط على تشغيل في مشغّل المصدر.');
            return;
        }
        const sub = wrap.querySelector('.player-standby-sub');
        if (sub) sub.textContent = tr('Try another server or quality.','جرّب خادم أو جودة تانية.');
        status.textContent = message;
    };
    const quickFallback = initial && (wrap._autoAdvance || wrap._nextServer) && (hasNativePlayer(embedUrl) ||
        (wrap._autoAdvance && needsHostPage(embedUrl)) || /(^|\.)vidmoly\./i.test(new URL(embedUrl).hostname));
    const faselPlayer = isFaselPlayer(embedUrl);
    if (faselPlayer && !downloadOnly && !fallback) status.textContent = tr('Checking the FaselHD stream…','جارٍ فحص الفيديو على FaselHD…');
    const browserPlayer = faselPlayer || isStreamtapePlayer(embedUrl);
    const mirrorTime = initial && !fallback && wrap._mirrorDeadline ? Math.max(1, wrap._mirrorDeadline - performance.now()) : 0;
    const resolveTimeout = browserPlayer ? 28000 : wrap._filePath || quickFallback ? 9000 : 35000;
    const timeout = setTimeout(() => controller.abort(), mirrorTime || resolveTimeout);
    try {
        const data = await resolvePlayerMedia(wrap, embedUrl, referer, controller, downloadOnly, fallback);
        if (wrap[slot] !== controller || button.dataset.src !== embedUrl || !wrap.isConnected) return;
        if (downloadOnly) {
            await requestVideoDownload(data.download_url, status, wrap);
            return;
        }

        const direct = !fallback && directMediaUrl(data.direct_url || data.url);
        const playbackUrl = direct || data.proxy_url;
        if (!playbackUrl || (!direct && new URL(playbackUrl, location.href).origin !== location.origin)) {
            throw new Error('No playable source');
        }
        const isHls = data.ext === 'm3u8' || /(?:\.m3u8?|\/master\.txt|\/hls-proxy)$/i.test(
            new URL(playbackUrl, location.href).pathname);
        if (initial && !direct && !fallback && wrap._tryDirectMirror?.({
            media:data, position:wrap._resumeAt || 0, rate:1, volume:1, muted:false, tryFragments:isHls
        })) return;
        const oldVideo = wrap.querySelector('video.player-direct-video');
        if (oldVideo) {
            teardownPlayerVideo(oldVideo);
            oldVideo.remove();
        }

        const video = document.createElement('video');
        video.className = 'player-direct-video';
        video.dataset.delivery = direct ? 'direct' : 'fallback';
        video.controls = true;
        video.autoplay = !fallback?.paused;
        video.playsInline = true;
        if (fallback) {
            video.defaultPlaybackRate = video.playbackRate = fallback.rate;
            if (video.volume !== fallback.volume) video.volume = fallback.volume;
            video.defaultMuted = fallback.muted;
            video.muted = fallback.muted;
        }
        video.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;background:var(--video-bg);object-fit:contain;';
        frame.style.display = 'none';
        frame.src = 'about:blank';
        frame.insertAdjacentElement('afterend', video);
        if (typeof PlayerControls !== 'undefined') {
            PlayerControls.attach(video, {title:dom.modalTitle.textContent});
        }

        let resumeAt = fallback?.position ?? wrap._resumeAt ?? 0;
        let position = resumeAt;
        let paused = !!fallback?.paused;
        let rate = video.playbackRate;
        let fragmentRequested = false;
        const rememberPosition = () => {
            if (!video._tearingDown && !video.ended && video.currentTime > 0) position = video.currentTime;
        };
        video.addEventListener('timeupdate', rememberPosition);
        video.addEventListener('seeking', rememberPosition);
        video.addEventListener('ratechange', () => {
            // An emptied media element resets its speed before reporting the
            // error. Preserve a viewer's selection for this file and its retry.
            if (video.readyState) rate = video.playbackRate;
        });
        video.addEventListener('pause', () => {
            if (started && !video.error && !video.ended && video.readyState) {
                paused = true;
                video.autoplay = false;
            }
        });
        const fail = message => {
            if (video._tearingDown || !video.isConnected || button.dataset.src !== embedUrl) return;
            rememberPosition();
            const retry = {media:data, position, paused, rate, tryFragments:isHls && !fragmentRequested,
                volume:video.volume, muted:video.muted};
            wrap.querySelector('.playback-picker')?.remove();
            teardownPlayerVideo(video);
            video.remove();
            if (direct) {
                // One way only. Close every direct request before opening the
                // same edition through the app. Never race both video streams.
                if (initial && !started && wrap._tryDirectMirror?.(retry)) return;
                return window.vortexResolvePlayerStream(button, false, initial && !started, retry);
            }
            wrap._selectedHeight = 0;
            recover(message);
        };
        cleanupDirect = fail;
        button.hidden = true;
        const art = state.activeItem && featuredMatch(state.activeItem)?.backdrop;
        if (art) video.poster = art;
        const delivery = () => ({direct:'Direct stream', hybrid:'Direct video · Server playlist',
            fallback:'Server fallback'})[video.dataset.delivery];
        const setDelivery = mode => {
            if (video._tearingDown || video.dataset.delivery === mode) return;
            video.dataset.delivery = mode;
            if (started) status.textContent = delivery();
        };
        status.textContent = direct ? tr('Connecting directly…','جارٍ الاتصال المباشر…') : tr('Starting server fallback…','جارٍ الاتصال بخادم بديل…');
        // A long MP4 can still be fetching its index at this point. Offer the
        // smaller edition without interrupting a quality the viewer chose.
        const suggestLowerQuality = () => {
            const lower = wrap.querySelector('.lower-quality');
            if (!lower?.hidden || video._slowTimer) return;
            video._slowTimer = setTimeout(() => {
                if (!video._tearingDown && video.readyState < 3) lower.hidden = false;
                video._slowTimer = null;
            }, 8000);
        };
        const clearSuggestionTimer = () => {
            clearTimeout(video._slowTimer);
            video._slowTimer = null;
        };
        suggestLowerQuality();
        // Large MP4 indexes can take several requests to load on a slow connection.
        // Keep the timeout for a stalled connection, not a steadily arriving file.
        let start = performance.now();
        let reconnected = false;
        // A dropped MP4 range can end the media element even though the file
        // is still available. Refresh the same edition once, including on seek.
        const reconnect = message => {
            if (video._tearingDown || video._reconnectTimer) return;
            if (!video.error && video.paused && started) return;
            if (direct || !wrap._filePath || reconnected || video.error?.code === 3 || video.error?.code === 1) {
                return fail(message);
            }
            const entries = performance.getEntriesByName?.(video.currentSrc || video.src) || [];
            const code = entries[entries.length - 1]?.responseStatus;
            if (code >= 400 && code < 500) return fail(message);
            clearTimeout(video._playbackTimer);
            reconnected = true;
            resumeAt = video.currentTime || position;
            status.textContent = tr('Reconnecting to Akwam…','جارٍ إعادة الاتصال بأكوام…');
            video._reconnectTimer = setTimeout(() => {
                video._reconnectTimer = null;
                if (video._tearingDown || !video.isConnected) return;
                start = performance.now();
                video.autoplay = !paused;
                video.defaultPlaybackRate = rate;
                video.load();
                checkProgress();
            }, 700);
        };
        const checkProgress = () => {
            if (video._tearingDown || video._reconnectTimer || video.readyState >= 3) return;
            clearTimeout(video._playbackTimer);
            const remaining = mirrorTime && !started ? Math.max(1, wrap._mirrorDeadline - performance.now()) : 0;
            video._playbackTimer = setTimeout(() => reconnect('Playback timed out'), remaining || (direct ? 9000 : 30000));
            if (performance.now() - start > 8000) status.textContent = tr('Buffering video…','جارٍ تحميل الفيديو…');
        };
        video.addEventListener('progress', checkProgress);
        checkProgress();

        video.addEventListener('loadedmetadata', () => {
            // WebKit can reset the initial mute setting when attaching a source.
            if (fallback?.muted && !video._tearingDown) video.muted = true;
            if (!video._tearingDown && !video.seeking && video.currentTime < 0.25 &&
                    resumeAt > 0 && resumeAt < video.duration) {
                video.currentTime = resumeAt;
                resumeAt = 0;
            }
        });
        video.addEventListener('playing', () => {
            if (video._tearingDown) return;
            clearTimeout(video._reconnectTimer);
            video._reconnectTimer = null;
            clearStartupFallback(wrap);
            started = true;
            paused = false;
            clearSuggestionTimer();
            clearTimeout(video._playbackTimer);
            status.textContent = delivery();
        });
        video.addEventListener('waiting', () => {
            if (started && !video._tearingDown) {
                status.textContent = tr('Buffering video…','جارٍ تحميل الفيديو…');
                suggestLowerQuality();
                if ((direct || wrap._filePath) && !video.paused) checkProgress();
            }
        });
        video.addEventListener('canplay', () => {
            if (video._tearingDown) return;
            clearStartupFallback(wrap);
            clearSuggestionTimer();
            clearTimeout(video._playbackTimer);
            status.textContent = delivery();
            if (paused || !video.paused) return;
            video.play().catch(() => {
                if (!video._tearingDown) status.textContent = tr('Press play to start.','اضغط على تشغيل للبدء.');
            });
        }, { once: true });
        video.addEventListener('error', () => reconnect('Playback failed'));

        // Desktop Chromium reports "maybe" for HLS even on builds that cannot
        // load these playlists natively. Prefer hls.js when MSE is available.
        const mse = window.MediaSource?.isTypeSupported('video/mp4; codecs="avc1.42E01E"');
        if (isHls && (mse || !video.canPlayType('application/vnd.apple.mpegurl'))) {
            const Hls = await loadHlsLibrary();
            if (wrap[slot] !== controller || video._tearingDown || !video.isConnected) return;
            if (!Hls.isSupported()) throw new Error('HLS is not supported in this browser');
            const options = {enableWorker: true};
            if (resumeAt > 0) options.startPosition = resumeAt;
            // Keep the relay's read-ahead short if a viewer pauses or leaves.
            if (!direct) Object.assign(options, {maxBufferLength: 15, maxMaxBufferLength: 30});
            if (fallback?.tryFragments) options.fLoader = directFragmentLoader(Hls, setDelivery);
            if (faselPlayer) {
                if (!direct && data.playlists) options.pLoader = faselPlaylistLoader(Hls, data.playlists);
                options.lowLatencyMode = false;
            }
            if (direct) {
                // A URL inside a remote playlist is also provider input.
                options.xhrSetup = (_xhr, url) => {
                    if (!directMediaUrl(url)) throw new Error('Invalid HLS resource');
                };
                // Don't spend the library's full retry budget on a URL the
                // browser cannot read. The relay keeps the normal retry policy.
                for (const policy of ['manifestLoadPolicy', 'playlistLoadPolicy', 'fragLoadPolicy', 'keyLoadPolicy']) {
                    const defaults = Hls.DefaultConfig[policy].default;
                    options[policy] = {default: {...defaults, maxTimeToFirstByteMs: 7000,
                        timeoutRetry: null, errorRetry: null}};
                }
            } else if (faselPlayer) {
                // A new worker may have to load the player before serving a playlist.
                for (const policy of ['manifestLoadPolicy', 'playlistLoadPolicy']) {
                    const defaults = Hls.DefaultConfig[policy].default;
                    options[policy] = {default: {...defaults, maxTimeToFirstByteMs: 30000,
                        maxLoadTimeMs: Math.max(45000, defaults.maxLoadTimeMs)}};
                }
            }
            const hls = new Hls(options);
            video._hls = hls;
            hls.on(Hls.Events.FRAG_LOADING, () => { fragmentRequested = true; });
            adaptiveQualities(wrap, video, Hls);
            hls.on(Hls.Events.ERROR, (_event, detail) => {
                if (!direct && started && !video._tearingDown && [401, 403, 410].includes(detail.response?.code) &&
                        wrap._refreshMovie?.()) return;
                if (detail.fatal) fail('HLS playback failed');
            });
            hls.loadSource(playbackUrl);
            hls.attachMedia(video);
        } else {
            video.src = playbackUrl;
        }
    } catch (error) {
        if (wrap[slot] !== controller) return;
        const message = error.name === 'AbortError' ? 'Host resolution timed out' : (error.message || 'Direct playback failed');
        if (downloadOnly) status.textContent = tr('Download unavailable. Check the other file options.','التحميل مش متاح. جرّب ملف تاني.');
        else if (cleanupDirect) cleanupDirect(message);
        else recover(message);
    } finally {
        clearTimeout(timeout);
        if (wrap[slot] === controller) {
            wrap[slot] = null;
            if (!downloadOnly) button.disabled = false;
            download.disabled = !!(wrap._resolveController || wrap._downloadController);
        }
    }
};

const offlineFeatures = [
    [167, ['Sci-Fi', 'Adventure'], ['خيال علمي','مغامرة'],
        'Paul Atreides joins Chani and the Fremen to take back Arrakis. To save the people he loves, he must face the future he fears.',
        'يتّحد بول أتريدس مع تشاني وشعب الفريمن لاستعادة أراكيس. ولإنقاذ من يحب، عليه أن يواجه المستقبل الذي يخشاه.'],
    [177, ['Crime', 'Thriller'], ['جريمة','إثارة'],
        'A trail of riddles takes Batman deep into Gotham’s criminal underworld and leads him back to his own family.',
        'تقود سلسلة من الألغاز باتمان إلى أعماق عالم الجريمة في غوثام، حيث يكتشف أسرارًا تتعلق بعائلته.'],
    [169, ['Sci-Fi', 'Drama'], ['خيال علمي','دراما'],
        'With Earth running out of food, a former pilot leaves his children behind to search for a home beyond our solar system.',
        'مع تناقص الغذاء على الأرض، يترك طيّار سابق طفليه وينطلق في رحلة عبر الفضاء بحثًا عن موطن جديد للبشرية.'],
    [181, ['Drama', 'History'], ['دراما','تاريخي'],
        'J. Robert Oppenheimer gathers a team in the New Mexico desert to build the atomic bomb. Years later, he must answer for the choices he made there.',
        'يجمع روبرت أوبنهايمر فريقًا في صحراء نيو مكسيكو لبناء القنبلة الذرية. بعد سنوات، يواجه عواقب قراراته.']
].map(([runtime, genres, arGenres, summary, arSummary], i) =>
    ({...catalog.movies[i], runtime, genres, arGenres, summary, arSummary})).filter(isDiscoveryPick);

let chosenFeature;

// Only known public, unsigned image paths can use the external image cache.
// No arbitrary hosts, query strings, credentials or page referrers.
const publicCovers = {
    'faselhd.online': /^\/public\/upload\/cover\/[\p{L}\p{M}\p{N}_.-]+$/u,
    ...Object.fromEntries(wecimaCatalogues.map(([host]) => [host, /^\/uploads\/thumbs\/[\w.-]+$/])),
    'w13.royal-drama.com': /^\/uploads\/thumbs\/[\w.-]+$/,
    'shahid4u.fans': /^\/wp-content\/uploads\/\d{4}\/\d{2}\/[\w.-]+$/,
    'img-akwam.dl365s.com': /^\/thumb\/\d+x\d+\/uploads\/[\w.-]+$/,
    'image.tmdb.org': /^\/t\/p\/(?:w\d+|original)\/[\w.-]+$/,
    'egydead.ca': /^\/storage\/title-posters\/[\w.-]+$/,
};
const slowArtworkHosts = new Map();

function publicCover(host, path) {
    if (!Object.hasOwn(publicCovers, host)) return false;
    // Check the decoded filename, but never decode separators, signed queries
    // or a second layer of escapes into a URL for the external image cache.
    if (host === 'faselhd.online') {
        if (/%(?:2f|5c|25)/i.test(path)) return false;
        try { path = decodeURIComponent(path); } catch { return false; }
    }
    return publicCovers[host].test(path) && /\.(?:jpe?g|webp|png|avif)$/i.test(path);
}

function preferResized(host) {
    if (!slowArtworkHosts.has(host)) {
        let until = 0;
        try { until = Number(sessionStorage.getItem('artwork.slow.' + host)); } catch {}
        slowArtworkHosts.set(host, until);
    }
    return slowArtworkHosts.get(host) > Date.now();
}

function artworkSources(urls, banner) {
    const sources = new Map();
    for (const raw of urls) {
        const remote = remoteMediaUrl(raw);
        if (!remote) continue;
        if (typeof packagedArtwork !== 'undefined' && Object.hasOwn(packagedArtwork, remote)) {
            sources.set(packagedArtwork[remote], {host:location.host, cached:false});
        }
        const url = new URL(remote);
        if (url.protocol === 'http:') url.protocol = 'https:';
        if (url.origin === location.origin) continue;
        if (wecimaOrigins.has(url.host) && /^\/uploads\/thumbs\/[\w.-]+$/.test(url.pathname)) {
            url.hostname = wecimaOrigins.get(url.host);
        }
        const host = url.host;
        const catalogueArt = host === 'images.metahub.space' &&
            /^\/(?:poster|background|logo)\/medium\/tt\d{7,10}\/img$/.test(url.pathname);
        const publicImage = !url.search && !url.hash && (catalogueArt || publicCover(host, url.pathname));
        if (publicImage && host === 'img-akwam.dl365s.com' && (banner || devicePixelRatio > 1) &&
                !lightMode) {
            url.pathname = url.pathname.replace('/thumb/178x260/', banner ? '/thumb/534x780/' : '/thumb/356x520/');
        }
        if (publicImage && host === 'image.tmdb.org') {
            url.pathname = url.pathname.replace(/\/p\/(?:original|w1280)\//,
                banner ? (lightMode || innerWidth < 700 ? '/p/w780/' : '/p/w1280/') : '/p/w342/');
        }
        const direct = url.href;
        if (sources.has(direct)) continue;
        const width = banner ? (lightMode || innerWidth < 700 ? 720 : 1080) : lightMode ? 240 : 360;
        const alternate = publicImage && 'https://images.weserv.nl/?url=' + encodeURIComponent(direct) +
            '&w=' + width + '&output=webp&q=82&we';
        const preferCache = alternate && preferResized(host);
        if (preferCache) sources.set(alternate, {host, cached:true});
        sources.set(direct, {host, cached:false});
        if (alternate && !preferCache) sources.set(alternate, {host, cached:true});
        if (remote !== direct && remote.startsWith('https:')) sources.set(remote, {host, cached:false});
    }
    return [...sources].map(([src, route]) => ({src, ...route}));
}

// Native lazy loading can fetch several screens ahead. A single observer also
// respects the horizontal clipping in each row and cancels obsolete retries.
const pendingArtwork = new WeakMap();
const artworkObserver = window.IntersectionObserver ? new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) pendingArtwork.get(target)?.watch(isIntersecting);
}, {rootMargin:'96px 0px'}) : legacyArtworkObserver();

// On older TVs, batch visibility checks on scroll instead of requesting a
// whole grid. Drop disconnected cards when changing views or updating rows.
function legacyArtworkObserver() {
    const frames = new Set();
    let scheduled = false;
    function refresh() {
        if (scheduled || !frames.size) return;
        scheduled = true;
        requestAnimationFrame(() => {
            scheduled = false;
            for (const frame of frames) {
                const r = frame.getBoundingClientRect();
                const row = frame.closest('.rail')?.getBoundingClientRect();
                const visible = r.width > 0 && r.height > 0 && r.bottom > -96 && r.top < innerHeight + 96 &&
                    r.right > (row?.left ?? 0) && r.left < (row?.right ?? innerWidth);
                pendingArtwork.get(frame)?.watch(visible);
            }
        });
    }
    window.addEventListener('scroll', refresh, {capture:true, passive:true});
    window.addEventListener('resize', refresh);
    document.addEventListener('transitionend', refresh);
    new MutationObserver(refresh).observe(document.body, {
        childList:true, subtree:true, attributes:true, attributeFilter:['hidden'],
    });
    return {
        observe(frame) { frames.add(frame); refresh(); },
        unobserve(frame) { frames.delete(frame); },
    };
}

function clearArtwork(root) {
    for (const frame of root.querySelectorAll('.poster, .backdrop, .feature h1')) pendingArtwork.get(frame)?.stop();
}

function loadArtwork(frame, urls, ready, missing, banner = false) {
    pendingArtwork.get(frame)?.stop();
    const pending = new Set();
    let timer, queue, visible = false;

    function cancel(img) {
        img.onload = img.onerror = null;
        img.removeAttribute('src');
        pending.delete(img);
    }

    function stop() {
        clearTimeout(timer);
        artworkObserver.unobserve(frame);
        pendingArtwork.delete(frame);
        for (const other of pending) cancel(other);
    }

    function schedule() {
        clearTimeout(timer);
        if (!visible || !queue.length) return;
        // Keep a slow original alive until its alternative has really loaded.
        // If both stall, free the oldest slot to try another known cover.
        const delay = lightMode ? 3000 : 1200;
        timer = setTimeout(() => {
            if (pending.size === 2) cancel(pending.values().next().value);
            next();
        }, pending.size === 2 ? 4000 : delay);
    }

    function next() {
        clearTimeout(timer);
        if (!frame.isConnected) return stop();
        if (!visible) return;
        if (!queue.length) {
            if (!pending.size) { stop(); missing(); }
            return;
        }
        const {src, host, cached} = queue.shift();
        const img = new Image();
        img.alt = '';
        img.referrerPolicy = 'no-referrer';
        img.decoding = 'async';
        if (banner) img.fetchPriority = 'high';
        pending.add(img);
        img.onerror = () => {
            pending.delete(img);
            next();
        };
        img.onload = () => {
            if (img.naturalWidth < 3 || img.naturalHeight < 3) return img.onerror();
            pending.delete(img);
            stop();
            if (!frame.isConnected) return;
            // Remember only a public hostname and a deadline. Hits on the
            // resized copy must not prevent the next direct attempt forever.
            if (cached ? !preferResized(host) : slowArtworkHosts.get(host)) {
                const until = cached ? Date.now() + 5 * 60000 : 0;
                slowArtworkHosts.set(host, until);
                try { sessionStorage.setItem('artwork.slow.' + host, String(until)); } catch {}
            }
            img.onload = img.onerror = null;
            ready(img);
        };
        img.src = src;
        schedule();
    }

    function watch(inView) {
        if (pendingArtwork.get(frame)?.watch !== watch) return;
        if (!frame.isConnected) return stop();
        if (visible === inView) return;
        visible = inView;
        if (visible && !queue) queue = artworkSources(urls, banner);
        if (visible && !pending.size) next();
        else schedule();
    }
    pendingArtwork.set(frame, {watch, stop});
    artworkObserver.observe(frame);
}

// The soft background comes from the decoded image. No second network request.
function artworkBackground(img) {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 24;
    canvas.setAttribute('aria-hidden', 'true');
    canvas.getContext('2d')?.drawImage(img, 0, 0, 24, 24);
    return canvas;
}



const railObserver = window.ResizeObserver ? new ResizeObserver(entries => entries.forEach(entry => entry.target.onscroll())) : null;

function setView(view) {
    state.view = view;
    state.browseFilters = {};
    document.body.dataset.view = view;
    updatePageTitle();
    if (view === 'search' || view === 'library') discovery.setActive(false);
    dom.discover.hidden = view === 'search';
    dom.results.hidden = !dom.discover.hidden;
    railObserver?.disconnect();
    clearArtwork(dom.discover);
    dom.discover.replaceChildren();
    document.querySelectorAll('#navigation a').forEach(link => {
        if (link.dataset.view === view) link.setAttribute('aria-current','page');
        else link.removeAttribute('aria-current');
    });
    clearArtwork(dom.resultsGrid);
    dom.resultsGrid.replaceChildren();
    dom.resultsPages.replaceChildren();
    dom.resultsPages.hidden = true;
    state.searchPage = 1;
    dom.resultsGrid.classList.remove('landscape-results');
    dom.resultsFilterBar.hidden = dom.noMatches.hidden = true;
    dom.filterSort.value = 'default';
    dom.filterType.value = 'all';
    dom.searchStatus.replaceChildren();
    state.results = [];
    state.searching = false;
    state.refreshSearchText = null;
    state.groups.clear();
    closeMenus();
    syncClearBtn();
}

const discovery = createDiscovery(Object.keys(sourceLabels).filter(s => s !== 'all'), renderDiscovery);
let displayedPicks, deferredPicks = false;

function renderDiscovery() {
    const view = state.view;
    if (view === 'search') return;
    const library = view === 'library';
    const feed = library ? null : discovery.selection();
    const items = library ? state.favorites.slice().reverse() : !feed ? null :
        {movies:feed.movies, series:feed.series, egypt:feed.arabic}[view];
    // Successful revalidation alone should never reset the visible artwork.
    const signature = JSON.stringify([view, isArabic, Boolean(feed?.updated),
        items || (feed && {...feed, updated:undefined})]);
    if (displayedPicks === signature && dom.discover.childElementCount) return;
    // A focused title or a dialog's return target stays put during refreshes.
    const navigation = document.activeElement?.closest('.feature-controls button, .rail-controls .arrow');
    if (dom.discover.childElementCount && (document.body.classList.contains('is-locked') ||
            (!navigation && dom.discover.contains(document.activeElement)))) {
        deferredPicks = true;
        return;
    }
    deferredPicks = false;
    displayedPicks = signature;
    const scroll = new Map([...dom.discover.querySelectorAll('.rail')].map(strip =>
        [strip.parentElement.dataset.section, strip.scrollLeft]));
    railObserver?.disconnect();
    clearArtwork(dom.discover);
    dom.discover.replaceChildren();
    dom.discover.setAttribute('aria-busy', String(!feed && !library));
    const section = document.createElement('div');
    section.className = 'container collections';
    if (view === 'home') {
        const featured = highlights(feed);
        if (featured.length) dom.discover.append(featureBanner(featured, feed?.day ?? cairoDay()));
    }
    if (library) {
        cataloguePage(section, view, items);
    } else if (!feed) {
        section.innerHTML = `<p class="listing-note" role="status">${tr('Loading picks…','جارٍ تحميل الاختيارات…')}</p>
            <div class="grid" aria-hidden="true">${'<div class="skeleton"></div>'.repeat(6)}</div>`;
    } else {
        if (feed.offline || (items && !items.length)) {
            section.innerHTML = `<p class="listing-note" role="status">${tr('Showing offline picks. We’ll check for new titles shortly.',
                'نعرض اختيارات محفوظة وسنحاول تحديثها قريبًا.')}</p>`;
        }
        if (view === 'home') {
            const films = feed.movies.length ? feed.picks : rotate(offlinePicks.movies, feed.day);
            const series = feed.shows.length ? feed.shows : rotate(offlinePicks.series, feed.day);
            const arabic = feed.arabic.length ? feed.local : rotate(offlinePicks.egypt, feed.day);
            if (films.length) section.append(rail(tr('Movies to watch','أفلام نرشّحها لك'), films, 'movies'));
            section.append(rail(tr('Series to explore','مسلسلات مميّزة'), series, 'series'));
            if (arabic.length) section.append(rail(pageName('egypt'), arabic, 'egypt'));
        } else if (view === 'today') {
            cataloguePage(section, view, todayTitles(feed));
        } else {
            const fallback = view === 'movies' ? [...offlinePicks.movies, ...offlinePicks.egypt] : offlinePicks[view];
            cataloguePage(section, view, items.length ? items : fallback);
        }
        if (!feed.offline && !feed.updated) {
            const message = document.createElement('p');
            message.className = 'listing-note';
            message.textContent = tr('Showing saved listings while the catalogues refresh.', 'نعرض قوائم محفوظة لحين تحديث المصادر.');
            section.append(message);
        }
    }
    dom.discover.append(section);
    for (const strip of section.querySelectorAll('.rail')) {
        const left = scroll.get(strip.parentElement.dataset.section);
        if (left) strip.scrollTo({left, behavior:'instant'});
    }
    if (navigation) {
        const label = navigation.getAttribute('aria-label');
        const next = [...dom.discover.querySelectorAll('.feature-controls button, .rail-controls .arrow')]
            .find(button => button.getAttribute('aria-label') === label) ||
            dom.discover.querySelector('.steps [aria-pressed=true]');
        next?.focus({preventScroll:true});
    }
}

document.addEventListener('focusout', () => {
    if (deferredPicks) requestAnimationFrame(renderDiscovery);
});

function browse(view = 'home', push = true) {
    searchVersion++;
    state.query = '';
    dom.searchInput.value = '';
    setView(view);
    showLoading(false);
    setSkeletons(false);
    if (view !== 'library') discovery.setActive(true);
    renderDiscovery();
    if (push) rememberView(view === 'home' ? {} : {view});
}

function rememberView(params) {
    const query = new URLSearchParams(params).toString();
    const url = location.pathname + (query ? '?' + query : '');
    if (url !== location.pathname + location.search) history.pushState({}, '', url);
    window.scrollTo(0,0);
}

function restoreView() {
    const params = new URLSearchParams(location.search);
    const query = params.get('q')?.trim().slice(0,2048);
    const view = params.get('view');
    if (query) {
        selectSource(params.get('source'));
        dom.searchInput.value = query;
        doSearch(false);
    } else {
        browse(Object.hasOwn(browseLabels, view) && view !== 'search' ? view : 'home', false);
    }
}

function closeMenus() {
    dom.providerSwitch.hidden = dom.recent.hidden = true;
    dom.sourceToggle.setAttribute('aria-expanded', 'false');
}

function showRecent() {
    closeMenus();
    const terms = loadRecentSearches();
    if (!terms.length || dom.searchInput.value) return;
    dom.recent.hidden = false;
    dom.recent.innerHTML = `<div><strong>${tr('Recent searches','عمليات البحث الأخيرة')}</strong><button type="button">${tr('Clear','مسح')}</button></div>`;
    dom.recent.querySelector('button').onclick = () => {
        try { localStorage.removeItem(RECENT_KEY); } catch {}
        closeMenus();
        dom.searchInput.focus();
    };
    for (const term of terms) {
        const button = document.createElement('button');
        button.type = 'button';
        button.innerHTML = icon('clock') + '<bdi>' + escapeHtml(term) + '</bdi>';
        button.onclick = () => { dom.searchInput.value = term; doSearch(); };
        dom.recent.append(button);
    }
}

function selectSource(source) {
    state.provider = Object.hasOwn(sourceLabels, source) ? source : 'all';
    dom.searchInput.placeholder = matchMedia('(max-width: 600px)').matches && document.activeElement !== dom.searchInput ?
        tr('Search','بحث') : state.provider === 'egydead' ? tr('Title or EgyDead link','اسم أو رابط EgyDead') :
        state.provider === 'akwam' ? tr('Title or Akwam link','اسم أو رابط أكوام') : tr('Search movies & series','ابحث عن فيلم أو مسلسل');
    sourceLabels.all = tr('All sources','كل المصادر');
    dom.sourceToggle.title = tr('Search source · ','مصدر البحث · ') + sourceLabels[state.provider];
    dom.sourceToggle.setAttribute('aria-label', dom.sourceToggle.title);
    dom.sourceToggle.classList.toggle('filtered', state.provider !== 'all');
    dom.providerOpts.forEach(option => {
        const selected = state.provider === option.dataset.value;
        option.classList.toggle('active', selected);
        option.setAttribute('aria-pressed', String(selected));
    });
    dom.sourceToggle.querySelector('span').textContent = sourceLabels[state.provider];
    closeMenus();
}

selectSource(state.provider);
document.getElementById('languageBtn').onclick = () => {
    setLanguage(!isArabic);
    try { localStorage.setItem(languageKey, document.documentElement.lang); } catch {}
    selectSource(state.provider);
    updatePageTitle();
    updateFavBadge();
    if (state.view === 'search') {
        // Translate the current results without repeating a network request
        // or losing a selected filter if a provider has since gone offline.
        if (state.results.length) {
            clearArtwork(dom.resultsGrid);
            dom.resultsGrid.replaceChildren();
            state.groups.clear();
            renderResults(state.results);
        }
        state.refreshSearchText?.();
    } else renderDiscovery();
};

dom.sourceToggle.onclick = () => {
    const opening = dom.providerSwitch.hidden;
    closeMenus();
    if (opening) {
        dom.providerSwitch.hidden = false;
        dom.sourceToggle.setAttribute('aria-expanded','true');
        dom.providerSwitch.querySelector('.active').focus({preventScroll:true});
    }
};
dom.providerOpts.forEach(opt => {
    opt.onclick = () => {
        selectSource(opt.dataset.value);
        if (dom.searchInput.value.trim()) {
            dom.sourceToggle.focus();
            doSearch();
        } else dom.searchInput.focus();
    };
});
dom.providerSwitch.onkeydown = event => {
    const direction = {ArrowDown:1,ArrowUp:-1}[event.key];
    if (!direction) return;
    event.preventDefault();
    const i = [...dom.providerOpts].indexOf(document.activeElement);
    const count = dom.providerOpts.length;
    dom.providerOpts[(i + direction + count) % count].focus();
};
document.addEventListener('click', event => {
    if (!dom.searchForm.contains(event.target)) closeMenus();
    const link = event.target.closest('a[data-view], .brand-lockup');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (dom.drawer.classList.contains('active')) closeDrawer();
    browse(link.dataset.view || 'home');
    if (!link.isConnected) document.querySelector('#main').focus({preventScroll:true});
});
dom.searchForm.addEventListener('focusout', event => {
    if (!dom.searchForm.contains(event.relatedTarget)) {
        dom.searchForm.classList.remove('expanded');
        closeMenus();
    }
});
dom.searchForm.onkeydown = event => {
    if (event.key === 'Escape') {
        const inSources = !dom.providerSwitch.hidden;
        if (inSources || !dom.recent.hidden) {
            event.preventDefault();
            (inSources ? dom.sourceToggle : dom.searchInput).focus();
            closeMenus();
        } else if (dom.searchForm.classList.contains('expanded')) document.activeElement.blur();
    }
};
dom.searchForm.onsubmit = event => {
    event.preventDefault();
    if (!event.isComposing) doSearch();
};
dom.searchInput.onfocus = () => {
    // Expanding on button focus would move the search/source controls
    // between pointerdown and click on a narrow touchscreen.
    dom.searchForm.classList.add('expanded');
    selectSource(state.provider);
    showRecent();
};
dom.searchInput.onblur = () => {
    if (innerWidth <= 600) dom.searchInput.placeholder = tr('Search','بحث');
};
dom.searchInput.oninput = () => {
    syncClearBtn();
    if (dom.searchInput.value) closeMenus();
    else showRecent();
};
dom.clearSearchBtn.onclick = () => {
    if (state.view === 'search') browse();
    dom.searchInput.value = '';
    syncClearBtn();
    dom.searchInput.focus();
};
window.addEventListener('popstate', () => {
    if (dom.drawer.classList.contains('active')) closeDrawer();
    if (dom.donationOverlay.classList.contains('active')) closeDonation();
    if (dom.overlay.style.display === 'flex') closeModal();
    if (location.hash.startsWith('#import=') && checkUrlParams()) {
        sharedOnLoad = true;
        return;
    }
    restoreView();
});
window.addEventListener('hashchange', () => {
    if (location.hash.startsWith('#import=') && checkUrlParams()) sharedOnLoad = true;
});

function prepareInteractiveRows(root) {
    root.querySelectorAll('.result-item, .drawer-item, .list-item').forEach(element => {
        if (element.matches('button, a[href]')) return;
        if (element.dataset.keyboardReady) return;
        element.dataset.keyboardReady = 'true';
        element.tabIndex = 0;
        element.setAttribute('role', 'button');
        if (!element.hasAttribute('aria-label')) {
            const label = element.querySelector('h3, h4')?.textContent?.trim();
            if (label) element.setAttribute('aria-label', label);
        }
        element.addEventListener('keydown', event => {
            if (event.target !== element || !['Enter', ' '].includes(event.key)) return;
            event.preventDefault();
            element.click();
        });
    });
}

const interactiveObserver = new MutationObserver(() => {
    prepareInteractiveRows(dom.resultsGrid);
    prepareInteractiveRows(dom.modalList);
    prepareInteractiveRows(dom.favoritesList);
});
[dom.resultsGrid, dom.modalList, dom.favoritesList].forEach(root => {
    interactiveObserver.observe(root, { childList: true, subtree: true });
});
prepareInteractiveRows(document);

// ============================================================
//  Akwam API with browser adapter fallback
// ============================================================
// All three browser adapters share the same endpoint. Search strings and
// full provider links never need to be passed to an unrelated CORS service.
async function requestProviderPage(url) {
    const response = await fetch('/api/cors-proxy?url=' + encodeURIComponent(url), {
        signal: AbortSignal.timeout(9000)
    });
    if (!response.ok) throw new Error('Provider page unavailable');
    return response.text();
}

async function apiSearch(query, type) {
    const link = AkwamWorker.titleLink(query);
    if (link) return {results: await AkwamWorker.title(link)};
    try {
        const response = await fetch(`/api/search?q=${encodeURIComponent(query)}&type=${type}`, {
            signal: AbortSignal.timeout(15000)
        });
        if (response.ok) return await response.json();
    } catch { /* Try the existing browser adapter below. */ }
    return { results: await AkwamWorker.search(query, type) };
}
async function apiGetEpisodes(url) {
    try {
        const response = await fetch('/api/episodes', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({url}), signal: AbortSignal.timeout(15000)
        });
        if (response.ok) return await response.json();
    } catch { /* Fall back to the browser adapter. */ }
    const episodes = await AkwamWorker.getEpisodes(url);
    return { episodes };
}
async function akwamRequest(path, body, timeout = 16000) {
    const response = await fetch('/api/' + path, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body), signal: AbortSignal.timeout(timeout)
    });
    return readResponse(response);
}

async function apiGetQualities(url) {
    const data = await akwamRequest('qualities', {url}).catch(() => null);
    if (data?.qualities?.length) return data;
    return { qualities: await AkwamWorker.getQualities(url) };
}

async function apiResolve(url) {
    const data = await akwamRequest('resolve', {url}).catch(() => null);
    if (data?.url) return data;
    return { url: await AkwamWorker.resolveDirectUrl(url) };
}

// ============================================================
//  API helpers — FaselHD
// ============================================================
async function faselhdSearch(query) {
    const res = await fetch(`/api/faselhd/search?q=${encodeURIComponent(query)}`);
    return readResponse(res);
}
async function faselhdCategories() {
    const res = await fetch('/api/faselhd/categories');
    return readResponse(res);
}
async function faselhdCategoryItems(slug, page) {
    const res = await fetch('/api/faselhd/category', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({slug, page}) });
    return readResponse(res);
}
async function faselhdPostDetail(postId, slug) {
    const query = slug ? '?slug=' + encodeURIComponent(slug) : '';
    const res = await fetch(`/api/faselhd/post/${encodeURIComponent(postId)}${query}`);
    return readResponse(res);
}
async function faselhdServers(postId) {
    const res = await fetch(`/api/faselhd/servers/${postId}`);
    return readResponse(res);
}
async function faselhdSeries(slug) {
    const res = await fetch(`/api/faselhd/series/${encodeURIComponent(slug)}`);
    return readResponse(res);
}
async function faselhdTrending() {
    const res = await fetch('/api/faselhd/trending');
    return readResponse(res);
}

// ============================================================
//  API helpers — Wecima
// ============================================================
async function wecimaSearch(query) {
    const res = await fetch(`/api/wecima/search?q=${encodeURIComponent(query)}`);
    return readResponse(res);
}
async function wecimaDetail(url) {
    const res = await fetch('/api/wecima/detail', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}) });
    return readResponse(res);
}
async function wecimaSeries(url) {
    const res = await fetch('/api/wecima/series', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}) });
    return readResponse(res);
}
async function wecimaEpisodes(postId, season) {
    const res = await fetch('/api/wecima/episodes', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({post_id: String(postId), season}) });
    return readResponse(res);
}
async function wecimaHomepage(tab) {
    const res = await fetch(`/api/wecima/homepage?tab=${tab}`);
    return readResponse(res);
}

// ============================================================
//  API helpers — Sahid4u (hybrid: server API primary, client worker fallback)
// ============================================================
async function sahid4uSearch(query) {
    let serverUnavailable = false;
    try {
        const res = await fetch(`/api/sahid4u/search?q=${encodeURIComponent(query)}`, {
            signal: AbortSignal.timeout(33000),
        });
        if (res.ok) {
            const data = await readResponse(res);
            if (Array.isArray(data.results)) return data;
        } else serverUnavailable = true;
    } catch (e) {
        serverUnavailable = true;
    }
    const results = await Sahid4uWorker.search(query);
    if (serverUnavailable && results.length === 0) throw new Error('Sahid4u is unavailable');
    return { results };
}
async function sahid4uListing(path, url) {
    const response = await fetch('/api/sahid4u/' + path, {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({url}),
        signal: AbortSignal.timeout(path === 'episodes' ? 51000 : 28000)
    });
    return readResponse(response);
}

async function sahid4uGetSeasons(url) {
    if (catalogueHost({url}) === 'shahid4u.fans') return sahid4uListing('seasons', url);
    try {
        const res = await fetch('/api/sahid4u/seasons', {
            method: 'POST', headers: {'Content-Type':'application/json'},
            body: JSON.stringify({url}),
            signal: AbortSignal.timeout(10000),
        });
        if (res.ok) {
            const data = await readResponse(res);
            if (data.seasons && data.seasons.length > 0) return data;
        }
    } catch (e) {
        console.warn('[Sahid4u] Server seasons failed, falling back to client worker:', e);
    }
    const seasons = await Sahid4uWorker.getSeasons(url);
    return { seasons };
}
async function sahid4uGetEpisodes(url) {
    if (catalogueHost({url}) === 'shahid4u.fans') return sahid4uListing('episodes', url);
    try {
        const res = await fetch('/api/sahid4u/episodes', {
            method: 'POST', headers: {'Content-Type':'application/json'},
            body: JSON.stringify({url}),
            signal: AbortSignal.timeout(10000),
        });
        if (res.ok) {
            const data = await readResponse(res);
            if (data.episodes && data.episodes.length > 0) return data;
        }
    } catch (e) {
        console.warn('[Sahid4u] Server episodes failed, falling back to client worker:', e);
    }
    const episodes = await Sahid4uWorker.getEpisodes(url);
    return { episodes };
}
async function sahid4uGetWatchDownload(url) {
    if (catalogueHost({url}) === 'shahid4u.fans') return sahid4uListing('watch', url);
    try {
        const res = await fetch('/api/sahid4u/watch', {
            method: 'POST', headers: {'Content-Type':'application/json'},
            body: JSON.stringify({url}),
            signal: AbortSignal.timeout(10000),
        });
        if (res.ok) {
            const data = await readResponse(res);
            if (data.servers?.length || data.downloads?.length || data.download_url) return data;
        }
    } catch (e) {
        console.warn('[Sahid4u] Server watch failed, falling back to client worker:', e);
    }
    return await Sahid4uWorker.getContentServersAndDownloads(url);
}
async function sahid4uGetEpisodeSeriesInfo(url) {
    return await Sahid4uWorker.getEpisodeSeriesInfo(url);
}

// ============================================================
//  API helpers — EgyDead
// ============================================================
async function egyDeadSearch(query, signal) {
    const res = await fetch(`/api/egydead/search?q=${encodeURIComponent(query)}`, {signal});
    return readResponse(res);
}
async function egyDeadGetList(url, collection, offset = 0, signal) {
    const page = offset ? '?offset=' + offset : '';
    const res = await fetch('/api/egydead/' + collection + page, {
        method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}),
        signal: signal && AbortSignal.any ? AbortSignal.any([signal, AbortSignal.timeout(35000)]) : AbortSignal.timeout(35000)
    });
    return readResponse(res);
}
async function egyDeadGetWatch(url, signal) {
    const res = await fetch('/api/egydead/watch', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}), signal });
    return readResponse(res);
}

// ============================================================
//  Loading helpers
// ============================================================
function showLoading(loading) {
    dom.loading.style.display = loading ? 'flex' : 'none';
    dom.resultsGrid.setAttribute('aria-busy', String(loading));
}

function showModalLoading(v) { dom.modalLoading.style.display = v ? 'flex' : 'none'; }

// ============================================================
//  Modal helpers
// ============================================================
let modalVersion = 0;
let movieLookup = null;
let sharedOnLoad = false;

// A response belongs to the view that started it. Closing the dialog,
// navigating back or picking another episode invalidates that view.
async function loadModal(request, fallback = null) {
    const version = modalVersion;
    let timer;
    try {
        const data = await Promise.race([
            request,
            new Promise((_, reject) => {
                timer = setTimeout(() => reject(new Error('Timed out')), 45000);
            })
        ]);
        if (version !== modalVersion) return null;
        if (data == null) throw new Error('Empty response');
        return data;
    } catch {
        if (version !== modalVersion) return null;
        if (fallback !== null) return fallback;
        titleUnavailable();
        return null;
    } finally {
        clearTimeout(timer);
        if (version === modalVersion) showModalLoading(false);
    }
}

function openModal(title, showBack = false, wideVideo = false) {
    modalVersion++;
    showModalLoading(false);
    if (dom.overlay.style.display !== 'flex') state.lastFocus = document.activeElement;
    teardownPlayerContent(dom.modalList);
    dom.modalTitle.innerText = title;
    dom.modalList.innerHTML  = '';
    dom.finalUrl.style.display = 'none';
    dom.overlay.style.display  = 'flex';
    dom.overlay.setAttribute('aria-hidden', 'false');
    document.body.classList.add('is-locked');
    dom.modalBackBtn.style.display = showBack ? 'flex' : 'none';
    dom.shareModalBtn.style.display = state.activeItem ? 'flex' : 'none';
    if (dom.modalExpandBtn) dom.modalExpandBtn.style.display = wideVideo ? 'inline-flex' : 'none';
    // Wide mode for video embeds
    if (wideVideo) dom.mainModal.classList.add('modal-wide');
    else           dom.mainModal.classList.remove('modal-wide');
    dom.closeModal.focus({preventScroll:true});
}

function closeModal() {
    modalVersion++;
    showModalLoading(false);
    state.modalHistory = [];
    state.activeItem = null;
    dom.shareModalBtn.style.display = 'none';
    if (dom.modalExpandBtn) {
        dom.modalExpandBtn.style.display = 'none';
        dom.modalExpandBtn.setAttribute('aria-pressed', 'false');
    }
    teardownPlayerContent(dom.mainModal);
    state.openResult = null;
    dom.modalList.replaceChildren();
    dom.overlay.style.display = 'none';
    dom.overlay.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('is-locked');
    dom.mainModal.classList.remove('modal-wide', 'modal-cinema');
    if (state.lastFocus?.focus) state.lastFocus.focus();
    state.lastFocus = null;
    if (sharedOnLoad) {
        sharedOnLoad = false;
        restoreView();
    }
}

if (dom.modalExpandBtn) {
    dom.modalExpandBtn.onclick = () => {
        const expanded = dom.mainModal.classList.toggle('modal-cinema');
        dom.modalExpandBtn.setAttribute('aria-pressed', String(expanded));
    };
}

dom.modalBackBtn.onclick = () => {
    if (state.modalHistory.length > 0) {
        const prev = state.modalHistory.pop();
        const video = dom.modalList.querySelector('video');
        const position = video && !video.ended ? video.currentTime : 0;
        const duration = video?.duration;
        teardownPlayerContent(dom.modalList);
        prev(position, duration);
    }
};
dom.closeModal.onclick = closeModal;

function openDonation() {
    state.lastFocus = document.activeElement;
    for (const img of dom.donationOverlay.querySelectorAll('img[data-src]')) {
        img.src = img.dataset.src;
        delete img.dataset.src;
    }
    dom.donationOverlay.classList.add('active');
    dom.donationOverlay.setAttribute('aria-hidden', 'false');
    document.body.classList.add('is-locked');
    dom.closeDonation.focus({preventScroll:true});
}

function closeDonation() {
    dom.donationOverlay.classList.remove('active');
    dom.donationOverlay.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('is-locked');
    if (state.lastFocus?.focus) state.lastFocus.focus();
    state.lastFocus = null;
}

if (dom.donateBtn)     dom.donateBtn.onclick = openDonation;
if (dom.closeDonation) dom.closeDonation.onclick = closeDonation;

// Click-outside to close
window.addEventListener('click', e => {
    if (e.target === dom.overlay)         closeModal();
    if (e.target === dom.drawerOverlay)   closeDrawer();
    if (e.target === dom.donationOverlay) closeDonation();
});

document.addEventListener('keydown', event => {
    const donationOpen = dom.donationOverlay.classList.contains('active');
    const drawerOpen = dom.drawer.classList.contains('active');
    const modalOpen = dom.overlay.style.display === 'flex';

    if (event.key === 'Escape') {
        if (donationOpen) closeDonation();
        else if (drawerOpen) closeDrawer();
        else if (modalOpen) closeModal();
        return;
    }

    if (event.key !== 'Tab') return;
    const panel = donationOpen ? dom.donationOverlay.querySelector('.modal')
        : drawerOpen ? dom.drawer
        : modalOpen ? dom.mainModal
        : null;
    if (!panel) return;

    const focusable = Array.from(panel.querySelectorAll('button:not([disabled]), input:not([disabled]), textarea:not([disabled]), summary, select, video[controls], iframe:not([src="about:blank"]), a[href], [tabindex="0"]'))
        .filter(element => element.offsetParent !== null);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
    }
});

// Clipboard
window.copyToClipboard = async (text, btn) => {
    try {
        await navigator.clipboard.writeText(text);
        const orig = btn.innerText;
        btn.innerText = tr('Copied','تم النسخ'); btn.classList.add('btn-success');
        setTimeout(() => { btn.innerText = orig; btn.classList.remove('btn-success'); }, 2000);
    } catch { showToast(tr('Copy failed. Select the link to copy it manually.','تعذّر النسخ. حدّد الرابط وانسخه يدويًا.')); }
};

// ============================================================
//  Favorites Drawer
// ============================================================
function openDrawer() {
    state.lastFocus = document.activeElement;
    state.drawerPage = 1;
    dom.favoritesList.scrollTop = 0;
    dom.libraryFilter.value = '';
    renderFavorites();
    dom.drawer.classList.add('active');
    dom.drawerOverlay.classList.add('active');
    dom.drawer.inert = false;
    dom.drawer.setAttribute('aria-hidden', 'false');
    dom.drawerOverlay.setAttribute('aria-hidden', 'false');
    dom.favoritesBtn.setAttribute('aria-expanded', 'true');
    document.body.classList.add('is-locked');
    // A deferred focus can steal the first key press from a TV remote.
    dom.closeDrawer.focus({preventScroll:true});
}
function closeDrawer() {
    dom.drawer.classList.remove('active');
    dom.drawerOverlay.classList.remove('active');
    dom.drawer.inert = true;
    dom.drawer.setAttribute('aria-hidden', 'true');
    dom.drawerOverlay.setAttribute('aria-hidden', 'true');
    dom.favoritesBtn.setAttribute('aria-expanded', 'false');
    document.body.classList.remove('is-locked');
    if (state.lastFocus?.focus) state.lastFocus.focus();
    state.lastFocus = null;
}

dom.favoritesBtn.onclick = openDrawer;
dom.closeDrawer.onclick  = closeDrawer;
dom.libraryFilter.addEventListener('input', () => {
    state.drawerPage = 1;
    dom.favoritesList.scrollTop = 0;
    renderFavorites();
});

function savedUrl(item) {
    return item.source === 'wecima' ? catalogueLink(item.url)?.url || item.url : item.url;
}

function readFavorites() {
    // In private browsing or when storage is full, keep unsaved tab changes.
    if (state.sessionLibrary) return;
    try {
        const saved = JSON.parse(localStorage.getItem(state.storageKey));
        const unique = new Map();
        for (const item of Array.isArray(saved) ? saved : []) {
            if (typeof item?.url !== 'string' || !item.url || typeof item.name !== 'string' || !item.name) continue;
            const url = savedUrl(item);
            if (!unique.has(url)) unique.set(url, {...item, url});
        }
        state.favorites = [...unique.values()];
    } catch { /* Keep the current list when storage is unavailable. */ }
}

function saveFavorites() {
    try {
        localStorage.setItem(state.storageKey, JSON.stringify(state.favorites));
        state.sessionLibrary = false;
    } catch {
        state.sessionLibrary = true;
        showToast(tr('Favorites are only available for this session.','هتفضل مكتبتك متاحة لحد ما تقفل الصفحة بس.'), 'warning');
    }
    updateFavBadge();
}

window.addEventListener('storage', event => {
    if (event.key !== null && event.key !== state.storageKey || state.sessionLibrary) return;
    readFavorites();
    updateFavBadge();
    const urls = new Set(state.favorites.map(item => item.url));
    document.querySelectorAll('.fav-toggle').forEach(button => updateFavoriteButton(button, urls.has(button.dataset.url)));
    if (dom.drawer.classList.contains('active')) {
        const previous = document.activeElement;
        renderFavorites();
        if (!previous.isConnected || previous.hidden) dom.closeDrawer.focus();
    }
    if (state.view === 'library') renderDiscovery();
});

function toggleFavorite(item, type) {
    const url = savedUrl(item);
    const remove = state.favorites.some(entry => entry.url === url);
    // Merge this one user's action with changes made in another tab.
    readFavorites();
    const idx = state.favorites.findIndex(f => f.url === url);
    if (remove && idx >= 0) state.favorites.splice(idx, 1);
    if (!remove && idx < 0) state.favorites.push({ ...item, type, url });
    saveFavorites();
    document.querySelectorAll('.fav-toggle').forEach(button => {
        if (button.dataset.url === url) updateFavoriteButton(button, !remove);
    });
    if (dom.drawer.classList.contains('active')) renderFavorites();
    if (state.view === 'library') {
        const button = document.activeElement;
        const oldCards = [...dom.discover.querySelectorAll('.pick-shell:not([hidden]) .fav-toggle')];
        const index = oldCards.indexOf(button);
        if (index >= 0) button.blur();
        renderDiscovery();
        if (index >= 0) {
            const remaining = dom.discover.querySelectorAll('.pick-shell:not([hidden]) .fav-toggle');
            (remaining[Math.min(index, remaining.length - 1)] ||
                dom.discover.querySelector('.empty-state:not([hidden]) :is(a,button)'))?.focus();
        }
    }
}

const iconPaths = {
    info: '<circle cx="12" cy="12" r="9.25"/><path d="M12 11v5m0-9v.6"/>',
    share: '<circle cx="6" cy="12" r="3"/><circle cx="18" cy="5" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.5 10.5 7-4m-7 7 7 4"/>',
    sparkle: '<path fill="currentColor" stroke="none" d="M9.7 2.5C11 9 12.5 10.4 18.8 12c-6.3 1.4-7.8 3-9.1 9.5C8.4 15 7 13.4.5 12 7 10.4 8.4 9 9.7 2.5Z"/><path d="M19 2v6m-3-3h6"/>',
    download: '<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
    copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v10a1 1 0 0 0 1 1h1"/>',
    save: '<path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4.5L5 21V4a1 1 0 0 1 1-1Z"/>',
    play: '<path fill="currentColor" d="M6 4.5a1 1 0 0 1 1.5-.9l13 7.5a1 1 0 0 1 0 1.8l-13 7.5a1 1 0 0 1-1.5-.9Z"/>',
    back: '<path d="m15 5-7 7 7 7"/>',
    next: '<path d="m9 5 7 7-7 7"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'
};
function icon(name) {
    return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${iconPaths[name]}</svg>`;
}

function updateFavoriteButton(button, saved) {
    button.classList.toggle('active', saved);
    const action = saved ? tr('Remove from library','إزالة من المكتبة') : tr('Save to library','حفظ في المكتبة');
    button.title = action;
    button.setAttribute('aria-label', `${action} · ${button.dataset.name}`);
    button.setAttribute('aria-pressed', String(saved));
    const label = button.querySelector('span');
    if (label) label.textContent = saved ? tr('Saved','محفوظ') : tr('Save','حفظ');
}

function saveButton(item, withLabel = false) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = withLabel ? 'fav-toggle hero-save btn-secondary' : 'fav-toggle';
    button.dataset.url = savedUrl(item);
    button.dataset.name = item.name;
    button.innerHTML = icon('save') + (withLabel ? '<span></span>' : '');
    updateFavoriteButton(button, state.favorites.some(saved => saved.url === button.dataset.url));
    button.onclick = () => toggleFavorite(item, item.type);
    return button;
}

function featuredMatch(item) {
    const {title, year} = titleMeta(item);
    return allPicks.find(p => p.url === item.url || (p.type === item.type &&
        p.name.toLowerCase() === title.toLowerCase() && (!year || String(year) === p.year)));
}

let portraitIndex;
function releasePortrait(item) {
    if (typeof releasePortraits === 'undefined' || /مدبلج/.test(item.name)) return;
    const {title, year} = titleMeta(item);
    if (!year) return;
    if (!portraitIndex) {
        portraitIndex = new Map();
        for (const [name, type, date, url] of releasePortraits) {
            const key = type + date + movieKey(name);
            if (!portraitIndex.has(key)) portraitIndex.set(key, url);
        }
    }
    return portraitIndex.get(item.type + year + movieKey(title));
}

function fillPoster(wrap, item, alternates = []) {
    const {title} = titleMeta(item);
    wrap.dataset.title = title;
    const urls = [item, ...alternates].flatMap(card => [card.poster, card.thumbnail, card.image]);
    const portrait = releasePortrait(item);
    if (portrait && ['wecima','royaldrama','faselhd'].includes(item.source)) urls.unshift(portrait);
    else if (portrait) urls.push(portrait);
    const curated = featuredMatch(item)?.poster;
    if (curated) urls.unshift(curated);
    urls.push(item.backdrop);
    loadArtwork(wrap, urls, img => {
        wrap.classList.remove('missing-art', 'wide-art');
        wrap.replaceChildren(img);
        if (img.naturalWidth > img.naturalHeight * 1.2 && !wrap.closest('.landscape-results, .episode-item')) {
            wrap.classList.add('wide-art');
            if (!lightMode) wrap.prepend(artworkBackground(img));
        }
    }, () => {
        // A grouped search result can already have a working cover.
        if (wrap.querySelector('img')) return;
        wrap.classList.add('missing-art');
        wrap.dir = 'auto';
        wrap.textContent = title;
    });
}

function poster(item, alternates = []) {
    const wrap = document.createElement('span');
    wrap.className = 'poster';
    wrap.setAttribute('aria-hidden', 'true');
    fillPoster(wrap, item, alternates);
    return wrap;
}

function typeName(type) {
    const names = {movie:'فيلم', series:'مسلسل', episode:'حلقة', season:'موسم', collection:'مجموعة'};
    return isArabic && Object.hasOwn(names, type) ? names[type] : type;
}

function titleCard(item, kind, index = 0) {
    const {title, year} = titleMeta(item);
    const shell = document.createElement('article');
    shell.className = kind + '-shell';
    const open = document.createElement('button');
    open.type = 'button';
    open.className = kind;
    // Let the visible title, year, episode and publisher name distinguish
    // different editions for voice control and screen readers.
    const action = document.createElement('span');
    action.className = 'sr-only';
    action.textContent = tr('Open ', 'فتح ');
    open.title = item.name;
    const info = document.createElement('span');
    info.className = 'title-info';
    const source = sourceLabels[item.source] || sourceLabels.akwam;
    const site = catalogueHost(item);
    if (site) open.title = `${item.name} · ${site}`;
    // Keep the episode number visible when the title wraps or reads right to left.
    const chapter = item.source === 'egydead' && ['season','episode'].includes(item.type) &&
        title.match(/^(.+) · Season (\d+)(?: · Episode (\d+))?$/);
    if (chapter?.[3]) {
        open.setAttribute('aria-description', tr(`Season ${chapter[2]}, episode ${chapter[3]}`,
            `الموسم ${chapter[2]}، الحلقة ${chapter[3]}`));
    }
    const label = chapter ? (chapter[3] ? tr(`S${chapter[2]} E${chapter[3]}`, `م${chapter[2]} ح${chapter[3]}`) : tr(`Season ${chapter[2]}`,`الموسم ${chapter[2]}`)) : typeName(item.type);
    const pickLabel = /مدبلج/.test(item.name) ? tr('Dubbed','مدبلج') :
        item.type === 'series' && allPicks.includes(item) ? tr('Season 1','الموسم 1') :
        !year ? (item.type === 'series' ? tr('Series','مسلسل') : tr('Movie','فيلم')) : '';
    const details = kind === 'pick' ? (pickLabel ? '<span>' + pickLabel + '</span>' : '') :
        `<span class="type-badge${chapter ? ' chapter-number' : ''}">${escapeHtml(label)}</span>`;
    info.innerHTML = `<strong dir="auto">${escapeHtml(chapter ? chapter[1] : title)}</strong>
        <span class="metadata">${year ? '<span>'+escapeHtml(year)+'</span>' : ''}${details}</span>`;
    if (item.catalogue_only) {
        const notice = document.createElement('span');
        notice.className = 'catalogue-only';
        notice.textContent = tr('Listing only','معلومات فقط');
        info.append(notice);
    }
    const badge = document.createElement('span');
    badge.className = 'provider-badge';
    badge.textContent = source;
    badge.dir = 'ltr';
    if (kind === 'drawer-item') {
        open.append(action, poster(item), info);
        info.querySelector('.metadata').append(badge);
    } else {
        const cover = document.createElement('span');
        cover.className = 'card-cover';
        cover.append(poster(item), badge);
        // Keep “Open <title> <year>” first for screen readers and voice
        // commands, even when a score arrives after the initial render.
        open.append(action, info, cover);
        if (kind === 'pick') filmRatings.add(cover, item, 'card');
    }
    open.onclick = () => {
        if (kind === 'drawer-item') closeDrawer();
        if (kind === 'pick' && item.type === 'series' && state.view !== 'library' && typeof PublicPlayer !== 'undefined') {
            return SeriesGuide.browse(item);
        }
        handleItemClick(item, item.type);
    };
    const save = saveButton(item);
    if (kind === 'drawer-item') {
        save.onclick = () => {
            toggleFavorite(item, item.type);
            const remaining = dom.favoritesList.querySelectorAll('.fav-toggle');
            const next = remaining[Math.min(index, remaining.length - 1)] ||
                (dom.libraryFilter.hidden ? dom.closeDrawer : dom.libraryFilter);
            next.focus();
        };
    }
    shell.append(open, save);
    return shell;
}

// Playback fallbacks are stricter than the choices on a search card. Keep
// original and dubbed editions separate when resolving alternate players.
function groupKey(item) {
    const {title, year} = titleMeta(item);
    const name = title.toLowerCase().replace(/\s+/g, ' ');
    if (item.type === 'movie' && /^(?:19|20)\d{2}$/.test(year)) {
        const edition = /مدبلج/.test(item.name) ? 'dubbed' : 'original';
        const normalized = name.replace(/[:\s–—-]+/g, ' ').trim();
        return JSON.stringify(['movie', normalized, String(year), edition]);
    }
    if (item.type === 'episode') {
        const match = title.match(/^(.+?)\s+(?:الحلق[ةه]|حلقة|Episode)\s*(\d+)(?:\s|$)/i);
        if (match) {
            item.episode = Number(match[2]);
            item.collection = match[1].trim();
            return JSON.stringify(['episodes', item.source, item.collection.toLowerCase(), year]);
        }
    }
    return item.url;
}

// Search suggestions are limited to the most recent Royal Drama episodes.
// Fetch the selected season only when its card opens. If it fails, keep the
// episodes already returned by search.
async function openGroup(entry) {
    state.openResult = entry;
    const {group} = entry;
    const first = group[0];
    if (entry.type === 'movie') return showMovieChoices(entry);
    if (useSeriesGuide(entry)) return SeriesGuide.open(entry);
    if (first.source === 'royaldrama' && first.type === 'episode' && !entry.expanded) {
        state.activeItem = null;
        state.modalHistory = [];
        openModal(first.collection);
        showModalLoading(true);
        const version = modalVersion;
        const data = await royaldramaDetail(first.url, AbortSignal.timeout(9000)).catch(() => null);
        if (version !== modalVersion) return;
        if (data?.episodes?.length) {
            const key = groupKey(first);
            const seen = new Set(group.map(ep => ep.url));
            for (const ep of data.episodes) {
                if (!ep.name || !remoteMediaUrl(ep.url) || seen.has(ep.url)) continue;
                const item = {...ep, source: first.source, type: 'episode', poster: ep.poster || first.poster};
                if (groupKey(item) !== key) continue;
                group.push(item);
                seen.add(ep.url);
            }
            entry.expanded = true;
            updateGroup(entry);
        }
    }
    showChoices(group);
}

function showChoices(group) {
    if (group[0].type === 'movie') return showMovieChoices({group, title:titleMeta(group[0]).title});
    const title = group[0].collection || titleMeta(group[0]).title;
    state.activeItem = null;
    state.modalHistory = [];
    openModal(title);
    const label = document.createElement('h3');
    label.className = 'panel-label';
    label.textContent = `${group.length} ${tr('episodes','حلقة')} · ${sourceLabels[group[0].source]}`;
    dom.modalList.append(label);
    const sorted = [...group].sort((a, b) => a.episode - b.episode);
    // An episode opened from grouped search results has the same navigation
    // and back target as an episode opened from a full season.
    function openAt(index) {
        const item = sorted[index];
        const withPlaylist = ['sahid4u', 'wecima'].includes(item.source);
        const choice = withPlaylist ? {
            ...item, playlist: { episodes: sorted, index, openAt, seriesTitle: title }
        } : item;
        handleItemClick(choice, item.type);
        state.modalHistory.unshift(() => showChoices(group));
        dom.modalBackBtn.style.display = 'flex';
    }
    const rows = [];
    for (const [index, item] of sorted.entries()) {
        const row = document.createElement('div');
        row.className = 'choice';
        const open = document.createElement('button');
        open.className = 'list-item';
        const name = tr('Episode ','الحلقة ') + item.episode;
        open.innerHTML = `<span>${escapeHtml(name)}</span>${item.catalogue_only ? '<span class="size-tag">' + tr('Listing only','معلومات فقط') + '</span>' : icon('next')}`;
        open.onclick = () => openAt(index);
        row.append(open, saveButton(item));
        row.dataset.epSearch = (item.episode + ' ' + name + ' ' + item.name).toLowerCase();
        rows.push(row);
    }
    Downloads.seasonButton(sorted[0].source, sorted, () => showChoices(group), null, title);
    appendEpisodeFilter(dom.modalList, rows);
    dom.modalList.append(...rows);
}

// If there is only one provider in the Python build, retain its dedicated
// season navigation (including any server-side pagination).
function useSeriesGuide(entry) {
    if (entry.type !== 'series' || /^https?:\/\//i.test(state.query)) return false;
    if (typeof PublicPlayer !== 'undefined') return true;
    return entry.providers.size > 1 || entry.seasons.size > 1 ||
        entry.group.length > 1 && entry.group.some(row => row.type !== 'episode');
}

function showMovieChoices(entry) {
    state.activeItem = null;
    state.modalHistory = [];
    openModal(entry.title);
    const version = modalVersion;
    const back = () => showMovieChoices(entry);
    const heading = document.createElement('h3');
    heading.className = 'panel-label';
    heading.textContent = tr('Choose a source', 'اختر المصدر');
    dom.modalList.append(heading);
    const rows = new Map();
    function refresh() {
        if (version !== modalVersion) return;
        dom.modalTitle.textContent = entry.title;
        filmRatings.add(heading, {name:entry.title, type:'movie', year:entry.year ?? entry.group[0].year}, 'detail');
        const choices = [...entry.group].sort((a, b) => Number(!!a.catalogue_only) - Number(!!b.catalogue_only));
        const added = [];
        let lostFocus = false;
        for (const [item, {row}] of rows) {
            if (!choices.includes(item)) {
                if (row.contains(document.activeElement)) lostFocus = true;
                row.remove();
                rows.delete(item);
            }
        }
        for (const item of choices) {
            const name = sourceLabels[item.source];
            const {lang, year} = SearchTitles.parsed(item);
            const edition = lang === 'dubbed' ? tr('Dubbed','مدبلج') : lang ? tr('Subtitled','مترجم') : '';
            const site = catalogueHost(item);
            const info = edition || site;
            const number = choices.filter(a => a.source === item.source && SearchTitles.parsed(a).lang === lang);
            const variant = number.length > 1 ? tr('Version ','نسخة ') + (number.indexOf(item) + 1) : '';
            const unconfirmed = entry.year && !year ? tr('Year unknown','السنة غير معروفة') : '';
            const extra = [variant, unconfirmed].filter(Boolean);
            // Keep the edition label and URL intact. A bilingual title can
            // gain a confirmed alias as more providers finish searching.
            const {row, target} = rows.get(item) || {row:document.createElement('div'), target:{...item}};
            if (year && year === entry.year) target.ratingTitle = entry.title;
            row.dataset.edition = [name, edition, ...extra].filter(Boolean).join(' · ');
            const label = row.querySelector('.list-item span') || document.createElement('span');
            label.dir = 'auto';
            label.textContent = row.classList.contains('has-editions') ? row.dataset.edition :
                [name, info, ...extra].filter(Boolean).join(' · ');
            if (rows.has(item)) {
                for (const button of row.querySelectorAll('.movie-quality')) {
                    button.setAttribute('aria-label', row.dataset.edition + ' · ' + button.textContent);
                }
                continue;
            }
            row.className = 'choice';
            const open = document.createElement('button');
            open.className = 'list-item';
            open.innerHTML = item.catalogue_only ? '<span class="size-tag">' + tr('Listing only','معلومات فقط') + '</span>' : icon('next');
            open.prepend(label);
            open.onclick = () => {
                handleItemClick(target, target.type);
                state.modalHistory.unshift(back);
                dom.modalBackBtn.style.display = 'flex';
            };
            row.append(open, saveButton(target));
            const choice = {row, target};
            rows.set(item, choice);
            added.push(choice);
            dom.modalList.append(row);
        }
        if (added.length && typeof PublicPlayer !== 'undefined') {
            PublicPlayer.groupEditions(added.map(x => x.target), added.map(x => x.row), back);
        }
        if (lostFocus) (dom.modalList.querySelector('.choice .list-item') || dom.closeModal).focus();
    }
    entry.refresh = refresh;
    refresh();
}

function updateGroup(entry) {
    const {shell, group} = entry;
    if (!shell) return;
    const guide = useSeriesGuide(entry);
    const first = group[0];
    const open = shell.querySelector('.result-item');
    filmRatings.add(open.querySelector('.card-cover'), {name:entry.title, type:entry.type, year:entry.year}, 'card');
    if (entry.type === 'movie' && state.provider === 'all' && state.searching && !/^https?:\/\//i.test(state.query)) {
        // A viewer can open a cached hit while the other providers are still
        // responding. Any new choices join this same dialog.
        open.onclick = () => entry.group.length > 1 || state.searching ?
            openGroup(entry) : handleItemClick(first, first.type);
    }
    if (group.length === 1 && !guide) return;
    const info = shell.querySelector('.title-info');
    const title = entry.title;
    const episodes = !guide && first.type === 'episode';
    const count = entry.providers.size;
    const sources = [...entry.providers].map(source => sourceLabels[source] || sourceLabels.akwam);
    const sourceCount = count + tr(count === 1 ? ' source' : ' sources', count > 2 && count < 11 ? ' مصادر' : ' مصدر');
    const label = episodes && first.source === 'royaldrama' && !entry.expanded
        ? tr('View episodes','عرض الحلقات') : episodes ? group.length + tr(' episodes',' حلقة') : sourceCount;
    open.title = title;
    open.onclick = () => openGroup(entry);
    info.querySelector('strong').textContent = title;
    if (group.some(it => !it.catalogue_only)) info.querySelector('.catalogue-only')?.remove();
    const badge = open.querySelector('.provider-badge');
    badge.textContent = sources[0] + (sources.length > 1 ? ` +${sources.length - 1}` : '');
    badge.title = sources.join(', ');
    const metadata = info.querySelector('.metadata');
    metadata.replaceChildren();
    const add = (value, type = '') => {
        const line = document.createElement('span');
        line.className = type;
        line.textContent = value;
        metadata.append(line);
    };
    if (!episodes) {
        if (entry.year) add(entry.year);
        add(typeName(entry.type), 'type-badge');
    }
    if (guide && entry.seasons.size > 1) add(entry.seasons.size + tr(' seasons', ' مواسم'));
    else if (guide && entry.seasons.size === 1) add(tr('Season ', 'الموسم ') + [...entry.seasons][0]);
    if (!guide || count > 1) add(label);
    if (group.length > 1) {
        // Saving a choice must preserve its provider, season and URL.
        const save = shell.querySelector('.fav-toggle');
        if (save && save === document.activeElement) open.focus({preventScroll:true});
        if (save && save === state.lastFocus) state.lastFocus = open;
        save?.remove();
    }
    const artwork = group.filter(it => it.poster || it.thumbnail);
    const art = artwork.find(it => it.source === 'akwam') ||
        artwork.find(it => it.source !== 'royaldrama') || artwork[0];
    if (art && entry.art !== art) {
        fillPoster(open.querySelector('.poster'), art, artwork);
        entry.art = art;
    }
}

function renderResults(items) {
    if (typeof PublicPlayer === 'undefined') {
        for (const item of items) if (item.type === 'episode') groupKey(item);
    }
    // Reconcile the whole set when new release years arrive. A previously
    // undated hit can gain an exact match or become ambiguous between remakes.
    const previous = state.groups;
    const next = SearchTitles.group(state.results, state.query);
    const owners = new Map();
    for (const entry of previous.values()) for (const item of entry.group) owners.set(item, entry);
    // Late evidence may combine two already visible cards. Keep the object
    // referenced by the open dialog (including its player Back callback),
    // or the card a keyboard user is on, even if its former key disappears.
    const active = state.openResult || [...previous.values()].find(e => e.shell?.contains(document.activeElement));
    let destination;
    if (active && previous.get(active.key) === active && !next.has(active.key)) {
        const address = SearchTitles.address(active.group[0]);
        destination = [...next.values()].find(e => e.group.some(item => SearchTitles.address(item) === address));
    }
    const used = new Set();
    for (const [key, fresh] of next) {
        const entry = destination === fresh ? active : previous.get(key) || owners.get(fresh.group[0]);
        if (destination && entry === active && destination !== fresh) continue;
        if (!entry || used.has(entry) || previous.has(entry.key) && next.has(entry.key) && entry.key !== key) continue;
        used.add(entry);
        next.set(key, entry);
        if (entry.key === key && entry.group.length === fresh.group.length &&
            entry.group.every((row, i) => row === fresh.group[i])) continue;
        const oldShell = entry.shell;
        const rebuild = oldShell && (entry.group[0] !== fresh.group[0] ||
            fresh.group.length === 1 && entry.group.length > 1 || entry.year !== fresh.year);
        Object.assign(entry, fresh);
        if (rebuild) {
            // A late remake can separate the undated hit from this card.
            // Recreate the provider badge, save action, rating and target.
            const focused = oldShell.contains(document.activeElement);
            const restore = state.lastFocus && oldShell.contains(state.lastFocus);
            clearArtwork(oldShell);
            entry.shell = titleCard(entry.group[0], 'result-item');
            oldShell.replaceWith(entry.shell);
            const button = entry.shell.querySelector('.result-item');
            if (focused) button.focus({preventScroll:true});
            if (restore) state.lastFocus = button;
            entry.art = null;
        }
        updateGroup(entry);
        entry.refresh?.();
    }
    for (const old of previous.values()) {
        if (!old.shell || used.has(old)) continue;
        const merged = [...next.values()].find(entry => entry.group.includes(old.group[0]));
        if (merged && !merged.shell) {
            merged.shell = old.shell;
            updateGroup(merged);
        } else {
            clearArtwork(old.shell);
            old.shell.remove();
        }
    }
    state.groups = next;
    dom.resultsFilterBar.hidden = false;
    const available = new Set(state.results.map(item => item.type));
    for (const entry of next.values()) available.add(entry.type);
    for (const option of dom.filterType.options) {
        option.hidden = option.value !== 'all' && !available.has(option.value);
    }
    applyResultFilters(state.searchPage, true);
}

function renderFavorites() {
    clearArtwork(dom.favoritesList);
    dom.favoritesList.replaceChildren();
    dom.libraryFilter.hidden = dom.shareFavoritesBtn.hidden = !state.favorites.length;
    if (!state.favorites.length) {
        dom.favoritesList.innerHTML = `<div class="drawer-empty">${icon('save')}<h3>${tr('Your library is empty','مكتبتك فارغة')}</h3><p>${tr('Use the bookmark on a title to save it here.','اضغط على علامة الحفظ على أي فيلم أو مسلسل لإضافته هنا.')}</p></div>`;
        return;
    }
    const query = dom.libraryFilter.value.trim().toLocaleLowerCase();
    const matches = state.favorites.filter(item => item.name.toLocaleLowerCase().includes(query));
    if (!matches.length) {
        dom.favoritesList.innerHTML = `<div class="drawer-empty" role="status">${tr('No saved titles match your search.','مفيش أعمال محفوظة بالاسم ده.')}</div>`;
        return;
    }
    const nav = document.createElement('nav');
    const {rows, page} = pageItems(matches, nav, state.drawerPage, number => {
        state.drawerPage = number;
        renderFavorites();
        focusPage(dom.favoritesList);
    });
    state.drawerPage = page;
    dom.favoritesList.append(...rows.map((item, index) => titleCard(item, 'drawer-item', index)), nav);
}

function handleItemClick(item, type, playNow = false, fromDetails = false) {
    state.modalHistory = fromDetails ? [() => showFilmDetails(item)] : [];
    const pending = openItem(item, type, playNow);
    const active = state.activeItem;
    pending.then(() => {
        if (!fromDetails || playNow) return;
        const url = typeof PublicDirectory === 'undefined' ? item.url : PublicDirectory.title(item.source, item.url);
        if (state.activeItem?.url !== url) return;
        const files = dom.modalList.querySelector('details.downloads-section:not(.movie-sources)');
        if (files) {
            files.open = true;
            files.querySelector('summary')?.focus({preventScroll:true});
            files.scrollIntoView({block:'nearest'});
        }
    }).catch(() => {
        if (active !== state.activeItem) return;
        showModalLoading(false);
        titleUnavailable();
    });
}

function titleUnavailable(message = tr('Could not load this title.','تعذّر تحميل هذا العمل.')) {
    const item = state.activeItem;
    dom.modalTitle.textContent = item?.name || tr('Title unavailable','العمل غير متاح');
    dom.modalList.innerHTML = `<div class="unavailable"><p>${escapeHtml(message)}</p><div class="recovery"></div></div>`;
    if (!item) return;
    const actions = dom.modalList.querySelector('.recovery');
    const match = item.source !== 'akwam' && featuredMatch(item);
    if (match && ((item.slug && item.slug === match.wecima) || titleMeta(item).year === match.year)) {
        const open = document.createElement('button');
        open.className = 'btn-primary';
        open.textContent = match.type === 'series' ? tr('View episodes on Akwam','عرض الحلقات على أكوام') : tr('Watch on Akwam','شاهد على أكوام');
        open.onclick = () => handleItemClick(match, match.type, true);
        actions.append(open);
    }
    const addLink = (url, label) => {
        const link = document.createElement('a');
        link.href = url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.className = 'btn-secondary';
        link.textContent = label + ' ↗';
        actions.append(link);
    };
    const url = remoteMediaUrl(item.url);
    if (url) addLink(url, tr('Open ','فتح ') + (sourceLabels[item.source] || tr('original','المصدر')));
    if (item.source === 'egydead' && /^https:\/\/t\.me\/egydead2\/\d+$/.test(item.announcement_url)) {
        addLink(item.announcement_url, tr('View announcement','عرض الإعلان'));
    }
    const search = otherSourcesButton(item);
    if (actions.querySelector('.btn-primary')) search.className = 'btn-secondary';
    actions.append(search);
}

function otherSourcesButton(item) {
    const button = document.createElement('button');
    button.className = 'btn-primary';
    button.textContent = tr('Find other sources','البحث في مصادر أخرى');
    button.onclick = () => {
        closeModal();
        selectSource('all');
        const title = item.playlist?.seriesTitle || titleMeta(item).title;
        dom.searchInput.value = item.searchQuery || title.replace(/[\s·]+(?:الحلقة|الموسم|الحلقه|season|episode)\s+.*/i,'');
        syncClearBtn();
        doSearch();
    };
    return button;
}

async function openItem(item, type, playNow) {
    state.activeItem = { ...item, type };
    if (item.catalogue_only) {
        openModal(item.name);
        titleUnavailable(tr('This listing opens on ','العمل متاح على ') + sourceLabels[item.source] + tr('. You may need to verify your browser there.','. ممكن تحتاج تأكيد المتصفح هناك.'));
        return;
    }
    if (item.source === 'egydead') {
        return handleEgyDeadClick(item);
    } else if (item.source === 'wecima') {
        return handleWecimaClick(item);
    } else if (item.source === 'faselhd') {
        return handleFaselhdClick(item);
    } else if (item.source === 'sahid4u') {
        return handleSahid4uClick(item);
    } else if (item.source === 'royaldrama') {
        return handleRoyaldramaClick(item);
    } else {
        return handleAkwamClick(item, type, playNow);
    }
}

// ============================================================
//  AKWAM flow
// ============================================================
async function handleAkwamClick(item, type, playNow = false, cached = null) {
    if (type === 'series') {
        openModal(item.name, state.modalHistory.length > 0);
        showModalLoading(!cached);
        const data = cached || await loadModal(apiGetEpisodes(item.url));
        if (!data) return;
        state.currentEpisodes = data.episodes || [];
        showModalLoading(false);

        if (!state.currentEpisodes.length) {
            titleUnavailable(tr('No episodes available for this series.','مفيش حلقات متاحة للمسلسل ده.'));
            return;
        }
        const currentViewRenderer = () => {
            state.activeItem = { ...item, type };
            return handleAkwamClick(item, type, false, data);
        };

        showSeasonEpisodes('akwam', state.currentEpisodes, currentViewRenderer,
            (ep, quality) => handleQualitySelect(ep.url, quality));
    } else {
        return handleQualitySelect(item.url, playNow);
    }
}

async function findMovieStream(movie) {
    // Full MP4 files can require several megabytes of index data before the
    // browser can play anything. Look for a segmented edition of this film.
    const {title, year} = titleMeta(movie);
    if (!/^\d{4}$/.test(year)) return null;
    const key = movieKey(title);
    if (!key) return null;
    const controller = new AbortController();
    movieLookup = controller;
    const timer = setTimeout(() => controller.abort(), 7500);
    try {
        const {results} = await egyDeadSearch(key, controller.signal);
        const matches = results.filter(row => row.type === 'movie' && !row.catalogue_only &&
            String(row.year) === String(year) && movieKey(row.name) === key && egyDeadLink(row.url) &&
            !row.url.includes('/season/'));
        if (matches.length !== 1) return null;
        const match = {...matches[0], url:egyDeadLink(matches[0].url)};
        const data = await egyDeadGetWatch(match.url, controller.signal);
        if (!data.title || movieKey(data.title) !== key) return null;
        const server = data.servers?.find(s => /^https:\/\/egybestvid\.com\/embed-[\w-]{1,128}\.html$/.test(s.url));
        if (!server) return null;
        return {
            item: {...match, name: movie.name, source: 'egydead'},
            server: {name: 'EgyDead', url: server.url}
        };
    } catch {
        return null;
    } finally {
        clearTimeout(timer);
        if (movieLookup === controller) movieLookup = null;
    }
}

function addQualityButton(tools) {
    const button = document.createElement('button');
    button.className = 'btn-secondary btn-sm';
    button.textContent = tr('Change quality','تغيير الجودة');
    button.onclick = () => dom.modalBackBtn.click();
    tools.prepend(button);
    return button;
}

function playMovieStream(movie, stream, resumeAt, qualities = null, automatic = false) {
    openModal(movie.name, true);
    const version = modalVersion;
    state.activeItem = stream.item;
    state.modalHistory.push(position => {
        state.activeItem = movie;
        return handleQualitySelect(movie.url, false, qualities, position || resumeAt, stream);
    });
    const tryAkwam = () => {
        if (version !== modalVersion) return;
        state.modalHistory.pop();
        state.activeItem = movie;
        showToast(tr('The stream didn’t start. Trying Akwam…','تعذّر التشغيل. بنجرّب أكوام…'));
        // Skip the homepage lookup on retry so we cannot loop back here.
        handleQualitySelect(movie.url, true, qualities, resumeAt);
    };
    renderWatchPanel('egyDead', stream.item, {
        title: movie.name + ' · EgyDead', servers: [stream.server], resumeAt,
        startupFallback: automatic ? tryAkwam : null
    });
    addQualityButton(dom.modalList.querySelector('.player-resolve-tools'));
}

async function offerMovieStream(movie, stream, onSelect) {
    // Reserve the top row so a late result cannot push a file out from under a click.
    const row = document.createElement('button');
    row.className = 'list-item stream-choice';
    row.disabled = true;
    row.textContent = tr('Checking stream…','جارٍ فحص الفيديو…');
    dom.modalList.append(row);
    const alternative = stream || await findMovieStream(movie);
    if (!row.isConnected) return false;
    if (!alternative) {
        row.remove();
        return false;
    }
    row.disabled = false;
    row.innerHTML = `<span class="quality-tag">${icon('play')}Stream on EgyDead</span><span class="size-tag">Quick start</span>`;
    row.onclick = () => onSelect(alternative);
    showModalLoading(false);
    return true;
}

async function handleQualitySelect(url, autoPlay = false, cached = null, resumeAt = 0, stream = null) {
    Downloads.prepareAkwam();
    openModal(state.activeItem?.name || tr('Select quality','اختر الجودة'), state.modalHistory.length > 0);
    const version = modalVersion;
    const item = state.activeItem;
    const connection = navigator.connection;
    const automatic = autoPlay === 'auto' && !connection?.saveData;
    showModalLoading(!cached || automatic);
    if (automatic) {
        // Fetch the local player in parallel with metadata, never two videos.
        if (window.MediaSource) loadHlsLibrary().catch(() => {});
        const alternative = await findMovieStream(item);
        if (version !== modalVersion) return;
        if (alternative) return playMovieStream(item, alternative, resumeAt, cached, true);
    }
    // Keep explicit provider searches and episodes on the selected provider.
    // A homepage movie can offer its stream even while Akwam is unavailable.
    let data = cached;
    const option = !autoPlay && item?.type === 'movie' && allPicks.some(p => p.url === url)
        ? offerMovieStream(item, stream, alternative => playMovieStream(item, alternative, resumeAt, data))
        : null;
    if (!data) data = await loadModal(apiGetQualities(url), {qualities: []});
    if (version !== modalVersion) return;
    if (!data) return;
    if (!data.qualities?.length) {
        if (await option || version !== modalVersion) return;
        titleUnavailable(tr('No video qualities are available from this source.','المصدر ده مفيهوش جودة متاحة للتشغيل.'));
        return;
    }
    const smaller = data.qualities.find(q => q.quality === '480p');
    const select = q => {
        let lastPosition = resumeAt;
        state.modalHistory.push(position => handleQualitySelect(url, false, data, position || lastPosition));
        const useSmaller = smaller && parseInt(q.quality, 10) > 480 && (position => {
            lastPosition = position || lastPosition;
            return resolveFinalUrl(smaller, lastPosition);
        });
        return resolveFinalUrl(q, resumeAt, useSmaller);
    };
    if (autoPlay) {
        const previous = data.qualities.find(q => q.quality === autoPlay);
        if (previous) return select(previous);
        return select(smaller || data.qualities.find(q => q.quality === '720p') || data.qualities[0]);
    }
    const heading = document.createElement('h3');
    heading.className = 'panel-label';
    heading.textContent = tr('Select quality · Akwam','اختر الجودة · أكوام');
    if (resumeAt > 0) {
        const minutes = Math.floor(resumeAt / 60);
        const seconds = String(Math.floor(resumeAt % 60)).padStart(2, '0');
        heading.textContent += ' · Resume at ' + minutes + ':' + seconds;
    }
    dom.modalList.append(heading);
    Downloads.qualityMenu(data.qualities, select, item?.name || 'video');
}

async function resolveFinalUrl(choice, resumeAt, useSmaller) {
    openModal(tr('Preparing video…','جارٍ تجهيز الفيديو…'), state.modalHistory.length > 0);
    showModalLoading(true);
    const page = choice.download_url || choice.watch_url || choice.link_id;
    const link = /^https?:/i.test(page) ? page : 'https://' + page;
    const active = state.activeItem;
    const version = modalVersion;
    // Keep the selected edition for both a browser URL and its range fallback.
    const file = Downloads.akwamPath(choice);
    const data = file ? {} : await apiResolve(link).catch(() => ({}));
    if (version !== modalVersion) return;
    showModalLoading(false);
    const media = remoteMediaUrl(data.url, link);
    const item = { ...active, name: [active?.name, choice.quality].filter(Boolean).join(' · ') };
    renderWatchPanel('akwam', item, {
        resumeAt, quality: choice.quality,
        direct_urls: media ? [media] : [],
        servers: file ? [{url: choice.watch_url || link, name: 'Akwam · ' + choice.quality}]
            : !media && choice.watch_url ? [{url: choice.watch_url, name: 'Watch'}] : [],
        filePath: file
    });
    const tools = dom.modalList.querySelector('.player-resolve-tools');
    if (tools && state.modalHistory.length) {
        const quality = addQualityButton(tools);
        if (useSmaller && !media) {
            const lower = document.createElement('button');
            lower.className = 'btn-primary btn-sm lower-quality';
            lower.hidden = !!file;
            lower.textContent = tr('Switch to 480p','تبديل إلى 480p');
            lower.onclick = () => useSmaller(dom.modalList.querySelector('video')?.currentTime);
            quality.after(lower);
        }
    }
    if (file && tools) {
        const copy = document.createElement('button');
        copy.className = 'btn-secondary btn-sm';
        copy.textContent = tr('Copy video link','نسخ رابط الفيديو');
        copy.onclick = () => Downloads.copy(Downloads.fileLink(file, item.name), tools);
        tools.append(copy);
    }
}

function renderSeasons(seasons, returnToSeasons, onSelect) {
    const parent = state.activeItem;
    seasons.forEach((season, index) => {
        const row = document.createElement('button');
        row.type = 'button';
        row.className = 'list-item';
        const label = season.name || 'Season ' + (season.season_number || index + 1);
        const count = season.episodes?.length;
        row.innerHTML = `<span dir="auto">${escapeHtml(label)}</span>
            <span class="size-tag">${count ? count + (count === 1 ? ' episode' : ' episodes') : ''}${icon('next')}</span>`;
        row.onclick = () => {
            state.modalHistory.push(() => {
                state.activeItem = parent;
                returnToSeasons();
            });
            onSelect(season);
        };
        dom.modalList.append(row);
    });
}

function showSeasonEpisodes(source, episodes, returnToList, play, pagination = null) {
    const parent = state.activeItem;
    // Next and previous replace the current episode. Back always returns to
    // the list, even after several changes of episode or video quality.
    const history = [...state.modalHistory, () => {
        state.activeItem = parent;
        returnToList();
    }];
    function openAt(index, quality) {
        const ep = episodes[index];
        const number = ep.episode || ep.number || index + 1;
        const name = source === 'akwam' ? parent.name + ' · Episode ' + number :
            ep.title || ep.name || 'Episode ' + number;
        state.modalHistory = history.slice();
        state.activeItem = {
            source, type: 'episode', name, url: ep.url, slug: ep.slug, post_id: ep.post_id || ep.id,
            playlist: { episodes, index, openAt, pagination, seriesTitle: titleMeta(parent).title }
        };
        play(state.activeItem, quality);
    }
    Downloads.seasonButton(source, episodes, returnToList, pagination);
    renderEpisodeList(dom.modalList, episodes, (_, index) => openAt(index));
}

function renderEpisodeList(container, episodes, onSelect) {
    const listWrap = document.createElement('div');
    listWrap.className = 'episodes-grid';
    const rows = episodes.map((ep, idx) => {
        const number = ep.episode || ep.number || idx + 1;
        const label = String(ep.title || ep.name || `Episode ${number}`).replace(/\s+(?:وال)?[اأ]ل[اأ]خير[ةه]$/, '');
        const row = document.createElement('button');
        row.type = 'button';
        row.className = 'list-item episode-item';
        row.dataset.epSearch = `${number} ${label}`.toLowerCase();
        row.innerHTML = `<span class="ep-row-main"><span class="ep-num-badge">${escapeHtml(String(number).padStart(2, '0'))}</span><span class="ep-row-title" dir="auto">${escapeHtml(label)}</span></span><span class="size-tag" aria-hidden="true">▶</span>`;
        if (ep.poster) row.querySelector('.ep-row-main').prepend(poster(ep));
        row.onclick = () => onSelect(ep, idx);
        listWrap.appendChild(row);
        return row;
    });
    appendEpisodeFilter(container, rows);
    container.appendChild(listWrap);
}

function appendEpisodeFilter(container, rows) {
    if (rows.length > 12) {
        const bar = document.createElement('div');
        bar.className = 'episode-filter-bar';
        const input = document.createElement('input');
        input.type = 'search';
        input.className = 'episode-filter-input';
        input.placeholder = tr(`Filter ${rows.length} episodes…`, `ابحث في ${rows.length} حلقة…`);
        input.setAttribute('aria-label', tr('Filter episodes','تصفية الحلقات'));
        const count = document.createElement('span');
        count.className = 'episode-filter-count';
        count.textContent = `${rows.length}/${rows.length}`;
        input.addEventListener('input', () => {
            const q = input.value.trim().toLowerCase();
            let shown = 0;
            rows.forEach(r => {
                const match = !q || r.dataset.epSearch.includes(q);
                r.style.display = match ? '' : 'none';
                if (match) shown++;
            });
            count.textContent = `${shown}/${rows.length}`;
        });
        bar.append(input, count);
        container.appendChild(bar);
    }
}

// ============================================================
//  EGYDEAD flow
// ============================================================
async function handleEgyDeadClick(item) {
    state.modalHistory = [];
    switch (item.type) {
        case 'movie':
        case 'episode':
            await egyDeadShowWatch(item);
            break;
        case 'series':
        case 'collection':
            await egyDeadShowSeasons(item);
            break;
        case 'season':
            await egyDeadShowEpisodes(item);
            break;
        default:
            await egyDeadShowWatch(item);
    }
}

async function egyDeadShowSeasons(item, cached = null) {
    openModal(`${item.name}`, false);
    showModalLoading(!cached);
    const data = cached || await loadModal(egyDeadGetList(item.url, 'seasons'));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    if (!seasons.length && data.next_offset == null) {
        // No seasons page – treat as direct watchable
        await egyDeadShowWatch(item);
        return;
    }

    dom.modalTitle.innerText = item.name + ' — Seasons';
    renderSeasons(seasons, () => egyDeadShowSeasons(item, data), season => {
        egyDeadShowEpisodes({...season, seriesTitle:item.name});
    });
    appendEgyDeadMore(item, data, 'seasons', egyDeadShowSeasons);
}

async function egyDeadShowEpisodes(item, cached = null) {
    openModal(`${item.name}`, state.modalHistory.length > 0);
    showModalLoading(!cached);
    const data = cached || await loadModal(egyDeadGetList(item.url, 'episodes'));
    if (!data) return;
    showModalLoading(false);

    const episodes = data.episodes || [];
    dom.modalTitle.innerText = item.seriesTitle ? `${item.seriesTitle} · ${item.name}` : `${item.name} — Episodes`;

    if (!episodes.length && data.next_offset == null) {
        titleUnavailable(tr('No episodes were available for this season.','مفيش حلقات متاحة للموسم ده.'));
        return;
    }

    showSeasonEpisodes('egydead', episodes, () => egyDeadShowEpisodes(item, data), egyDeadShowWatch, {
        hasMore: () => Number.isInteger(data.next_offset),
        cursor: () => data.next_offset,
        partial: () => data.partial,
        load: signal => extendEgyDeadList(item, data, 'episodes', signal)
    });
    appendEgyDeadMore(item, data, 'episodes', egyDeadShowEpisodes);
}

async function extendEgyDeadList(item, data, collection, signal) {
    const version = modalVersion;
    const page = await egyDeadGetList(item.url, collection, data.next_offset, signal);
    if (version !== modalVersion) return;
    const key = collection === 'seasons' ? 'season_number' : 'episode';
    // The list and the player share the array so Back includes newly loaded episodes.
    const rows = data[collection];
    const seen = new Set(rows.map(row => row.url));
    const added = [];
    for (const row of page[collection]) {
        if (seen.has(row.url)) continue;
        seen.add(row.url);
        added.push(row);
    }
    rows.push(...added);
    rows.sort((a,b) => a[key] - b[key]);
    data.next_offset = page.next_offset;
    data.partial = page.partial;
    return added;
}

function appendEgyDeadMore(item, data, collection, showList) {
    if (!Number.isInteger(data.next_offset)) return;
    const more = document.createElement('button');
    more.type = 'button';
    more.className = 'btn-secondary catalogue-more';
    more.textContent = (data.partial ? 'Retry missing ' : 'Load more ') + collection;
    more.onclick = async () => {
        const version = modalVersion;
        more.disabled = true;
        more.textContent = 'Loading ' + collection + '…';
        try {
            const added = await extendEgyDeadList(item, data, collection);
            if (!added || version !== modalVersion) return;
            const filter = dom.modalList.querySelector('.episode-filter-input')?.value;
            const scroll = dom.modalList.scrollTop;
            showList(item, data);
            const renderedVersion = modalVersion;
            const input = dom.modalList.querySelector('.episode-filter-input');
            if (input && filter) {
                input.value = filter;
                input.dispatchEvent(new Event('input'));
            }
            const buttons = dom.modalList.querySelectorAll('.list-item');
            const target = added.map(row => buttons[data[collection].indexOf(row)]).find(row => row && !row.style.display)
                || dom.modalList.querySelector('.catalogue-more') || input || buttons[buttons.length - 1];
            requestAnimationFrame(() => {
                if (modalVersion !== renderedVersion) return;
                dom.modalList.scrollTop = scroll;
                target?.focus();
            });
        } catch {
            if (version !== modalVersion) return;
            more.disabled = false;
            more.textContent = 'Retry loading ' + collection;
        }
    };
    dom.modalList.append(more);
}

async function egyDeadShowWatch(item) {
    openModal(tr('Loading…','جارٍ التحميل…'), state.modalHistory.length > 0, false);
    showModalLoading(true);
    const data = await loadModal(egyDeadGetWatch(item.url));
    if (!data) return;
    showModalLoading(false);
    renderWatchPanel('egyDead', item, data);
}

// ============================================================
//  FASELHD flow
// ============================================================
async function handleFaselhdClick(item) {
    state.modalHistory = [];
    if (item.type === 'series') {
        await faselhdShowSeries(item);
    } else {
        await faselhdShowDetail(item);
    }
}

async function faselhdShowSeries(item, cached = null) {
    openModal(item.name, false);
    showModalLoading(!cached);
    const slug = item.slug || new URL(item.url).pathname.split('/').filter(Boolean).pop();
    const data = cached || await loadModal(faselhdSeries(slug));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    if (seasons.length === 0 || data.type === 'movie') {
        await faselhdShowDetail(item);
        return;
    }

    dom.modalTitle.innerText = `${item.name} — Seasons`;
    renderSeasons(seasons, () => faselhdShowSeries(item, data), season => faselhdShowEpisodes(item, season));
}

async function faselhdShowEpisodes(seriesItem, season) {
    openModal(`Season ${season.number || season.name}`, state.modalHistory.length > 0);
    showModalLoading(true);

    const episodes = season.episodes || [];
    showModalLoading(false);

    dom.modalTitle.innerText = `${seriesItem.name} — ${season.name}`;

    if (episodes.length === 0) {
        titleUnavailable(tr('No episodes were available for this season.','مفيش حلقات متاحة للموسم ده.'));
        return;
    }

    showSeasonEpisodes('faselhd', episodes, () => faselhdShowEpisodes(seriesItem, season), faselhdShowDetail);
}

async function faselhdShowDetail(item) {
    openModal(tr('Loading…','جارٍ التحميل…'), state.modalHistory.length > 0);
    showModalLoading(true);

    let detail;
    const postId = item.post_id || item.id;
    const current = remoteMediaUrl(item.url) && new URL(item.url).hostname === 'faselhd.online';
    const slug = current ? item.slug || new URL(item.url).pathname.split('/').filter(Boolean).pop()
        : isFaselMovie(item.url) ? item.url : '';
    if (postId || slug) {
        detail = await loadModal(faselhdPostDetail(postId || 0, slug));
    } else {
        const searchRes = await loadModal(faselhdSearch(item.name));
        if (!searchRes) return;
        const found = (searchRes.results || []).find(r => r.url === item.url || r.name === item.name);
        if (!found) return titleUnavailable();
        detail = await loadModal(faselhdPostDetail(found.post_id || found.id || 0, found.slug));
    }
    if (!detail) return;
    if (!detail.servers?.length && isFaselMovie(detail.public_listing)) {
        const archive = await loadModal(faselhdPostDetail(0, detail.public_listing));
        if (!archive) return;
        detail = archive;
        item = { ...item, ...archive, post_id: 0 };
    }
    showModalLoading(false);
    renderWatchPanel('faselhd', { ...item, url: detail.url || item.url }, detail);
}

// ============================================================
//  WECIMA flow
// ============================================================
async function handleWecimaClick(item) {
    state.modalHistory = [];
    if (item.type === 'series') {
        await wecimaShowSeries(item);
    } else {
        await wecimaShowDetail(item);
    }
}

async function wecimaShowSeries(item, cached = null) {
    openModal(item.name, false);
    showModalLoading(!cached);
    const hits = [...(item.searchEpisodes || [])].sort((a, b) => a.episode - b.episode);
    const data = cached || await loadModal(wecimaSeries(item.url).catch(error => {
        if (hits.length) return { episodes: hits };
        throw error;
    }));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    const episodes = data.episodes?.length ? data.episodes : hits;
    const postId = data.post_id;

    // If single season with episodes already on page, show them directly
    if (seasons.length <= 1 && episodes.length > 0) {
        await wecimaShowEpisodes(item, seasons[0] || {}, episodes);
        return;
    }

    if (seasons.length === 0) {
        await wecimaShowDetail(item);
        return;
    }

    dom.modalTitle.innerText = `${item.name} — Seasons`;
    renderSeasons(seasons, () => wecimaShowSeries(item, data),
        season => wecimaShowEpisodes(item, season, season.episodes, postId));
}

async function wecimaShowEpisodes(seriesItem, season, preloadedEpisodes, postId) {
    openModal(season.name || seriesItem.name, state.modalHistory.length > 0);
    showModalLoading(true);

    let episodes = preloadedEpisodes || [];

    // Load episodes via AJAX if not preloaded
    if (episodes.length === 0 && postId) {
        const data = await loadModal(wecimaEpisodes(postId, season.season_number));
        if (!data) return;
        episodes = data.episodes || [];
    }

    showModalLoading(false);
    dom.modalTitle.innerText = season.season_number ? `${seriesItem.name} — S${season.season_number}` : seriesItem.name;

    if (episodes.length === 0) {
        titleUnavailable(tr('No episodes were available for this season.','مفيش حلقات متاحة للموسم ده.'));
        return;
    }

    showSeasonEpisodes('wecima', episodes,
        () => wecimaShowEpisodes(seriesItem, season, episodes, postId), wecimaShowDetail);
}

async function wecimaShowDetail(item) {
    openModal(tr('Loading…','جارٍ التحميل…'), state.modalHistory.length > 0);
    showModalLoading(true);
    const data = await loadModal(wecimaDetail(item.url));
    if (!data) return;
    showModalLoading(false);

    renderWatchPanel('wecima', item, data);
}

// ============================================================
//  SAHID4U flow
// ============================================================
async function handleSahid4uClick(item) {
    state.modalHistory = [];
    if (item.type === 'series') {
        await sahid4uShowSeasons(item);
    } else {
        await sahid4uShowWatch(item);
    }
}

async function sahid4uShowSeasons(item, cached = null) {
    openModal(item.name, false);
    showModalLoading(!cached);
    const data = cached || await loadModal(sahid4uGetSeasons(item.url));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    if (seasons.length === 0) {
        await sahid4uShowWatch(item);
        return;
    }

    dom.modalTitle.innerText = `${item.name} — Seasons`;
    renderSeasons(seasons, () => sahid4uShowSeasons(item, data),
        season => sahid4uShowEpisodes(season, season.episodes?.length ? season : null));
}

async function sahid4uShowEpisodes(seasonItem, cached = null) {
    openModal(`${seasonItem.name}`, state.modalHistory.length > 0);
    showModalLoading(!cached);
    const data = cached || await loadModal(sahid4uGetEpisodes(seasonItem.url));
    if (!data) return;
    showModalLoading(false);

    const episodes = data.episodes || [];
    dom.modalTitle.innerText = [state.activeItem?.name, seasonItem.name].filter(Boolean).join(' · ');

    if (episodes.length === 0) {
        titleUnavailable(tr('No episodes were available for this season.','مفيش حلقات متاحة للموسم ده.'));
        return;
    }

    showSeasonEpisodes('sahid4u', episodes, () => sahid4uShowEpisodes(seasonItem, data), sahid4uShowWatch);
}

async function sahid4uShowWatch(item) {
    openModal(tr('Loading…','جارٍ التحميل…'), state.modalHistory.length > 0);
    showModalLoading(true);

    const data = await loadModal(sahid4uGetWatchDownload(item.url));
    if (!data) return;
    showModalLoading(false);

    renderWatchPanel('sahid4u', item, data);
}

// ============================================================
//  ROYAL-DRAMA flow
// ============================================================
async function royaldramaSearch(q) {
    const res = await fetch(`/api/royaldrama/search?q=${encodeURIComponent(q)}`);
    const data = await readResponse(res);
    return data.results || [];
}
async function royaldramaHome() {
    const res = await fetch('/api/royaldrama/home');
    const data = await readResponse(res);
    return (data.items || []).map(r => ({ ...r, source: 'royaldrama' }));
}
async function royaldramaBrowseSeries(page = 1) {
    const res = await fetch(`/api/royaldrama/series?page=${page}`);
    const data = await readResponse(res);
    return (data.items || []).map(r => ({ ...r, source: 'royaldrama' }));
}
async function royaldramaBrowseMovies(page = 1) {
    const res = await fetch(`/api/royaldrama/movies?page=${page}`);
    const data = await readResponse(res);
    return (data.items || []).map(r => ({ ...r, source: 'royaldrama' }));
}
async function royaldramaBrowseEpisodes(page = 1) {
    const res = await fetch(`/api/royaldrama/episodes?page=${page}`);
    const data = await readResponse(res);
    return (data.items || []).map(r => ({ ...r, source: 'royaldrama' }));
}
async function royaldramaBrowseCategory(slug, page = 1) {
    const res = await fetch(`/api/royaldrama/category?slug=${slug}`);
    const data = await readResponse(res);
    return (data.items || []).map(r => ({ ...r, source: 'royaldrama' }));
}
async function royaldramaDetail(url, signal) {
    const res = await fetch(`/api/royaldrama/detail?url=${encodeURIComponent(url)}`, { signal });
    return readResponse(res);
}

async function handleRoyaldramaClick(item) {
    state.modalHistory = [];
    await royaldramaShowDetail(item);
}

function royalEpisodes(data) {
    const episodes = (data.episodes || []).filter(ep => ep.name && remoteMediaUrl(ep.url)).map(ep => {
        const item = { ...ep, source: 'royaldrama', type: 'episode' };
        groupKey(item);
        return item;
    });
    if (episodes.every(ep => ep.episode)) episodes.sort((a,b) => a.episode - b.episode);
    return episodes;
}

async function royaldramaShowDetail(item, cached) {
    state.activeItem = { ...item, source: 'royaldrama' };
    openModal(item.name || 'Royal Drama', state.modalHistory.length > 0);
    showModalLoading(!cached);
    const data = cached || await loadModal(royaldramaDetail(item.url));
    if (!data) return;
    showModalLoading(false);

    const episodes = royalEpisodes(data);
    if (item.type !== 'episode' && data.type === 'series' && episodes.length) {
        dom.modalTitle.textContent = data.metadata?.name || item.name;
        Downloads.seasonButton('royaldrama', episodes, () => royaldramaShowDetail(item, data));
        renderEpisodeList(dom.modalList, episodes, ep => {
            state.modalHistory.push(() => royaldramaShowDetail(item, data));
            royaldramaShowDetail(ep);
        });
        return;
    }

    const idx = episodes.findIndex(ep => ep.url === item.url);
    renderWatchPanel('royaldrama', item, data);
    renderEpisodeNavigation(episodes, idx, index => royaldramaShowDetail(episodes[index]));
    if (episodes.length) Downloads.seasonButton('royaldrama', episodes, () => royaldramaShowDetail(item, data),
        null, episodes[0].collection || item.name, dom.modalList.querySelector('.watch-container'));
}

function renderEpisodeNavigation(episodes, idx, openAt, pagination = null) {
    const current = episodes[idx];
    if (!current || (episodes.length < 2 && !pagination?.hasMore())) return;
    const navigation = document.createElement('div');
    navigation.className = 'episode-nav';
    const label = document.createElement('span');
    label.className = 'ep-nav-title';
    label.textContent = tr('Episode ','الحلقة ') + (current.episode || current.number || idx + 1);
    const step = (name, delta) => {
        const next = episodes[idx + delta];
        const button = document.createElement('button');
        button.className = 'server-btn';
        button.textContent = name;
        button.disabled = !next;
        if (next) button.onclick = () => openAt(episodes.indexOf(current) + delta);
        else if (delta === 1 && pagination?.hasMore()) {
            button.disabled = false;
            button.onclick = async () => {
                const version = modalVersion;
                button.disabled = true;
                button.textContent = tr('Loading…','جارٍ التحميل…');
                try {
                    await pagination.load();
                    if (version !== modalVersion) return;
                    const following = episodes.indexOf(current) + 1;
                    if (episodes[following]) return openAt(following);
                    button.disabled = !pagination.hasMore();
                    button.textContent = button.disabled ? 'Next' : tr('Retry','إعادة المحاولة');
                    if (button.disabled) showToast(tr('No later episodes are available.','مفيش حلقات تالية متاحة.'));
                } catch {
                    if (version !== modalVersion) return;
                    button.disabled = false;
                    button.textContent = tr('Retry','إعادة المحاولة');
                }
            };
        }
        return button;
    };
    navigation.append(step('Previous', -1), label, step('Next', 1));
    dom.modalList.querySelector('.watch-container').prepend(navigation);
}

// ============================================================
//  Search dispatcher
// ============================================================
async function readResponse(response) {
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    return response.json();
}

let searchVersion = 0;

const searches = {
    akwam: apiSearch,
    egydead: query => egyDeadSearch(query),
    wecima: wecimaSearch,
    faselhd: faselhdSearch,
    sahid4u: sahid4uSearch,
    royaldrama: royaldramaSearch
};

function egyDeadLink(query) {
    if (!/^https:\/\/(?:www\.)?egydead\.ca\/titles\//i.test(query)) return '';
    try {
        const path = new URL(query).pathname;
        if (/^\/titles\/\d+\/[\w%-]+(?:\/season\/\d+(?:\/episode\/\d+)?)?\/?$/.test(path)) {
            return 'https://egydead.ca' + path;
        }
    } catch {}
    return '';
}

function catalogueLink(query) {
    try {
        const url = new URL(query);
        if (url.protocol !== 'https:' || url.username || url.password || url.port) return null;
        const path = decodeURIComponent(url.pathname);
        if (wecimaOrigins.has(url.hostname) && path === '/watch.php' &&
                /^\?vid=[\w-]{1,64}$/.test(url.search) && !url.hash) {
            url.hostname = wecimaOrigins.get(url.hostname);
            return {source:'wecima', url:url.href};
        }
        if (url.host === 'shahid4u.fans' && /^\/(?:series\/|مشاهدة-|فيلم-|مسلسل-)[^/]+\/?$/u.test(path)) {
            return {source:'sahid4u', url:url.origin + url.pathname};
        }
        if (isFaselMovie(url.origin + url.pathname)) return {source:'faselhd', url:url.origin + url.pathname};
        if (url.host === 'faselhd.online' && /^\/(?:مسلسل|فيلم|انمي|أنمي|برنامج)-[^/]+\/?$/u.test(path)) {
            return {source:'faselhd', url:url.origin + url.pathname};
        }
    } catch { /* A normal text search. */ }
    return null;
}

function sourceSearchUrl(source, query, type) {
    const linked = catalogueLink(query);
    if (linked?.source === source) return linked.url;
    const q = encodeURIComponent(query);
    return {
        akwam: AkwamWorker.titleLink(query) || `https://akwam.ss/search?q=${q}&section=${type}`,
        egydead: egyDeadLink(query) || `https://egydead.ca/search/${q}`,
        sahid4u: `https://shahid4u.fans/filtering/?keywords=${q}`,
        wecima: `https://${wecimaSites[0]}/search.php?keywords=${q}`,
        faselhd: `https://faselhd.online/search?q=${q}`,
        royaldrama: 'https://w13.royal-drama.com/home16'
    }[source];
}

async function searchSource(provider, query, type) {
    let timer;
    try {
        const data = await Promise.race([
            searches[provider](query, type),
            new Promise((_, reject) => {
                timer = setTimeout(() => reject(new Error('Search timed out')), provider === 'sahid4u' ? 29000 : 20000);
            })
        ]);
        const items = Array.isArray(data) ? data : data.results;
        if (!Array.isArray(items)) throw new Error('Invalid search response');
        const results = items.filter(item => typeof item?.name === 'string' && item.name && remoteMediaUrl(item.url)).map(item => ({
            ...item, source: provider, type: provider === 'akwam' ? type : item.type || 'movie',
            post_id: item.post_id ?? item.id
        }));
        if (typeof PublicPlayer !== 'undefined' || provider !== 'wecima' || /الحلق[ةه]|\bepisode\b/i.test(query)) return results;

        // Show each complete season once. Keep matching episode hits as a
        // fallback if the season page cannot be loaded.
        const series = new Map(results.filter(item => item.type === 'series' && catalogueHost(item))
            .map(item => [titleMeta(item).title, item]));
        return results.filter(item => {
            if (item.type !== 'episode') return true;
            groupKey(item);
            const parent = series.get(item.collection);
            if (!parent || catalogueHost(parent) !== catalogueHost(item)) return true;
            (parent.searchEpisodes ||= []).push(item);
            return false;
        });
    } finally { clearTimeout(timer); }
}

// If live search fails, keep the original publisher links for curated titles.
function catalogMatches(source, query, type) {
    if (!['akwam', 'wecima', 'egydead'].includes(source)) return [];
    const normalize = value => value.toLowerCase().replace(/[ً-ْ]/g, '').replace(/[أإآ]/g, 'ا')
        .replace(/[^a-z0-9\u0621-\u064a]+/g, ' ').trim();
    const words = normalize(query).split(' ').filter(Boolean);
    if (!words.length) return [];
    const picks = allPicks.filter(pick => {
        if (source === 'akwam' ? pick.type !== type : !pick[source]) return false;
        const name = normalize(pick.name + ' ' + pick.year);
        return words.every(word => name.includes(word));
    });
    if (source === 'akwam') return picks;
    return picks.map(pick => ({
        name: pick.name, type: pick.type, year: pick.year, poster: pick.poster, source,
        slug: pick[source], catalogue_only: true,
        url: source === 'egydead' ? 'https://tv10.egydead.live/' + pick.egydead + '/' :
            'https://wecima.tips/' + (pick.type === 'series' ? 'series/' : 'watch/') + pick.wecima
    }));
}

function showEmptyResults(all, failed) {
    const source = state.provider;
    const link = AkwamWorker.titleLink(state.query) || egyDeadLink(state.query);
    const text = failed ? (all ? tr('Couldn’t reach the selected sources.','تعذّر الاتصال بالمصادر المحددة.') :
        sourceLabels[source] + tr(' search is unavailable here.',' غير متاح للبحث حاليًا.')) : tr('No matching titles found.','مفيش نتائج مطابقة.');
    const hint = link ? tr('Check the link or search by title.','راجع الرابط أو ابحث باسم العمل.') :
        source === 'egydead' && !failed ? tr('Try a shorter title or paste an EgyDead title link.','جرّب اسمًا أقصر أو الصق رابط العمل من EgyDead.') :
        all ? tr('Try another title or a shorter spelling.','جرّب اسمًا تاني أو جزءًا من الاسم.') : failed ?
        tr('Open the provider’s website or look for the same title on other sources.','افتح موقع المصدر أو ابحث عن نفس العمل في باقي المصادر.') :
        tr('Try searching across all six sources.','جرّب البحث في المصادر الستة.');
    dom.noMatches.hidden = false;
    dom.noMatches.innerHTML = `<h2>${escapeHtml(text)}</h2><p>${hint}</p><div class="recovery">
        <button class="btn-primary">${all || link ? tr('Edit search','تعديل البحث') : tr('Search all sources','البحث في كل المصادر')}</button></div>`;
    if (!all && failed) {
        const open = document.createElement('a');
        open.className = 'btn-secondary';
        open.textContent = tr('Open ','فتح ') + sourceLabels[source] + ' ↗';
        open.href = sourceSearchUrl(source, state.query, 'movie');
        open.target = '_blank';
        open.rel = 'noopener noreferrer';
        dom.noMatches.querySelector('.recovery').append(open);
    }
    dom.noMatches.querySelector('button').onclick = () => {
        if (all || link) {
            dom.searchInput.focus();
            dom.searchInput.select();
        } else {
            selectSource('all');
            doSearch();
        }
    };
}

async function doSearch(push = true) {
    const raw = dom.searchInput.value.trim();
    const akwamLink = AkwamWorker.titleLink(raw);
    const linked = catalogueLink(raw);
    const link = akwamLink || egyDeadLink(raw) || linked?.url;
    const query = link || raw.slice(0,140);
    const lookup = link || SearchTitles.titleQuery(query);
    if (!query) {
        dom.searchInput.focus();
        return;
    }
    const version = ++searchVersion;
    if (link) selectSource(akwamLink ? 'akwam' : linked?.source || 'egydead');
    else saveRecentSearch(query);
    dom.searchInput.value = query;
    state.query = query;
    const all = state.provider === 'all';
    setView('search');
    if (matchMedia('(max-width: 540px)').matches && dom.searchForm.contains(document.activeElement)) {
        document.activeElement.blur();
    }
    if (push) rememberView(all ? {q:query} : {q:query, source:state.provider});
    const providers = all ? Object.keys(searches) : [state.provider];
    const jobs = akwamLink ? [['akwam', new URL(akwamLink).pathname.split('/')[1]]] :
        providers.flatMap(p => p === 'akwam' ? [[p, 'movie'], [p, 'series']] : [[p, 'movie']]);
    const failed = [];
    let remaining = jobs.length;
    state.searching = true;
    state.refreshSearchText = () => {
        if (link) dom.resultsTitle.textContent = sourceLabels[state.provider] + tr(' title','');
        else {
            const title = document.createElement('bdi');
            title.textContent = tr('"','«') + query + tr('"','»');
            dom.resultsTitle.replaceChildren(tr('Results for ','نتائج البحث عن '), title);
        }
        if (remaining === jobs.length && !state.groups.size) return;
        const count = state.groups.size;
        dom.searchStatus.textContent = tr(`${count} ${count === 1 ? 'match' : 'matches'}`, `${count} نتيجة`);
        const site = !all && catalogueHost(state.results[0]);
        if (site) dom.searchStatus.append(' · ' + site);
        if (!all && site === 'egydead.ca' && state.results.length >= 20 && !state.results[0].catalogue_date) {
            dom.searchStatus.append(tr(' · For more matches, refine your search or paste an EgyDead link.',' · لنتائج أكتر، اكتب اسمًا أدق أو الصق رابط EgyDead.'));
        }
        const saved = state.results.find(item => item.source === 'egydead' && item.catalogue_date);
        if (saved) {
            const checked = new Date(saved.catalogue_date + 'T00:00:00Z');
            const date = checked.toLocaleDateString(tr('en-GB','ar-EG'), {
                day:'numeric', month:'short', year:'numeric', timeZone:'UTC'
            });
            dom.searchStatus.append(' · ' + (all ? tr('EgyDead catalogue','فهرس EgyDead') : tr('Saved catalogue','فهرس محفوظ')) + tr(' from ',' بتاريخ ') + date + ' · ');
            const original = document.createElement('a');
            original.textContent = tr('Search on EgyDead ↗','البحث على EgyDead ↗');
            original.href = sourceSearchUrl('egydead', query);
            original.target = '_blank';
            original.rel = 'noopener noreferrer';
            dom.searchStatus.append(original);
        }
        if (failed.length) {
            dom.searchStatus.append(tr(' · Live search unavailable on ',' · البحث المباشر غير متاح حاليًا على '));
            failed.forEach(({source, type, link}, index) => {
                link.textContent = source === 'akwam' ? sourceLabels[source] + ' ' + typeName(type) : sourceLabels[source];
                if (index) dom.searchStatus.append(', ');
                dom.searchStatus.append(link);
            });
        }
        if (!remaining) {
            showLoading(false);
            setSkeletons(false);
            if (!count) showEmptyResults(all, failed.length === jobs.length);
        }
    };
    showLoading(true);
    setSkeletons(true);
    const seen = new Map();
    function append(items) {
        if (version !== searchVersion) return;
        const fresh = [];
        for (const item of items) {
            const address = SearchTitles.address(item);
            const index = seen.get(address);
            if (index != null) {
                if (!SearchTitles.moreSpecific(state.results[index], item)) continue;
                state.results[index] = item;
            } else {
                seen.set(address, state.results.length);
                state.results.push(item);
            }
            fresh.push(item);
        }
        if (!fresh.length) return;
        setSkeletons(false);
        if (!all && state.provider === 'wecima' && fresh.every(item => catalogueHost(item))) {
            dom.resultsGrid.classList.add('landscape-results');
        }
        renderResults(fresh);
    }
    if (!link && typeof PublicDirectory !== 'undefined') {
        append([...PublicDirectory.exactMovies(query, providers), ...PublicDirectory.exactSeries(lookup, providers)]);
        PublicDirectory.index().then(index => {
            if (version !== searchVersion) return;
            append(PublicDirectory.exactSeries(lookup, providers, index));
            state.refreshSearchText?.();
        });
    }
    state.refreshSearchText();
    await Promise.all(jobs.map(async ([source, type]) => {
        let items;
        try {
            items = await searchSource(source, lookup, type);
        } catch {
            items = null;
        }
        if (version !== searchVersion) return;
        if (!items || (items.length && items.every(item => item.catalogue_only))) {
            const link = document.createElement('a');
            link.href = sourceSearchUrl(source, query, type);
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            failed.push({source, type, link});
            items = [...(items || []), ...catalogMatches(source, lookup, type)];
        }
        remaining--;
        state.searching = remaining > 0;
        append(items);
        if (!remaining) for (const entry of state.groups.values()) entry.refresh?.();
        state.refreshSearchText();
    }));
}

document.addEventListener('keydown', e => {
    if (dom.overlay.style.display === 'flex' || dom.drawer.classList.contains('active') ||
        dom.donationOverlay.classList.contains('active')) return;
    if (e.altKey && !e.metaKey && !e.ctrlKey && /^[0-6]$/.test(e.key)) {
        const idx = Number(e.key);
        const btn = dom.providerOpts[idx];
        if (btn) {
            e.preventDefault();
            btn.click();
            showToast(tr('Source · ','المصدر · ') + btn.textContent.trim());
        }
        return;
    }
    if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
    const tag = (document.activeElement?.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || document.activeElement?.isContentEditable) return;
    e.preventDefault();
    dom.searchInput.focus();
});

if (dom.scrollTopBtn) {
    const toggleScrollTop = () => {
        dom.scrollTopBtn.hidden = window.scrollY < 480;
        document.querySelector('.site-header').classList.toggle('scrolled', window.scrollY > 18);
    };
    window.addEventListener('scroll', toggleScrollTop, { passive: true });
    dom.scrollTopBtn.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
    toggleScrollTop();
}


// ============================================================
//  Sharing & URL State Handling
// ============================================================
function showToast(message, type = 'success') {
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerText = message;
    dom.toastContainer.appendChild(toast);
    setTimeout(() => {
        toast.remove();
    }, 3000);
}

function encodeShareData(obj) {
    try {
        const json = JSON.stringify(obj);
        return btoa(unescape(encodeURIComponent(json)))
            .replace(/\+/g, '-')
            .replace(/\//g, '_')
            .replace(/=+$/, '');
    } catch (e) {
        console.error('Encoding error', e);
        return '';
    }
}

function decodeShareData(str) {
    try {
        let base64 = str.replace(/-/g, '+').replace(/_/g, '/');
        while (base64.length % 4) {
            base64 += '=';
        }
        const json = decodeURIComponent(escape(atob(base64)));
        return JSON.parse(json);
    } catch (e) {
        console.error('Decoding error', e);
        return null;
    }
}

function shareFields(item) {
    return {
        s: item.source, t: item.type, n: item.name, u: savedUrl(item),
        id: item.post_id, slug: item.slug, y: item.year,
        listing: item.catalogue_only || undefined, announcement: item.announcement_url
    };
}

function readSharedTitle(data) {
    if (!data || !Object.hasOwn(searches, data.s) || typeof data.n !== 'string' || !data.n.trim() ||
            typeof data.t !== 'string' || !remoteMediaUrl(data.u)) return null;
    return {
        source: data.s, type: data.t, name: data.n, url: savedUrl({source:data.s, url:data.u}),
        post_id: data.id, slug: data.slug, thumbnail: data.th, year: data.y,
        catalogue_only: data.listing === true, announcement_url: data.announcement
    };
}

function shareActiveItem() {
    if (!state.activeItem) return;
    const code = encodeShareData(shareFields(state.activeItem));
    const shareUrl = `${window.location.origin}${window.location.pathname}?item=${code}`;

    if (navigator.share) {
        navigator.share({
            title: state.activeItem.name,
            text: tr('Watch ','شاهد ') + state.activeItem.name + tr(' on ',' على ') + dom.brandName.textContent,
            url: shareUrl
        }).catch(err => {
            if (err.name !== 'AbortError') copyShareUrl(shareUrl);
        });
    } else {
        copyShareUrl(shareUrl);
    }
}

function shareFavoritesList() {
    if (state.favorites.length === 0) {
        showToast(tr('Your favorites list is empty.','مكتبتك فارغة.'), 'warning');
        return;
    }
    const data = state.favorites.map(f => ({ ...shareFields(f), th: f.poster || f.thumbnail }));
    const code = encodeShareData(data);
    const shareUrl = `${location.origin}${location.pathname}#import=${code}`;

    if (navigator.share) {
        navigator.share({
            title: tr('My Favorites List','مكتبتي'),
            text: tr('Check out my favorites list on ','شوف مكتبتي على ') + dom.brandName.textContent,
            url: shareUrl
        }).catch(err => {
            if (err.name !== 'AbortError') copyShareUrl(shareUrl);
        });
    } else {
        copyShareUrl(shareUrl);
    }
}

function copyShareUrl(url) {
    navigator.clipboard.writeText(url)
        .then(() => showToast(tr('Share link copied to clipboard!','تم نسخ رابط المشاركة.')))
        .catch(() => showToast(tr('Failed to copy link.','تعذّر نسخ الرابط.'), 'danger'));
}

function openImportDialog(sharedFavs) {
    state.modalHistory = [() => closeModal()];
    openModal(tr('Import Shared Favorites','استيراد مكتبة'), true);
    
    const count = sharedFavs.length;
    dom.modalList.innerHTML = `
        <div class="import-dialog">
            <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                <polyline points="7 10 12 15 17 10"></polyline>
                <line x1="12" y1="15" x2="12" y2="3"></line>
            </svg>
            <h3>${tr('Add these titles to your library?', 'إضافة العناوين لمكتبتك؟')}</h3>
            <p>${tr(`This list contains ${count} titles. We’ll skip any you already saved.`, `القائمة فيها ${count} عمل. هنضيف العناوين الجديدة بس ونحتفظ بكل اللي حفظته قبل كده.`)}</p>
            <div class="import-dialog-actions">
                <button class="btn-primary" id="btnImportConfirm">${tr('Import & merge','استيراد ودمج')}</button>
                <button class="btn-secondary" id="btnImportCancel">${tr('Cancel','إلغاء')}</button>
            </div>
        </div>
    `;
    
    document.getElementById('btnImportCancel').onclick = closeModal;
    document.getElementById('btnImportConfirm').onclick = () => {
        readFavorites();
        let importedCount = 0;
        sharedFavs.forEach(item => {
            const exists = state.favorites.some(f => f.url === item.url);
            if (!exists) {
                state.favorites.push(item);
                importedCount++;
            }
        });
        
        if (importedCount > 0) {
            saveFavorites();
            renderFavorites();
            showToast(tr(`Successfully imported ${importedCount} new favorites!`, `تمت إضافة ${importedCount} إلى مكتبتك.`));
        } else {
            showToast(tr('All items are already in your favorites list.','كل العناوين موجودة بالفعل في مكتبتك.'));
        }
        closeModal();
    };
}

function checkUrlParams() {
    const params = new URLSearchParams(window.location.search);
    
    const itemCode = params.get('item');
    if (itemCode) {
        const item = readSharedTitle(decodeShareData(itemCode));
        if (item) {
            window.history.replaceState({}, document.title, window.location.pathname);
            state.activeItem = item;
            handleItemClick(item, item.type);
            showToast(tr('Opening shared title · ','جارٍ فتح العمل · ') + item.name);
            return true;
        }
    }
    
    // A fragment keeps a library transfer out of HTTP requests and server logs.
    const imported = new URLSearchParams(location.hash.slice(1)).get('import');
    const favsCode = imported || params.get('favs');
    if (favsCode) {
        const data = decodeShareData(favsCode);
        const sharedFavs = Array.isArray(data) ? data.map(readSharedTitle).filter(Boolean) : [];
        if (sharedFavs.length > 0) {
            window.history.replaceState({}, document.title, imported ? '/?view=library' : location.pathname);
            openImportDialog(sharedFavs);
            return true;
        }
    }
}

// Bind click events
dom.shareModalBtn.onclick = shareActiveItem;
dom.shareFavoritesBtn.onclick = shareFavoritesList;

// A shared title opens only its own provider. Load the mixed catalogue when
// the viewer actually returns to the homepage.
sharedOnLoad = checkUrlParams();
if (!sharedOnLoad) restoreView();
