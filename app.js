// ============================================================
//  State
// ============================================================
const state = {
    results:       [],
    type:          'movie',   // Akwam type filter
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
    typeWrapper:     document.getElementById('typeWrapper'),
    searchTypeSwitch:document.getElementById('searchTypeSwitch'),
    switchOpts:      document.querySelectorAll('.switch-opt'),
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
const activeFilter = { source: 'all', type: 'all', sort: 'default' };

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

function clearRecentSearches() {
    try { localStorage.removeItem(RECENT_KEY); } catch {}
    if (!state.results.length && !document.body.classList.contains('has-results')) resetSearch();
}

function syncClearBtn() {
    if (dom.clearSearchBtn) dom.clearSearchBtn.hidden = !dom.searchInput.value;
}

function setSkeletons(show) {
    if (!dom.skeletonGrid) return;
    if (show && !dom.skeletonGrid.children.length) {
        for (let i = 0; i < 10; i++) {
            const card = document.createElement('div');
            card.className = 'skeleton-card';
            card.innerHTML = `<div class="skeleton-top">
                <div class="skeleton-pills"><span class="skeleton-pill"></span><span class="skeleton-pill skeleton-pill-sm"></span></div>
                <span class="skeleton-heart"></span>
            </div>
            <div class="skeleton-lines">
                <span class="skeleton-line skeleton-line-wide"></span>
                <span class="skeleton-line skeleton-line-mid"></span>
            </div>`;
            dom.skeletonGrid.appendChild(card);
        }
    }
    dom.skeletonGrid.hidden = !show;
}

function extractCardTitleMeta(rawName) {
    const clean = String(rawName || 'Untitled').trim();
    const match = clean.match(/^(.*?)\s*[\(\[]?(19\d{2}|20\d{2})[\)\]]?\s*$/);
    if (match && match[1].trim().length >= 2) {
        return { title: match[1].trim(), year: match[2] };
    }
    return { title: clean, year: '' };
}

function applyResultFilters() {
    const shells = Array.from(dom.resultsGrid.querySelectorAll('.result-card-shell'));
    if (activeFilter.sort !== 'default') {
        shells.sort((a, b) => {
            if (activeFilter.sort === 'az') {
                return (a.dataset.title || '').localeCompare(b.dataset.title || '', undefined, { sensitivity: 'base' });
            }
            if (activeFilter.sort === 'year') {
                return (Number(b.dataset.year) || 0) - (Number(a.dataset.year) || 0);
            }
            return (Number(a.dataset.order) || 0) - (Number(b.dataset.order) || 0);
        });
    } else {
        shells.sort((a, b) => (Number(a.dataset.order) || 0) - (Number(b.dataset.order) || 0));
    }
    shells.forEach(shell => {
        const matchSource = activeFilter.source === 'all' || shell.dataset.source === activeFilter.source;
        const matchType = activeFilter.type === 'all' || shell.dataset.type === activeFilter.type;
        shell.hidden = !(matchSource && matchType);
        dom.resultsGrid.appendChild(shell);
    });
}

function renderFilterBar() {
    const bar = dom.resultsFilterBar;
    if (!bar) return;
    const items = state.results;
    if (items.length < 2) {
        bar.hidden = true;
        bar.replaceChildren();
        return;
    }
    const sourceLabels = {
        akwam: 'Akwam', egydead: 'EgyDead', sahid4u: 'Sahid4u',
        wecima: 'Wecima', faselhd: 'FaselHD', royaldrama: 'Royal Drama'
    };
    const sourceCounts = new Map();
    const typeCounts = new Map();
    items.forEach(item => {
        const s = item.source || 'akwam';
        const t = item.type || 'movie';
        sourceCounts.set(s, (sourceCounts.get(s) || 0) + 1);
        typeCounts.set(t, (typeCounts.get(t) || 0) + 1);
    });
    const hasYears = items.some(item => Boolean(extractCardTitleMeta(item.name).year));
    bar.replaceChildren();
    const makeChip = (label, count, active, onClick, extraClass = '') => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'filter-chip' + (active ? ' active' : '') + (extraClass ? ` ${extraClass}` : '');
        btn.setAttribute('aria-pressed', String(active));
        btn.innerHTML = count == null
            ? `<span>${escapeHtml(label)}</span>`
            : `<span>${escapeHtml(label)}</span><span class="filter-chip-count">${count}</span>`;
        btn.onclick = onClick;
        return btn;
    };
    if (sourceCounts.size >= 2) {
        bar.append(makeChip('All', items.length, activeFilter.source === 'all', () => {
            activeFilter.source = 'all';
            renderFilterBar();
            applyResultFilters();
        }));
        sourceCounts.forEach((count, src) => {
            bar.append(makeChip(sourceLabels[src] || src, count, activeFilter.source === src, () => {
                activeFilter.source = src;
                renderFilterBar();
                applyResultFilters();
            }));
        });
    }
    if (sourceCounts.size >= 2 && typeCounts.size >= 2) {
        const sep = document.createElement('span');
        sep.className = 'filter-divider';
        sep.setAttribute('aria-hidden', 'true');
        bar.append(sep);
    }
    if (typeCounts.size >= 2) {
        typeCounts.forEach((count, t) => {
            const label = t.charAt(0).toUpperCase() + t.slice(1) + 's';
            bar.append(makeChip(label, count, activeFilter.type === t, () => {
                activeFilter.type = activeFilter.type === t ? 'all' : t;
                renderFilterBar();
                applyResultFilters();
            }));
        });
    }
    if (bar.children.length) {
        const sep = document.createElement('span');
        sep.className = 'filter-divider';
        sep.setAttribute('aria-hidden', 'true');
        bar.append(sep);
    }
    const sortCycle = hasYears ? ['default', 'az', 'year'] : ['default', 'az'];
    const sortLabels = { default: 'Sort: Default', az: 'Sort: A–Z', year: 'Sort: Newest' };
    bar.append(makeChip(sortLabels[activeFilter.sort] || 'Sort', null, activeFilter.sort !== 'default', () => {
        const nextIdx = (sortCycle.indexOf(activeFilter.sort) + 1) % sortCycle.length;
        activeFilter.sort = sortCycle[nextIdx];
        renderFilterBar();
        applyResultFilters();
    }, 'filter-chip-sort'));
    bar.hidden = false;
}

function updateFavBadge() {
    const count = state.favorites.length;
    if (dom.favCountBadge) {
        dom.favCountBadge.textContent = String(count);
        dom.favCountBadge.hidden = count === 0;
    }
    if (dom.drawerCountLabel) {
        dom.drawerCountLabel.textContent = `${count} saved`;
    }
}

function setResultsLayout(active) {
    document.body.classList.toggle('has-results', Boolean(active));
}

// ============================================================
//  Branding
// ============================================================
function updateBranding() {
    const host = window.location.hostname;
    let name = 'Vortex';
    if (host.includes('lazyus')) name = 'Lazyus';
    else if (host.includes('zilos')) name = 'Zilos';
    if (dom.brandName) dom.brandName.innerText = name;
    if (dom.pageTitle) dom.pageTitle.innerText = `${name} Premium`;
    state.storageKey = `${name.toLowerCase()}Favorites`;
    try {
        const saved = JSON.parse(localStorage.getItem(state.storageKey));
        state.favorites = Array.isArray(saved) ? saved.filter(item => item?.url && item.name) : [];
    } catch { state.favorites = []; }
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

function playableServers(data, pageUrl) {
    const seen = new Set();
    const entries = [
        ...(data.direct_urls || []).map(url => ({ name: 'Direct', url })),
        ...(data.servers || [])
    ];
    return entries.flatMap((entry, index) => {
        const raw = typeof entry === 'string' ? entry : entry?.embed_url || entry?.url;
        const url = remoteMediaUrl(raw, pageUrl);
        if (!url || seen.has(url)) return [];
        seen.add(url);
        return [{ name: String(entry?.name || `Server ${index + 1}`), url }];
    });
}

function renderDownloads(data, pageUrl) {
    const grouped = new Map();
    const seen = new Set();
    const downloads = [...(data.downloads || [])];
    const downloadPage = data.download_url || data.downloadUrl;
    if (downloadPage) downloads.push({ name: 'Download page', url: downloadPage });
    for (const entry of downloads) {
        const url = remoteMediaUrl(typeof entry === 'string' ? entry : entry?.url, pageUrl);
        if (!url || seen.has(url)) continue;
        seen.add(url);
        const key = entry.resolution || entry.quality || 'Other';
        const name = entry.name && entry.name !== key ? entry.name : new URL(url).hostname;
        const label = [name, entry.size].filter(Boolean).join(' · ');
        if (!grouped.has(key)) grouped.set(key, []);
        grouped.get(key).push(`<a class="dl-server-chip" href="${escapeHtml(url)}" target="_blank"
            rel="noopener noreferrer">${escapeHtml(label)} ↗</a>`);
    }
    if (!grouped.size) return '';
    const rank = value => /^4k$/i.test(value) ? 2160 : parseInt(value, 10) || 0;
    const qualityTone = value => {
        const r = rank(value);
        if (r >= 2160) return '4k';
        if (r >= 1080) return '1080';
        if (r >= 720) return '720';
        if (r >= 360) return '480';
        return 'other';
    };
    const rows = [...grouped].sort(([a], [b]) => rank(b) - rank(a)).map(([quality, links]) =>
        `<div class="dl-quality-card" data-q="${qualityTone(quality)}"><span class="dl-quality-label">${escapeHtml(quality)}</span>
        <div class="dl-server-chips">${links.join('')}</div></div>`).join('');
    return `<section class="downloads-section"><h3 class="downloads-label">Provider download links</h3>
        <div class="dl-quality-list">${rows}</div></section>`;
}

function renderPlayerFrame(id, url, title, referer, serverName = 'Selected server') {
    const direct = isMediaFile(url);
    const src = direct ? 'about:blank' : url;
    const frameState = direct ? 'standby' : 'loading';
    const subText = direct
        ? 'Direct video stream ready — starting in dark-room player.'
        : 'Connecting to host player… or click Play direct for ad-free playback.';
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
                data-state="${frameState}"
                sandbox="allow-scripts allow-same-origin allow-presentation"
                allow="autoplay; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="origin"></iframe>
        </div>
        <div class="player-resolve-tools">
            <button type="button" class="btn-secondary btn-sm player-resolve-btn"
                data-frame-id="${escapeHtml(id)}" data-src="${escapeHtml(url)}" data-referer="${escapeHtml(referer)}">Play direct</button>
            <button type="button" class="btn-secondary btn-sm player-download-btn">Download video</button>
            <a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"
                class="btn-secondary btn-sm player-open-link">Open host ↗</a>
            <span class="player-resolve-status" role="status"></span>
        </div>
    </div>`;
}

function wirePlayerFrameState(frame) {
    if (!frame) return;
    frame.addEventListener('load', () => {
        if (frame.getAttribute('src') === 'about:blank') {
            frame.dataset.state = 'standby';
            return;
        }
        frame.dataset.state = 'ready';
    });
}

function renderWatchPanel(source, item, data, navigation = '') {
    const pageUrl = remoteMediaUrl(item.url);
    const servers = playableServers(data, pageUrl);
    const downloads = renderDownloads(data, pageUrl);
    const frameId = source + 'Frame';
    dom.mainModal.classList.add('modal-wide');
    if (dom.modalExpandBtn) dom.modalExpandBtn.style.display = 'inline-flex';
    dom.modalTitle.textContent = data.metadata?.name || data.title || item.name;
    const buttons = servers.map((server, index) =>
        `<button type="button" class="server-btn ${index ? '' : 'active'}" aria-pressed="${!index}"
            data-src="${escapeHtml(server.url)}" data-referer="${escapeHtml(pageUrl)}">${escapeHtml(server.name)}</button>`
    ).join('');
    const player = servers.length
        ? renderPlayerFrame(frameId, servers[0].url, item.name, pageUrl, servers[0].name)
        : '<p class="player-notice">No player was available for this title.</p>';
    const open = pageUrl ? `<a href="${escapeHtml(pageUrl)}" class="btn-secondary btn-open-page"
        target="_blank" rel="noopener noreferrer">Open original page ↗</a>` : '';
    const serverLabel = servers.length > 1 ? `<span class="server-count-label">${servers.length} servers</span>` : '';
    dom.modalList.innerHTML = `<div class="watch-container">
        ${navigation}
        ${servers.length > 1 ? `<div class="server-row">${serverLabel}${buttons}</div>` : ''}
        ${player}${downloads}${open}
    </div>`;
    if (!servers.length) return;
    const wrap = dom.modalList.querySelector('.embed-frame-wrap');
    const frame = document.getElementById(frameId);
    wirePlayerFrameState(frame);
    const play = wrap.querySelector('.player-resolve-btn');
    const download = wrap.querySelector('.player-download-btn');
    wrap._servers = Array.from(dom.modalList.querySelectorAll('.server-row .server-btn'));
    wrap._servers.forEach(btn => {
        btn.onclick = () => switchPlayerServer(btn, frameId);
    });
    play.onclick = () => window.vortexResolvePlayerStream(play);
    download.onclick = () => window.vortexResolvePlayerStream(play, true);
    if (data.akwamPage) wrap._akwamPage = data.akwamPage;
    if (isMediaFile(servers[0].url)) window.vortexResolvePlayerStream(play);
}

function teardownPlayerVideo(video) {
    if (!video) return;
    video._tearingDown = true;
    clearTimeout(video._playbackTimer);
    video._playbackTimer = null;
    if (video._hls) {
        try { video._hls.destroy(); } catch (_) { /* Best-effort player cleanup. */ }
        video._hls = null;
    }
    try { video.pause(); } catch (_) { /* Detached media can reject pause. */ }
    video.removeAttribute('src');
    video.querySelectorAll('source').forEach(source => source.removeAttribute('src'));
}

function teardownPlayerContent(root = dom.mainModal) {
    if (!root) return;
    root.querySelectorAll('.embed-frame-wrap').forEach(wrap => {
        if (wrap._resolveController) wrap._resolveController.abort();
        wrap._resolveController = null;
    });
    root.querySelectorAll('video').forEach(teardownPlayerVideo);
    root.querySelectorAll('iframe').forEach(frame => { frame.src = 'about:blank'; });
}

function switchPlayerServer(btn, frameId) {
    const src = safeRemoteUrl(btn.dataset.src);
    if (!src) return;
    const row = btn.closest('.server-row');
    row?.querySelectorAll('.server-btn').forEach(element => {
        element.classList.toggle('active', element === btn);
        element.setAttribute('aria-pressed', String(element === btn));
    });
    const frame = document.getElementById(frameId);
    if (frame) {
        const directVideo = frame.parentElement?.querySelector('video.player-direct-video');
        if (directVideo) {
            teardownPlayerVideo(directVideo);
            directVideo.remove();
        }
        frame.style.display = '';
        const direct = isMediaFile(src);
        frame.dataset.state = direct ? 'standby' : 'loading';
        frame.src = direct ? 'about:blank' : src;
        const wrap = frame.closest('.embed-frame-wrap');
        const standbyTitle = wrap?.querySelector('.player-standby-title');
        const standbySub = wrap?.querySelector('.player-standby-sub');
        if (standbyTitle) standbyTitle.textContent = btn.textContent.trim() || 'Selected server';
        if (standbySub) {
            standbySub.textContent = direct
                ? 'Direct video stream ready — starting in dark-room player.'
                : 'Connecting to host player… or click Play direct for ad-free playback.';
        }
        if (wrap?._resolveController) wrap._resolveController.abort();
        if (wrap) {
            wrap._resolveController = null;
            wrap._cachedMedia = null;
            wrap._downloadFrame = null;
            wrap.querySelector('.player-download-btn').disabled = false;
        }
        const resolveBtn = wrap?.querySelector('.player-resolve-btn');
        const openLink = wrap?.querySelector('.player-open-link');
        const status = wrap?.querySelector('.player-resolve-status');
        if (resolveBtn) {
            resolveBtn.dataset.src = src;
            resolveBtn.dataset.referer = safeRemoteUrl(btn.dataset.referer);
            resolveBtn.disabled = false;
        }
        if (openLink) openLink.href = src;
        if (status) status.textContent = '';
        if (isMediaFile(src) && resolveBtn) window.vortexResolvePlayerStream(resolveBtn);
    }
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
function requestVideoDownload(path, status, wrap) {
    const url = new URL(path, location.origin);
    if (url.origin !== location.origin || !/^\/api\/(?:download\/|akwam-stream$)/.test(url.pathname)) {
        throw new Error('Download link unavailable');
    }
    const title = dom.modalTitle.textContent.trim() || 'video';
    url.searchParams.set(url.pathname.endsWith('akwam-stream') ? 'download' : 'filename', title);
    const target = document.createElement('iframe');
    target.hidden = true;
    target.title = 'Video download';
    target.onload = () => {
        if (!target.contentDocument || target.contentWindow.location.href === 'about:blank') return;
        if (wrap._downloadFrame === target) {
            let message = 'Download failed. Try another server.';
            try {
                const data = JSON.parse(target.contentDocument.body.innerText);
                if (typeof data.detail === 'string') message = data.detail;
            } catch { /* Keep the fallback for a non-JSON server error. */ }
            status.textContent = message;
            wrap._cachedMedia = null;
        }
        target.remove();
    };
    wrap._downloadFrame = target;
    target.src = url.href;
    document.body.append(target);
    status.textContent = 'Download requested. Check your browser’s downloads.';
    setTimeout(() => target.remove(), 120000);
}

async function resolvePlayerMedia(wrap, embedUrl, referer, controller) {
    if (wrap._akwamPage) {
        const path = `/api/akwam-stream?url=${encodeURIComponent(wrap._akwamPage)}`;
        return { url: embedUrl, proxy_url: path, download_url: path, ext: 'mp4' };
    }
    const cached = wrap._cachedMedia;
    if (cached?.source === embedUrl && Date.now() - cached.at < 60000) return cached.data;
    const response = await fetch('/api/resolve-embed', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: embedUrl, referer: referer || null }),
        signal: controller.signal
    });
    const data = await response.json();
    if (!response.ok || !(data.proxy_url || data.url)) {
        throw new Error(response.status === 504 ? 'Host timed out' : 'No video returned by this host');
    }
    if (wrap._resolveController === controller) {
        wrap._cachedMedia = { source: embedUrl, at: Date.now(), data };
    }
    return data;
}

window.vortexResolvePlayerStream = async function(button, downloadOnly = false) {
    const embedUrl = safeRemoteUrl(button.dataset.src);
    const referer = safeRemoteUrl(button.dataset.referer);
    const frameId = button.dataset.frameId;
    const frame = document.getElementById(frameId);
    const wrap = frame?.closest('.embed-frame-wrap');
    const status = wrap?.querySelector('.player-resolve-status');
    if (!embedUrl || !frame || !wrap) return;

    if (wrap._resolveController) wrap._resolveController.abort();
    const controller = new AbortController();
    wrap._resolveController = controller;
    button.disabled = true;
    const download = wrap.querySelector('.player-download-btn');
    download.disabled = true;
    status.textContent = downloadOnly ? 'Preparing download…' : 'Resolving host…';
    let cleanupDirect = null;
    const timeout = setTimeout(() => controller.abort(), 35000);
    try {
        const data = await resolvePlayerMedia(wrap, embedUrl, referer, controller);
        if (wrap._resolveController !== controller || button.dataset.src !== embedUrl) return;
        if (downloadOnly) {
            requestVideoDownload(data.download_url, status, wrap);
            return;
        }

        const oldVideo = wrap.querySelector('video.player-direct-video');
        if (oldVideo) {
            teardownPlayerVideo(oldVideo);
            oldVideo.remove();
        }

        const video = document.createElement('video');
        video.className = 'player-direct-video';
        video.controls = true;
        video.autoplay = true;
        video.playsInline = true;
        video.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;background:var(--video-bg);object-fit:contain;';
        frame.style.display = 'none';
        frame.src = 'about:blank';
        frame.insertAdjacentElement('afterend', video);

        const playbackUrl = data.proxy_url || data.url;
        const isHls = data.ext === 'm3u8' || /(?:m3u8|hls-proxy)/i.test(playbackUrl);
        const fail = message => {
            if (video._tearingDown) return;
            if (status) status.textContent = `${message} — use Open Host.`;
            wrap._cachedMedia = null;
            frame.style.display = '';
            if (!isMediaFile(embedUrl)) frame.src = embedUrl;
            teardownPlayerVideo(video);
            video.remove();
        };
        cleanupDirect = fail;
        if (status) status.textContent = 'Starting playback…';
        video._playbackTimer = setTimeout(() => {
            fail('Direct playback timed out');
        }, 25000);

        video.addEventListener('canplay', () => {
            if (video._tearingDown) return;
            clearTimeout(video._playbackTimer);
            status.textContent = 'Ready';
            video.play().catch(() => {
                if (!video._tearingDown) status.textContent = 'Press play to start.';
            });
        }, { once: true });
        video.addEventListener('error', () => fail('Direct playback failed'), { once: true });

        if (isHls && !video.canPlayType('application/vnd.apple.mpegurl')) {
            const Hls = await loadHlsLibrary();
            if (wrap._resolveController !== controller || button.dataset.src !== embedUrl) {
                video.remove();
                return;
            }
            if (!Hls.isSupported()) throw new Error('HLS is not supported in this browser');
            const hls = new Hls({ enableWorker: true });
            video._hls = hls;
            hls.on(Hls.Events.ERROR, (_event, detail) => {
                if (detail.fatal) fail('HLS playback failed');
            });
            hls.loadSource(playbackUrl);
            hls.attachMedia(video);
        } else {
            video.src = playbackUrl;
        }
    } catch (error) {
        if (wrap._resolveController !== controller) return;
        const message = error.name === 'AbortError' ? 'Host resolution timed out' : (error.message || 'Direct playback failed');
        if (cleanupDirect) cleanupDirect(message);
        else if (status) status.textContent = `${message} — use Open Host.`;
    } finally {
        clearTimeout(timeout);
        if (wrap._resolveController === controller) {
            wrap._resolveController = null;
            button.disabled = false;
            download.disabled = false;
        }
    }
};

function renderEmptyState(kind = 'ready') {
    const states = {
        ready: ['↗', 'Try a title', ''],
        empty: ['∅', 'Nothing matched that title.', 'Check the spelling or try another source.'],
        error: ['!', 'This source did not respond.', 'Try the search again or choose another source.']
    };
    const [index, title, message] = states[kind] || states.ready;
    dom.resultsGrid.innerHTML = `<div class="empty-state empty-state-${kind}"><span class="empty-index">${index}</span><div><h3>${title}</h3><p>${message}</p></div></div>`;
}

function renderSavedQuickStrip() {
    if (!state.favorites.length) return null;
    const strip = document.createElement('div');
    strip.className = 'library-quick-strip';
    const label = document.createElement('span');
    label.className = 'discovery-label';
    label.textContent = 'From your Library';
    const row = document.createElement('div');
    row.className = 'library-quick-row';
    state.favorites.slice(0, 4).forEach(item => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'library-quick-card';
        const dot = document.createElement('span');
        dot.className = 'library-quick-dot';
        const thumb = safeRemoteUrl(item.poster || item.thumbnail || '');
        if (thumb) {
            dot.style.backgroundImage = `url("${thumb.replace(/"/g, '\\"')}")`;
        } else {
            dot.textContent = (item.name || 'V').trim().charAt(0).toUpperCase();
        }
        const title = document.createElement('span');
        title.className = 'library-quick-title';
        title.dir = 'auto';
        title.textContent = item.name || 'Untitled';
        chip.append(dot, title);
        chip.onclick = () => {
            state.modalHistory = [];
            handleItemClick(item, item.type || 'movie');
        };
        row.append(chip);
    });
    strip.append(label, row);
    return strip;
}

function resetSearch() {
    searchVersion++;
    showLoading(false);
    setSkeletons(false);
    setResultsLayout(false);
    activeFilter.source = 'all';
    activeFilter.type = 'all';
    activeFilter.sort = 'default';
    if (dom.resultsFilterBar) {
        dom.resultsFilterBar.hidden = true;
        dom.resultsFilterBar.replaceChildren();
    }
    searchStatus.textContent = '';
    state.results = [];
    renderEmptyState();
    const box = dom.resultsGrid.querySelector('.empty-state');
    const tryRow = document.createElement('div');
    tryRow.className = 'discovery-row';
    for (const title of ['Batman', 'Interstellar', 'ولاد رزق', 'Dune', 'Breaking Bad']) {
        const button = document.createElement('button');
        button.className = 'btn-secondary';
        button.textContent = title;
        button.onclick = () => {
            dom.searchInput.value = title;
            syncClearBtn();
            doSearch();
        };
        tryRow.append(button);
    }
    box.append(tryRow);

    const recent = loadRecentSearches();
    if (recent.length) {
        const recentRow = document.createElement('div');
        recentRow.className = 'discovery-row';
        const label = document.createElement('span');
        label.className = 'discovery-label';
        label.textContent = 'Recent';
        recentRow.append(label);
        recent.forEach(term => {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'recent-chip';
            chip.textContent = term;
            chip.onclick = () => {
                dom.searchInput.value = term;
                syncClearBtn();
                doSearch();
            };
            recentRow.append(chip);
        });
        const clear = document.createElement('button');
        clear.type = 'button';
        clear.className = 'discovery-clear';
        clear.textContent = 'Clear';
        clear.onclick = clearRecentSearches;
        recentRow.append(clear);
        box.append(recentRow);
    }
    const savedStrip = renderSavedQuickStrip();
    if (savedStrip) box.append(savedStrip);
    syncClearBtn();
}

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
//  Provider Switch
// ============================================================
dom.providerOpts.forEach(opt => {
    opt.onclick = () => {
        dom.providerOpts.forEach(o => {
            o.classList.remove('active');
            o.setAttribute('aria-pressed', 'false');
        });
        opt.classList.add('active');
        opt.setAttribute('aria-pressed', 'true');
        state.provider = opt.dataset.value;
        document.body.dataset.provider = state.provider;
        resetSearch();
        const version = searchVersion;
        // Show/hide type switch – only Akwam needs movie/series filter
        dom.typeWrapper.style.display = state.provider === 'akwam' ? '' : 'none';
        if (state.provider === 'egydead') {
            dom.searchInput.placeholder = 'Search titles or episodes…';
        } else if (state.provider === 'wecima') {
            dom.searchInput.placeholder = 'Search titles or anime…';
        } else if (state.provider === 'faselhd') {
            dom.searchInput.placeholder = 'Search movies, series…';
        } else if (state.provider === 'royaldrama') {
            dom.searchInput.placeholder = 'Search Royal Drama…';
            dom.resultsGrid.replaceChildren();
            dom.loading.querySelector('span').textContent = 'Loading Royal Drama…';
            showLoading(true);
            dom.searchBtn.disabled = false;
            dom.searchBtn.textContent = 'Search';
            royaldramaHome().then(items => {
                if (version !== searchVersion) return;
                state.results = items;
                setResultsLayout(items.length > 0);
                renderResults(items, 'royaldrama');
                showLoading(false);
            }).catch(() => {
                if (version !== searchVersion) return;
                showLoading(false);
                renderEmptyState('error');
            });
        } else if (state.provider === 'sahid4u') {
            dom.searchInput.placeholder = 'Search movies, series…';
        } else {
            dom.searchInput.placeholder = 'Enter title to search…';
        }
    };
});

// ============================================================
//  Content-Type (Movies / Series) Switch  —  Akwam only
// ============================================================
dom.switchOpts.forEach(opt => {
    opt.onclick = () => {
        dom.switchOpts.forEach(o => {
            o.classList.remove('active');
            o.setAttribute('aria-pressed', 'false');
        });
        opt.classList.add('active');
        opt.setAttribute('aria-pressed', 'true');
        state.type = opt.dataset.value;
        resetSearch();
    };
});
const activeOpt = Array.from(dom.switchOpts).find(o => o.classList.contains('active'));
if (activeOpt) state.type = activeOpt.dataset.value;

// ============================================================
//  Akwam API with browser adapter fallback
// ============================================================
async function apiSearch(query, type) {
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

async function apiBulkResolve(urls) {
    const data = await akwamRequest('bulk-resolve', {urls}, 90000).catch(() => null);
    if (data?.results?.length) return data;
    return { results: await AkwamWorker.bulkResolve(urls) };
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
async function faselhdPostDetail(postId) {
    const res = await fetch(`/api/faselhd/post/${postId}`);
    return readResponse(res);
}
async function faselhdServers(postId) {
    const res = await fetch(`/api/faselhd/servers/${postId}`);
    return readResponse(res);
}
async function faselhdSeries(slug) {
    const res = await fetch(`/api/faselhd/series/${slug}`);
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
            signal: AbortSignal.timeout(10000),
        });
        if (res.ok) {
            const data = await readResponse(res);
            if (data.results && data.results.length > 0) return data;
        } else serverUnavailable = true;
    } catch (e) {
        serverUnavailable = true;
    }
    const results = await Sahid4uWorker.search(query);
    if (serverUnavailable && results.length === 0) throw new Error('Sahid4u is unavailable');
    return { results };
}
async function sahid4uGetSeasons(url) {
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
async function egyDeadSearch(query) {
    const res = await fetch(`/api/egydead/search?q=${encodeURIComponent(query)}`);
    return readResponse(res);
}
async function egyDeadGetSeasons(url) {
    const res = await fetch('/api/egydead/seasons', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}) });
    return readResponse(res);
}
async function egyDeadGetEpisodes(url) {
    const res = await fetch('/api/egydead/episodes', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}) });
    return readResponse(res);
}
async function egyDeadGetWatch(url) {
    const res = await fetch('/api/egydead/watch', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url}) });
    return readResponse(res);
}

// ============================================================
//  Loading helpers
// ============================================================
function showLoading(v) {
    dom.loading.style.display = v ? 'flex' : 'none';
    dom.resultsGrid.setAttribute('aria-busy', String(v));
    dom.searchBtn.disabled = v;
    dom.searchBtn.textContent = v ? 'Searching…' : 'Search';
}
function showModalLoading(v) { dom.modalLoading.style.display = v ? 'flex' : 'none'; }

// ============================================================
//  Modal helpers
// ============================================================
let modalVersion = 0;

// A response belongs to the view that started it. Closing the dialog,
// navigating back or picking another episode invalidates that view.
async function loadModal(request) {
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
        dom.modalTitle.textContent = state.activeItem?.name || 'Title unavailable';
        dom.modalList.innerHTML = '<p class="player-notice">Could not load this title. Try again or choose another source.</p>';
        const url = remoteMediaUrl(state.activeItem?.url);
        if (url) {
            const link = document.createElement('a');
            link.href = url;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.className = 'btn-secondary btn-open-page';
            link.textContent = 'Open original page ↗';
            dom.modalList.append(link);
        }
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
    if (dom.modalExpandBtn && !wideVideo) dom.modalExpandBtn.style.display = 'none';
    // Wide mode for video embeds
    if (wideVideo) dom.mainModal.classList.add('modal-wide');
    else           dom.mainModal.classList.remove('modal-wide');
    requestAnimationFrame(() => dom.closeModal.focus());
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
    dom.overlay.style.display = 'none';
    dom.overlay.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('is-locked');
    dom.mainModal.classList.remove('modal-wide', 'modal-cinema');
    if (state.lastFocus?.focus) state.lastFocus.focus();
    state.lastFocus = null;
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
        teardownPlayerContent(dom.modalList);
        prev();
    }
};
dom.closeModal.onclick = closeModal;

function openDonation() {
    state.lastFocus = document.activeElement;
    dom.donationOverlay.classList.add('active');
    dom.donationOverlay.setAttribute('aria-hidden', 'false');
    document.body.classList.add('is-locked');
    requestAnimationFrame(() => dom.closeDonation.focus());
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

    const focusable = Array.from(panel.querySelectorAll('button:not([disabled]), input:not([disabled]), textarea:not([disabled]), a[href], [tabindex="0"]'))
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
        btn.innerText = 'COPIED!'; btn.classList.add('btn-success');
        setTimeout(() => { btn.innerText = orig; btn.classList.remove('btn-success'); }, 2000);
    } catch (err) { console.error('Clipboard error', err); }
};

// ============================================================
//  Favorites Drawer
// ============================================================
function openDrawer() {
    state.lastFocus = document.activeElement;
    dom.libraryFilter.value = '';
    renderFavorites();
    dom.drawer.classList.add('active');
    dom.drawerOverlay.classList.add('active');
    dom.drawer.inert = false;
    dom.drawer.setAttribute('aria-hidden', 'false');
    dom.drawerOverlay.setAttribute('aria-hidden', 'false');
    dom.favoritesBtn.setAttribute('aria-expanded', 'true');
    document.body.classList.add('is-locked');
    requestAnimationFrame(() => dom.closeDrawer.focus());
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
dom.libraryFilter.addEventListener('input', renderFavorites);

function saveFavorites() {
    try { localStorage.setItem(state.storageKey, JSON.stringify(state.favorites)); }
    catch { showToast('Favorites are only available for this session.', 'warning'); }
    updateFavBadge();
}

function toggleFavorite(item, type) {
    const idx = state.favorites.findIndex(f => f.url === item.url);
    if (idx >= 0) state.favorites.splice(idx, 1);
    else           state.favorites.push({ ...item, type });
    saveFavorites();
    dom.resultsGrid.querySelectorAll('.fav-toggle').forEach(button => {
        if (button.dataset.url === item.url) updateFavoriteButton(button, idx < 0);
    });
    if (dom.drawer.classList.contains('active')) renderFavorites();
}

function updateFavoriteButton(button, saved) {
    button.classList.toggle('active', saved);
    button.title = saved ? 'Remove from favorites' : 'Add to favorites';
    button.setAttribute('aria-label', button.title);
    button.setAttribute('aria-pressed', String(saved));
    button.querySelector('svg').setAttribute('fill', saved ? 'currentColor' : 'none');
}

// ============================================================
//  Results Grid
// ============================================================
function renderResults(results, type, append = false) {
    if (!append) dom.resultsGrid.replaceChildren();
    if (!results || results.length === 0) {
        renderEmptyState('empty');
        return;
    }

    const seen = new Set();
    const uniqueResults = results.filter(item => {
        const key = item.url || `${item.source || type}:${item.name || ''}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
    });

    uniqueResults.forEach(item => {
        const isFav = state.favorites.some(f => f.url === item.url);
        const isEgyDead = item.source === 'egydead';
        const isWecima = item.source === 'wecima';
        const isFaselhd = item.source === 'faselhd';
        const isSahid4u = item.source === 'sahid4u';
        const isRoyal = item.source === 'royaldrama';
        const badgeText = isEgyDead ? (item.type || 'movie') : isWecima ? (item.type || 'movie') : isFaselhd ? (item.type || 'movie') : isSahid4u ? (item.type || 'movie') : isRoyal ? (item.type || 'movie') : (item.type || type);
        const badgeClass = isEgyDead ? 'type-badge badge-egydead' : isWecima ? 'type-badge badge-wecima' : isFaselhd ? 'type-badge badge-faselhd' : isSahid4u ? 'type-badge badge-sahid4u' : isRoyal ? 'type-badge badge-royaldrama' : 'type-badge';
        let sourceTag;
        if (isEgyDead) {
            sourceTag = '<span class="source-badge source-egydead">EgyDead</span>';
        } else if (isWecima) {
            sourceTag = '<span class="source-badge source-wecima">Wecima</span>';
        } else if (isFaselhd) {
            sourceTag = '<span class="source-badge source-faselhd">FaselHD</span>';
        } else if (isSahid4u) {
            sourceTag = '<span class="source-badge source-sahid4u">Sahid4u</span>';
        } else if (isRoyal) {
            sourceTag = '<span class="source-badge source-royaldrama">Royal Drama</span>';
        } else {
            sourceTag = '<span class="source-badge source-akwam">Akwam</span>';
        }

        // Thumbnail for external source results
        const posterUrl = safeRemoteUrl(isEgyDead ? item.thumbnail : (item.poster || item.thumbnail || ''));
        const thumbUrl = posterUrl;
        const parsedTitle = extractCardTitleMeta(item.name || 'Untitled');
        const itemName = escapeHtml(parsedTitle.title);
        const yearHtml = parsedTitle.year ? `<span class="card-year-pill">${escapeHtml(parsedTitle.year)}</span>` : '';
        const safeBadgeText = escapeHtml(badgeText);
        const thumbHtml = thumbUrl
            ? `<div class="result-thumb"><img src="${escapeHtml(thumbUrl)}" alt="Poster for ${escapeHtml(item.name || 'Untitled')}" width="102" height="142" loading="lazy"></div>`
            : '';

        const shell = document.createElement('div');
        shell.className = 'result-card-shell';
        shell.dataset.source = item.source || 'akwam';
        shell.dataset.type = item.type || type || 'movie';
        shell.dataset.title = item.name || 'Untitled';
        shell.dataset.year = parsedTitle.year || '';
        const cardIndex = dom.resultsGrid.children.length;
        shell.dataset.order = String(cardIndex);
        if (cardIndex < 12) shell.style.setProperty('--enter-delay', `${cardIndex * 32}ms`);
        const div = document.createElement('button');
        div.type = 'button';
        div.className = 'result-item' + (thumbHtml ? ' has-thumb' : '');
        const initialChar = (parsedTitle.title || 'V').trim().charAt(0).toUpperCase();
        div.setAttribute('data-initial', initialChar);
        div.setAttribute('aria-label', `Open ${item.name || 'title'}`);
        div.innerHTML = `
            ${thumbHtml}
            <div class="result-info">
                <div class="result-header">
                    <div class="card-meta-row">
                        ${sourceTag}
                        <span class="${badgeClass}">${safeBadgeText}</span>
                    </div>
                </div>
                <div class="card-title-stack">
                    <span class="card-play-cue" aria-hidden="true">▶ Open</span>
                    ${yearHtml}
                    <h3 dir="auto">${itemName}</h3>
                </div>
            </div>
        `;
        const fav = document.createElement('button');
        fav.className = 'fav-toggle';
        fav.dataset.url = item.url;
        fav.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="${isFav ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"></path></svg>`;
        const poster = div.querySelector('.result-thumb img');
        updateFavoriteButton(fav, isFav);
        poster?.addEventListener('error', () => {
            poster.parentElement.remove();
            div.classList.remove('has-thumb');
        }, { once: true });
        fav.onclick = () => {
            fav.classList.remove('just-toggled');
            void fav.offsetWidth;
            fav.classList.add('just-toggled');
            toggleFavorite(item, badgeText);
        };
        div.onclick = () => { state.modalHistory = []; handleItemClick(item, badgeText); };
        shell.append(div, fav);
        dom.resultsGrid.appendChild(shell);
    });
}

function renderFavorites() {
    dom.favoritesList.innerHTML = '';
    dom.libraryFilter.hidden = state.favorites.length === 0;
    if (state.favorites.length === 0) {
        dom.favoritesList.innerHTML = '<div class="drawer-empty">Your favorites list is empty.</div>';
        return;
    }
    const query = dom.libraryFilter.value.trim().toLocaleLowerCase();
    const matches = state.favorites.filter(item => String(item.name || 'Untitled').toLocaleLowerCase().includes(query));
    if (matches.length === 0) {
        dom.favoritesList.innerHTML = '<div class="drawer-empty" role="status">No saved titles match your search.</div>';
        return;
    }
    matches.forEach((item, index) => {
        const isEgyDead = item.source === 'egydead';
        const isWecima = item.source === 'wecima';
        const isFaselhd = item.source === 'faselhd';
        const isSahid4u = item.source === 'sahid4u';
        const isRoyal = item.source === 'royaldrama';
        let sourceTag;
        if (isEgyDead) {
            sourceTag = '<span class="source-badge source-egydead">EgyDead</span>';
        } else if (isWecima) {
            sourceTag = '<span class="source-badge source-wecima">Wecima</span>';
        } else if (isFaselhd) {
            sourceTag = '<span class="source-badge source-faselhd">FaselHD</span>';
        } else if (isSahid4u) {
            sourceTag = '<span class="source-badge source-sahid4u">Sahid4u</span>';
        } else if (isRoyal) {
            sourceTag = '<span class="source-badge source-royaldrama">Royal Drama</span>';
        } else {
            sourceTag = '<span class="source-badge source-akwam">Akwam</span>';
        }
        const shell = document.createElement('div');
        shell.className = 'drawer-item-shell';
        const div = document.createElement('button');
        div.type = 'button';
        div.className = 'drawer-item';
        div.setAttribute('aria-label', `Open ${item.name || 'title'}`);
        div.innerHTML = `
            <div class="drawer-item-body">
                <div class="card-meta-row">${sourceTag}<span class="type-badge">${escapeHtml(item.type)}</span></div>
                <h4 dir="auto">${escapeHtml(item.name || 'Untitled')}</h4>
            </div>
        `;
        const fav = document.createElement('button');
        fav.className = 'fav-toggle active';
        fav.setAttribute('aria-label', 'Remove from favorites');
        fav.setAttribute('aria-pressed', 'true');
        fav.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"></path></svg>';
        fav.onclick = () => {
            toggleFavorite(item, item.type);
            const remaining = dom.favoritesList.querySelectorAll('.fav-toggle');
            const next = remaining[Math.min(index, remaining.length - 1)] ||
                (dom.libraryFilter.hidden ? dom.closeDrawer : dom.libraryFilter);
            next.focus();
        };
        div.onclick = () => { closeDrawer(); state.modalHistory = []; handleItemClick(item, item.type); };
        shell.append(div, fav);
        dom.favoritesList.appendChild(shell);
    });
}

// ============================================================
//  Unified click dispatcher
// ============================================================
function handleItemClick(item, type) {
    const posterUrl = safeRemoteUrl(item.poster || item.thumbnail || '');
    const modalHeader = dom.mainModal.querySelector('.modal-header');
    if (modalHeader) {
        if (posterUrl) modalHeader.style.setProperty('--modal-backdrop', `url("${posterUrl.replace(/"/g, '\\"')}")`);
        else modalHeader.style.removeProperty('--modal-backdrop');
    }
    const pending = openItem(item, type);
    const active = state.activeItem;
    pending.catch(() => {
        if (active !== state.activeItem) return;
        showModalLoading(false);
        dom.modalTitle.textContent = item.name;
        dom.modalList.textContent = 'Could not load this title. Try again or choose another source.';
    });
}

async function openItem(item, type) {
    state.activeItem = { ...item, type };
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
        return handleAkwamClick(item, type);
    }
}

// ============================================================
//  AKWAM flow  (unchanged logic, just renamed for clarity)
// ============================================================
async function handleAkwamClick(item, type, isBackAction = false) {
    if (type === 'series') {
        openModal('Select Episode', state.modalHistory.length > 0);
        showModalLoading(true);
        const data = await loadModal(apiGetEpisodes(item.url));
        if (!data) return;
        state.currentEpisodes = data.episodes || [];
        showModalLoading(false);

        if (!state.currentEpisodes.length) {
            dom.modalList.textContent = 'No episodes available for this series.';
            return;
        }
        const currentViewRenderer = () => {
            state.activeItem = { ...item, type };
            return handleAkwamClick(item, type, true);
        };

        const bulkDiv = document.createElement('div');
        bulkDiv.className = 'bulk-resolve-card';
        bulkDiv.innerHTML = `
            <div class="bulk-resolve-inputs">
                <label class="bulk-resolve-field">From Ep
                    <input type="number" id="bulkStart" class="bulk-resolve-num" value="1" min="1" max="${state.currentEpisodes.length}">
                </label>
                <label class="bulk-resolve-field">To Ep
                    <input type="number" id="bulkEnd" class="bulk-resolve-num" value="${state.currentEpisodes.length}" min="1" max="${state.currentEpisodes.length}">
                </label>
            </div>
            <button class="btn-primary" id="btnBulkResolve">Resolve range</button>
        `;
        dom.modalList.appendChild(bulkDiv);

        document.getElementById('btnBulkResolve').onclick = () => {
            let start = Math.max(1, Math.min(state.currentEpisodes.length, parseInt(document.getElementById('bulkStart').value) || 1));
            let end = Math.max(1, Math.min(state.currentEpisodes.length, parseInt(document.getElementById('bulkEnd').value) || state.currentEpisodes.length));
            if (start > end) [start, end] = [end, start];
            const selected = state.currentEpisodes.slice(start - 1, end);
            state.modalHistory.push(currentViewRenderer);
            handleBulkResolve(selected);
        };

        renderEpisodeList(dom.modalList, state.currentEpisodes, ep => {
            state.activeItem = { name: ep.name, url: ep.url, source: 'akwam', type: 'movie' };
            dom.shareModalBtn.style.display = 'flex';
            state.modalHistory.push(currentViewRenderer);
            handleQualitySelect(ep.url);
        }, { grid: true });
    } else {
        return handleQualitySelect(item.url);
    }
}

async function handleQualitySelect(url) {
    openModal('Select Quality', state.modalHistory.length > 0);
    showModalLoading(true);
    const data = await loadModal(apiGetQualities(url));
    if (!data) return;
    showModalLoading(false);
    const currentViewRenderer = () => handleQualitySelect(url);

    if (!data.qualities?.length) {
        dom.modalList.textContent = 'No qualities available for this title.';
        return;
    }
    data.qualities.forEach(q => {
        const row = document.createElement('div');
        row.className = 'list-item';
        row.innerHTML = `<span class="quality-tag">${escapeHtml(q.quality)}</span><span class="size-tag">${escapeHtml(q.size)}</span>`;
        row.onclick = () => { state.modalHistory.push(currentViewRenderer); resolveFinalUrl(q); };
        dom.modalList.appendChild(row);
    });
}

async function resolveFinalUrl(choice) {
    openModal('Preparing video…', state.modalHistory.length > 0);
    showModalLoading(true);
    const page = choice.download_url || choice.watch_url || choice.link_id;
    const link = /^https?:/i.test(page) ? page : 'https://' + page;
    const active = state.activeItem;
    const version = modalVersion;
    const data = await apiResolve(link).catch(() => ({}));
    if (version !== modalVersion) return;
    showModalLoading(false);
    const media = remoteMediaUrl(data.url, link);
    const downloads = choice.download_url ? [{
        url: choice.download_url, name: 'Download page', quality: choice.quality, size: choice.size
    }] : [];
    const item = { ...active, name: [active?.name, choice.quality].filter(Boolean).join(' · ') };
    const isDownet = media && /(^|\.)downet\.net$/i.test(new URL(media).hostname);
    renderWatchPanel('akwam', item, {
        direct_urls: media ? [media] : [],
        akwamPage: isDownet ? link : null,
        servers: !media && choice.watch_url ? [{url: choice.watch_url, name: 'Watch'}] : [],
        downloads
    });
    if (media) {
        const copy = document.createElement('button');
        copy.className = 'btn-secondary btn-sm';
        copy.textContent = 'Copy video link';
        copy.onclick = () => copyLinkToClipboard(media, copy);
        dom.modalList.querySelector('.player-resolve-tools').append(copy);
    }
}

function renderEpisodeList(container, episodes, onSelect, options = {}) {
    const listWrap = document.createElement('div');
    if (options.grid) listWrap.className = 'episodes-grid';
    const rows = episodes.map((ep, idx) => {
        const label = String(ep.title || ep.name || `Episode ${idx + 1}`);
        const row = document.createElement('div');
        row.className = 'list-item episode-item';
        row.dataset.epSearch = `${idx + 1} ${label}`.toLowerCase();
        row.innerHTML = `<span class="ep-row-main"><span class="ep-num-badge">${String(idx + 1).padStart(2, '0')}</span><span class="ep-row-title" dir="auto">${escapeHtml(label)}</span></span><span class="size-tag" aria-hidden="true">▶</span>`;
        row.onclick = () => onSelect(ep, idx);
        listWrap.appendChild(row);
        return row;
    });
    if (episodes.length > 12) {
        const bar = document.createElement('div');
        bar.className = 'episode-filter-bar';
        const input = document.createElement('input');
        input.type = 'search';
        input.className = 'episode-filter-input';
        input.placeholder = `Filter ${episodes.length} episodes…`;
        input.setAttribute('aria-label', 'Filter episodes');
        const count = document.createElement('span');
        count.className = 'episode-filter-count';
        count.textContent = `${episodes.length}/${episodes.length}`;
        input.addEventListener('input', () => {
            const q = input.value.trim().toLowerCase();
            let shown = 0;
            rows.forEach(r => {
                const match = !q || r.dataset.epSearch.includes(q);
                r.style.display = match ? '' : 'none';
                if (match) shown++;
            });
            count.textContent = `${shown}/${episodes.length}`;
        });
        bar.append(input, count);
        container.appendChild(bar);
    }
    container.appendChild(listWrap);
}

async function handleBulkResolve(episodesToResolve) {
    if (!episodesToResolve || episodesToResolve.length === 0) return;
    openModal('Bulk Resolving…', state.modalHistory.length > 0);
    dom.modalList.innerHTML = `<div class="modal-status-panel"><p>Processing ${episodesToResolve.length} items in parallel…</p><div class="spinner"></div></div>`;
    try {
        const data = await loadModal(apiBulkResolve(episodesToResolve));
        if (!data) return;
        if (data.results && data.results.length > 0) {
            const linksText = data.results.map(r => r.url).join('\n');
            const blob = new Blob([linksText], { type: 'text/plain' });
            const downloadUrl = URL.createObjectURL(blob);
            dom.modalList.innerHTML = `
                <p class="result-label">Successfully resolved ${data.results.length} links.</p>
                <textarea class="links-box" readonly>${escapeHtml(linksText)}</textarea>
                <div class="bulk-resolve-actions">
                    <button class="btn-primary" id="btnCopyBulk">Copy all</button>
                    <a href="${downloadUrl}" download="links.txt" class="btn-secondary">Download TXT</a>
                </div>`;
            document.getElementById('btnCopyBulk').onclick = e => {
                dom.modalList.querySelector('.links-box').select();
                document.execCommand('copy');
                const btn = e.target;
                const orig = btn.innerText; btn.innerText = 'COPIED!';
                setTimeout(() => btn.innerText = orig, 2000);
            };
        } else {
            dom.modalList.innerHTML = '<p class="modal-error-note">Failed to resolve links.</p>';
        }
    } catch (e) {
        dom.modalList.innerHTML = '<p class="modal-error-note">An error occurred.</p>';
    }
}

async function copyLinkToClipboard(text, btn) {
    try {
        await navigator.clipboard.writeText(text);
        const orig = btn.innerText;
        btn.innerText = 'COPIED!'; btn.classList.add('btn-success');
        setTimeout(() => { btn.innerText = orig; btn.classList.remove('btn-success'); }, 2000);
    } catch (err) { console.error('Clipboard error', err); }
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

async function egyDeadShowSeasons(item) {
    openModal(`${item.name}`, false);
    showModalLoading(true);
    const data = await loadModal(egyDeadGetSeasons(item.url));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    if (seasons.length === 0) {
        // No seasons page – treat as direct watchable
        await egyDeadShowWatch(item);
        return;
    }

    const currentViewRenderer = () => egyDeadShowSeasons(item);
    dom.modalTitle.innerText = `${item.name} — Seasons`;

    seasons.forEach(season => {
        const row = document.createElement('div');
        row.className = 'list-item';
        row.innerHTML = `<span>${escapeHtml(season.name)}</span><span class="size-tag">▶</span>`;
        row.onclick = () => {
            state.modalHistory.push(currentViewRenderer);
            egyDeadShowEpisodes(season);
        };
        dom.modalList.appendChild(row);
    });
}

async function egyDeadShowEpisodes(item) {
    openModal(`${item.name}`, state.modalHistory.length > 0);
    showModalLoading(true);
    const data = await loadModal(egyDeadGetEpisodes(item.url));
    if (!data) return;
    showModalLoading(false);

    const episodes = data.episodes || [];
    dom.modalTitle.innerText = `${item.name} — Episodes`;

    if (episodes.length === 0) {
        dom.modalList.innerHTML = '<p class="modal-empty-note">No episodes found.</p>';
        return;
    }

    const currentViewRenderer = () => egyDeadShowEpisodes(item);

    renderEpisodeList(dom.modalList, episodes, ep => {
        state.activeItem = { name: ep.name, url: ep.url, source: 'egydead', type: 'episode' };
        dom.shareModalBtn.style.display = 'flex';
        state.modalHistory.push(currentViewRenderer);
        egyDeadShowWatch(ep);
    });
}

async function egyDeadShowWatch(item) {
    openModal(`Loading…`, state.modalHistory.length > 0, false);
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

async function faselhdShowSeries(item) {
    openModal(item.name, false);
    showModalLoading(true);
    const slug = item.slug || new URL(item.url).pathname.split('/').filter(Boolean).pop();
    const data = await loadModal(faselhdSeries(slug));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    if (seasons.length === 0 || data.type === 'movie') {
        await faselhdShowDetail(item);
        return;
    }

    dom.modalTitle.innerText = `${item.name} — Seasons`;
    const currentView = () => faselhdShowSeries(item);

    seasons.forEach(s => {
        const row = document.createElement('div');
        row.className = 'list-item';
        row.innerHTML = `<span>${escapeHtml(s.name)}</span><span class="size-tag">▶</span>`;
        row.onclick = () => {
            state.modalHistory.push(currentView);
            faselhdShowEpisodes(item, s);
        };
        dom.modalList.appendChild(row);
    });
}

async function faselhdShowEpisodes(seriesItem, season) {
    openModal(`Season ${season.number || season.name}`, state.modalHistory.length > 0);
    showModalLoading(true);

    const episodes = season.episodes || [];
    showModalLoading(false);

    dom.modalTitle.innerText = `${seriesItem.name} — ${season.name}`;

    if (episodes.length === 0) {
        dom.modalList.innerHTML = '<p class="modal-empty-note">No episodes found.</p>';
        return;
    }

    const currentView = () => faselhdShowEpisodes(seriesItem, season);

    renderEpisodeList(dom.modalList, episodes, ep => {
        state.activeItem = { name: ep.title || ep.name, url: ep.url || '', source: 'faselhd', type: 'movie', post_id: ep.post_id || ep.id };
        dom.shareModalBtn.style.display = 'flex';
        state.modalHistory.push(currentView);
        faselhdShowDetail(state.activeItem);
    });
}

async function faselhdShowDetail(item) {
    openModal('Loading…', state.modalHistory.length > 0);
    showModalLoading(true);

    let detail;
    const postId = item.post_id || item.id;
    if (postId) {
        detail = await loadModal(faselhdPostDetail(postId));
        if (!detail) return;
    } else {
        // Try to get post_id from search
        const searchRes = await loadModal(faselhdSearch(item.name));
        if (!searchRes) return;
        const found = (searchRes.results || []).find(r => r.url === item.url || r.name === item.name);
        const foundId = found && (found.post_id || found.id);
        if (foundId) {
            detail = await loadModal(faselhdPostDetail(foundId));
            if (!detail) return;
        }
    }
    showModalLoading(false);

    renderWatchPanel('faselhd', { ...item, url: detail?.url || item.url }, detail || {});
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

async function wecimaShowSeries(item) {
    openModal(item.name, false);
    showModalLoading(true);
    const data = await loadModal(wecimaSeries(item.url));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    const episodes = data.episodes || [];
    const postId = data.post_id;

    // If single season with episodes already on page, show them directly
    if (seasons.length <= 1 && episodes.length > 0) {
        await wecimaShowEpisodes(item, seasons[0] || { season_number: 1, name: 'Season 1' }, episodes);
        return;
    }

    if (seasons.length === 0) {
        await wecimaShowDetail(item);
        return;
    }

    dom.modalTitle.innerText = `${item.name} — Seasons`;
    const currentView = () => wecimaShowSeries(item);

    seasons.forEach(s => {
        const row = document.createElement('div');
        row.className = 'list-item';
        row.innerHTML = `<span>${escapeHtml(s.name)}</span><span class="size-tag">▶</span>`;
        row.onclick = () => {
            state.modalHistory.push(currentView);
            wecimaShowEpisodes(item, s, null, postId);
        };
        dom.modalList.appendChild(row);
    });
}

async function wecimaShowEpisodes(seriesItem, season, preloadedEpisodes, postId) {
    openModal(`Season ${season.season_number}`, state.modalHistory.length > 0);
    showModalLoading(true);

    let episodes = preloadedEpisodes || [];

    // Load episodes via AJAX if not preloaded
    if (episodes.length === 0 && postId) {
        const data = await loadModal(wecimaEpisodes(postId, season.season_number));
        if (!data) return;
        episodes = data.episodes || [];
    }

    showModalLoading(false);
    dom.modalTitle.innerText = `${seriesItem.name} — S${season.season_number}`;

    if (episodes.length === 0) {
        dom.modalList.innerHTML = '<p class="modal-empty-note">No episodes found.</p>';
        return;
    }

    const currentView = () => wecimaShowEpisodes(seriesItem, season, episodes, postId);

    renderEpisodeList(dom.modalList, episodes, ep => {
        state.activeItem = { name: ep.name, url: ep.url, source: 'wecima', type: 'episode' };
        dom.shareModalBtn.style.display = 'flex';
        state.modalHistory.push(currentView);
        wecimaShowDetail(ep);
    });
}

async function wecimaShowDetail(item) {
    openModal(`Loading…`, state.modalHistory.length > 0);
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

async function sahid4uShowSeasons(item) {
    openModal(item.name, false);
    showModalLoading(true);
    const data = await loadModal(sahid4uGetSeasons(item.url));
    if (!data) return;
    showModalLoading(false);

    const seasons = data.seasons || [];
    if (seasons.length === 0) {
        await sahid4uShowWatch(item);
        return;
    }

    dom.modalTitle.innerText = `${item.name} — Seasons`;
    const currentView = () => sahid4uShowSeasons(item);

    seasons.forEach(s => {
        const row = document.createElement('div');
        row.className = 'list-item';
        row.innerHTML = `<span>${escapeHtml(s.name)}</span><span class="size-tag">▶</span>`;
        row.onclick = () => {
            state.modalHistory.push(currentView);
            sahid4uShowEpisodes(s);
        };
        dom.modalList.appendChild(row);
    });
}

async function sahid4uShowEpisodes(seasonItem) {
    openModal(`${seasonItem.name}`, state.modalHistory.length > 0);
    showModalLoading(true);
    const data = await loadModal(sahid4uGetEpisodes(seasonItem.url));
    if (!data) return;
    showModalLoading(false);

    const episodes = data.episodes || [];
    dom.modalTitle.innerText = `${seasonItem.name} — Episodes`;

    if (episodes.length === 0) {
        dom.modalList.innerHTML = '<p class="modal-empty-note">No episodes found.</p>';
        return;
    }

    const currentView = () => sahid4uShowEpisodes(seasonItem);

    renderEpisodeList(dom.modalList, episodes, ep => {
        state.activeItem = { name: ep.name, url: ep.url, source: 'sahid4u', type: 'episode' };
        dom.shareModalBtn.style.display = 'flex';
        state.modalHistory.push(currentView);
        sahid4uShowWatch(ep);
    });
}

async function sahid4uShowWatch(item) {
    openModal('Loading…', state.modalHistory.length > 0);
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
async function royaldramaDetail(url) {
    const res = await fetch(`/api/royaldrama/detail?url=${encodeURIComponent(url)}`);
    return readResponse(res);
}

async function handleRoyaldramaClick(item) {
    state.modalHistory = [];
    await royaldramaShowDetail(item);
}

async function royaldramaShowDetail(item) {
    openModal(item.name || 'Royal Drama', state.modalHistory.length > 0);
    showModalLoading(true);
    const data = await loadModal(royaldramaDetail(item.url));
    if (!data) return;
    showModalLoading(false);

    const meta = data.metadata || {};
    const name = meta.name || item.name;
    const poster = meta.poster || '';
    const episodes = data.episodes || [];
    const isEpisode = item.type === 'episode';
    const isSeries = data.type === 'series' && episodes.length > 0;

    dom.mainModal.classList.add('modal-wide');
    dom.modalTitle.innerText = name;

    // Episode watch pages also contain the parent series episode list. Respect
    // the searched item and play it directly instead of reopening 100+ rows.
    if (isEpisode) {
        renderWatchPanel('royaldrama', item, data);
        return;
    }

    if (isSeries) {
        royaldramaEpisodes = episodes;
        royaldramaSeriesName = name;

        const currentView = () => royaldramaShowDetail(item);
        dom.modalList.innerHTML = `
            <div class="series-poster-banner">
                ${poster ? `<img src="${escapeHtml(remoteMediaUrl(poster, item.url))}" alt="">` : ''}
                <p>${episodes.length} episodes — pick one to play.</p>
            </div>`;
        renderEpisodeList(dom.modalList, episodes, (ep, idx) => {
            state.activeItem = { name: ep.name, url: ep.url, source: 'royaldrama', type: 'episode' };
            dom.shareModalBtn.style.display = 'flex';
            state.modalHistory.push(currentView);
            royaldramaPlayEpisode(idx);
        });
        return;
    }

    // Movie (or series page without parsed episodes) → play the watch page.
    renderWatchPanel('royaldrama', item, data);
}

let royaldramaEpisodes = [];
let royaldramaSeriesName = '';


async function royaldramaPlayEpisode(idx) {
    const eps = royaldramaEpisodes;
    const ep = eps[idx];
    if (!ep) return;
    openModal(`${royaldramaSeriesName} — ${ep.name}`, state.modalHistory.length > 0);
    
    // Fetch details for the episode to get its servers
    showModalLoading(true);
    const data = await loadModal(royaldramaDetail(ep.url));
    if (!data) return;
    showModalLoading(false);
    
    dom.mainModal.classList.add('modal-wide');
    const nextDisabled = idx <= 0 ? 'disabled' : '';
    const prevDisabled = idx >= eps.length - 1 ? 'disabled' : '';
    
    state.activeItem = { ...ep, source: 'royaldrama', type: 'episode' };
    const navigation = `
        <div class="episode-nav">
            <button class="server-btn" ${prevDisabled} onclick="royaldramaPlayEpisode(${idx + 1})">◀ Prev</button>
            <span class="ep-nav-title">${escapeHtml(ep.name)}</span>
            <button class="server-btn" ${nextDisabled} onclick="royaldramaPlayEpisode(${idx - 1})">Next ▶</button>
        </div>`;
    renderWatchPanel('royaldrama', ep, data, navigation);
}

// ============================================================
//  Search dispatcher
// ============================================================
async function readResponse(response) {
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    return response.json();
}

let searchVersion = 0;
const searchStatus = document.getElementById('searchStatus');
const searches = {
    akwam: apiSearch,
    egydead: egyDeadSearch,
    wecima: wecimaSearch,
    faselhd: faselhdSearch,
    sahid4u: sahid4uSearch,
    royaldrama: royaldramaSearch
};

function sourceSearchUrl(source, query, type) {
    const q = encodeURIComponent(query);
    return {
        akwam: `https://akwam.ss/search?q=${q}&section=${type}`,
        egydead: `https://egydead.skin/?s=${q}`,
        sahid4u: `https://shahidfuryu.day/search?s=${q}`,
        wecima: `https://wecima.cx/?s=${q}`,
        faselhd: `https://faselhd.rip/?s=${q}`,
        royaldrama: `https://e.royal-drama.com/search.php?keywords=${q}`
    }[source];
}

async function searchSource(provider, query, type) {
    let timer;
    try {
        const data = await Promise.race([
            searches[provider](query, type),
            new Promise((_, reject) => {
                timer = setTimeout(() => reject(new Error('Search timed out')), 35000);
            })
        ]);
        const items = Array.isArray(data) ? data : data.results;
        if (!Array.isArray(items)) throw new Error('Invalid search response');
        return items.filter(item => item?.name && safeRemoteUrl(item.url)).map(item => ({
            ...item, source: provider, type: provider === 'akwam' ? type : item.type || 'movie',
            post_id: item.post_id ?? item.id
        }));
    } finally { clearTimeout(timer); }
}

async function doSearch() {
    const query = dom.searchInput.value.trim();
    if (!query) {
        showToast('Enter a title to start searching.', 'warning');
        dom.searchInput.focus();
        return;
    }
    const version = ++searchVersion;
    saveRecentSearch(query);
    syncClearBtn();
    activeFilter.source = 'all';
    activeFilter.type = 'all';
    activeFilter.sort = 'default';
    if (dom.resultsFilterBar) {
        dom.resultsFilterBar.hidden = true;
        dom.resultsFilterBar.replaceChildren();
    }
    const all = state.provider === 'all';
    const jobs = all ? Object.keys(searches).map(source => [source, 'movie']) : [[state.provider, state.type]];
    if (all) jobs.push(['akwam', 'series']);
    const failed = [];
    let remaining = jobs.length;
    showLoading(true);
    setSkeletons(true);
    setResultsLayout(true);
    dom.loading.querySelector('span').textContent = all ? 'Searching six sources…' : 'Searching selected source…';
    searchStatus.textContent = '';
    dom.resultsGrid.replaceChildren();
    state.results = [];
    const seen = new Set();
    await Promise.all(jobs.map(async ([source, type]) => {
        let items;
        try {
            items = await searchSource(source, query, type);
        } catch {
            if (version !== searchVersion) return;
            const label = dom.providerSwitch.querySelector(`[data-value="${source}"]`).textContent.trim();
            const link = document.createElement('a');
            link.textContent = source === 'akwam' ? label + ' ' + type : label;
            link.href = sourceSearchUrl(source, query, type);
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            failed.push(link);
            items = [];
        }
        if (version !== searchVersion) return;
        remaining--;
        const fresh = items.filter(item => {
            if (seen.has(item.url)) return false;
            seen.add(item.url);
            return true;
        });
        if (fresh.length) {
            setSkeletons(false);
            state.results.push(...fresh);
            renderResults(fresh, type, true);
            renderFilterBar();
            applyResultFilters();
        }
        const count = state.results.length;
        searchStatus.textContent = `${count} ${count === 1 ? 'match' : 'matches'} for “${query}”`;
        if (failed.length) {
            searchStatus.append(' · Unavailable here. Try directly: ');
            failed.forEach((link, index) => {
                if (index) searchStatus.append(', ');
                searchStatus.append(link);
            });
        }
        if (!remaining) {
            showLoading(false);
            setSkeletons(false);
            if (!count) renderEmptyState(failed.length === jobs.length ? 'error' : 'empty');
        }
    }));
}

resetSearch();
dom.searchBtn.onclick = doSearch;
dom.searchInput.onkeydown = e => { if (e.key === 'Enter') doSearch(); };
dom.searchInput.addEventListener('input', syncClearBtn);
if (dom.clearSearchBtn) {
    dom.clearSearchBtn.onclick = () => {
        dom.searchInput.value = '';
        syncClearBtn();
        resetSearch();
        dom.searchInput.focus();
    };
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
            showToast(`Source: ${btn.textContent.trim()}`);
        }
        return;
    }
    if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
    const tag = (document.activeElement?.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || document.activeElement?.isContentEditable) return;
    e.preventDefault();
    dom.searchInput.focus();
});

const brandLink = document.querySelector('.brand-lockup');
if (brandLink) {
    brandLink.addEventListener('click', e => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        dom.searchInput.value = '';
        syncClearBtn();
        resetSearch();
        window.scrollTo({ top: 0, behavior: 'smooth' });
    });
}

if (dom.scrollTopBtn) {
    const toggleScrollTop = () => {
        dom.scrollTopBtn.hidden = window.scrollY < 480;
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

function shareActiveItem() {
    if (!state.activeItem) return;
    const data = {
        s: state.activeItem.source,
        t: state.activeItem.type,
        n: state.activeItem.name,
        id: state.activeItem.post_id, slug: state.activeItem.slug,
        u: state.activeItem.url
    };
    const code = encodeShareData(data);
    const shareUrl = `${window.location.origin}${window.location.pathname}?item=${code}`;

    if (navigator.share) {
        navigator.share({
            title: state.activeItem.name,
            text: `Watch ${state.activeItem.name} on ${dom.brandName.innerText || 'Vortex'}`,
            url: shareUrl
        }).catch(err => {
            copyShareUrl(shareUrl);
        });
    } else {
        copyShareUrl(shareUrl);
    }
}

function shareFavoritesList() {
    if (state.favorites.length === 0) {
        showToast('Your favorites list is empty.', 'warning');
        return;
    }
    const data = state.favorites.map(f => ({
        s: f.source,
        t: f.type,
        n: f.name,
        u: f.url,
        id: f.post_id, slug: f.slug, th: f.thumbnail
    }));
    const code = encodeShareData(data);
    const shareUrl = `${window.location.origin}${window.location.pathname}?favs=${code}`;

    if (navigator.share) {
        navigator.share({
            title: 'My Favorites List',
            text: `Check out my favorites list on ${dom.brandName.innerText || 'Vortex'}`,
            url: shareUrl
        }).catch(err => {
            copyShareUrl(shareUrl);
        });
    } else {
        copyShareUrl(shareUrl);
    }
}

function copyShareUrl(url) {
    navigator.clipboard.writeText(url)
        .then(() => showToast('Share link copied to clipboard!'))
        .catch(() => showToast('Failed to copy link.', 'danger'));
}

function openImportDialog(sharedFavs) {
    state.modalHistory = [() => closeModal()];
    openModal('Import Shared Favorites', true);
    
    const count = sharedFavs.length;
    dom.modalList.innerHTML = `
        <div class="import-dialog">
            <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                <polyline points="7 10 12 15 17 10"></polyline>
                <line x1="12" y1="15" x2="12" y2="3"></line>
            </svg>
            <h3>Import Shared List?</h3>
            <p>Someone shared a list of <strong>${count}</strong> favorite titles with you. Would you like to add them to your favorites?</p>
            <div class="import-dialog-actions">
                <button class="btn-primary" id="btnImportConfirm">Import & merge</button>
                <button class="btn-secondary" id="btnImportCancel">Cancel</button>
            </div>
        </div>
    `;
    
    document.getElementById('btnImportCancel').onclick = closeModal;
    document.getElementById('btnImportConfirm').onclick = () => {
        let importedCount = 0;
        sharedFavs.forEach(s => {
            const exists = state.favorites.some(f => f.url === s.u);
            if (!exists) {
                state.favorites.push({
                    source: s.s,
                    type: s.t,
                    name: s.n,
                    url: s.u,
                    post_id: s.id, slug: s.slug, thumbnail: s.th
                });
                importedCount++;
            }
        });
        
        if (importedCount > 0) {
            saveFavorites();
            renderFavorites();
            showToast(`Successfully imported ${importedCount} new favorites!`);
        } else {
            showToast('All items are already in your favorites list.');
        }
        closeModal();
    };
}

function checkUrlParams() {
    const params = new URLSearchParams(window.location.search);
    
    const itemCode = params.get('item');
    if (itemCode) {
        const data = decodeShareData(itemCode);
        if (data && data.s && data.t && data.n && data.u) {
            const item = {
                source: data.s,
                type: data.t,
                name: data.n,
                post_id: data.id, slug: data.slug, url: data.u
            };
            window.history.replaceState({}, document.title, window.location.pathname);
            state.activeItem = item;
            handleItemClick(item, item.type);
            showToast(`Opening shared title: ${item.name}`);
        }
    }
    
    const favsCode = params.get('favs');
    if (favsCode) {
        const sharedFavs = decodeShareData(favsCode);
        if (Array.isArray(sharedFavs) && sharedFavs.length > 0) {
            window.history.replaceState({}, document.title, window.location.pathname);
            openImportDialog(sharedFavs);
        }
    }
}

// Bind click events
dom.shareModalBtn.onclick = shareActiveItem;
dom.shareFavoritesBtn.onclick = shareFavoritesList;

// Run URL parameter check on launch
setTimeout(checkUrlParams, 500);
