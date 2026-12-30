// All embeds and downloads use their original HTTPS URLs. There is no relay.
const PublicPlayer = (() => {
    const {url, title, request, index, clean, template} = PublicDirectory;
    const label = (node, text) => node.getAttribute('title') || node.getAttribute('aria-label') || clean(node.textContent) || text;
    const empty = () => ({servers:[], downloads:[], episodes:[], seasons:[]});
    function push(list, raw, base, name, size = '') {
        const href = url(raw, base);
        if (!href || list.some(row => row.url === href) || list.length >= 24) return;
        const u = new URL(href);
        if (/(^|\.)(?:strmup\.cc|doubleclick\.net|googlesyndication\.com)$/.test(u.hostname)) return;
        list.push({url:href, name:clean(name).slice(0, 50) || u.hostname.replace(/^www\./,''), size});
    }
    function numbered(entries, key) {
        return Object.entries(entries || {}).map(([number, value]) => ({
            name:key + ' ' + number, number:Number(number), value
        })).filter(row => Number.isSafeInteger(row.number)).sort((a,b) => a.number - b.number);
    }
    function episodeNumber(label, href) {
        const digits = value => value.replace(/[٠-٩]/g, d => String(d.charCodeAt(0) - 1632));
        const path = decodeURIComponent(new URL(href).pathname).split('/').pop();
        const number = digits(label).match(/(?:(?:ال)?حلق[ةه]|episode|^)\s*[-:#]?\s*(\d{1,5})\b/i)?.[1] ||
            digits(path).match(/(?:حلق[ةه]|episode)[-_ ]+(\d{1,5})\b/i)?.[1];
        return Number(number) || undefined;
    }
    function orderEpisodes(rows) {
        if (rows.every(row => row.number)) rows.sort((a,b) => a.number - b.number);
    }
    function fromIndex(item, record) {
        const data = empty();
        const egypt = item.source === 'egydead';
        const given = new URL(item.url).pathname;
        const selection = given.match(/\/season\/(\d+)(?:\/episode\/(\d+))?\/?$/) ||
            given.match(/\/season-(\d+)\/episode-(\d+)\/$/);
        const player = selection?.[2] ? record.seasons?.[selection[1]]?.[selection[2]] : record.video || record.player;
        if (player) {
            if (egypt && /^[A-Za-z0-9_-]{1,128}$/.test(player)) {
                push(data.servers, 'https://egybestvid.com/embed-' + player + '.html', item.url);
            } else if (!egypt && /^https:\/\/vidcore\.(?:io|to)\/(?:movie|tv)\/\d+/.test(player)) {
                push(data.servers, player, item.url);
            }
        } else if (record.seasons) {
            for (const season of numbered(record.seasons, tr('Season','الموسم'))) {
                const episodes = numbered(season.value, tr('Episode','حلقة')).map(ep => {
                    const suffix = egypt ? '/season/' + season.number + '/episode/' + ep.number :
                        '/season-' + season.number + '/episode-' + ep.number + '/';
                    return {name:record.name + tr(' · S',' · م') + season.number + tr(' E',' ح') + ep.number, number:ep.number,
                        url:record.url.replace(/\/$/, '') + suffix, type:'episode', source:item.source};
                });
                if (selection?.[1] === String(season.number)) data.episodes = episodes;
                else if (!selection) data.seasons.push({name:season.name, episodes});
            }
        }
        return data;
    }
    function egydead(item, page) {
        const data = empty();
        const path = item.url.replace(/\/season\/\d+.*$/, '').replace(/\/$/,'');
        const name = page.title.name || item.name;
        if (!page.season && !page.episode) {
            for (const season of page.seasons?.data || []) {
                if (season.title_id !== page.title.id || !Number.isInteger(season.number)) continue;
                data.seasons.push({name:tr('Season ','الموسم ') + season.number, url:path + '/season/' + season.number,
                    type:'season', source:item.source});
            }
        }
        for (const ep of page.episodes?.data || []) {
            if (ep.title_id !== page.title.id || !Number.isInteger(ep.season_number) || !Number.isInteger(ep.episode_number)) continue;
            data.episodes.push({name:name + tr(' · S',' · م') + ep.season_number + tr(' E',' ح') + ep.episode_number, number:ep.episode_number,
                url:path + '/season/' + ep.season_number + '/episode/' + ep.episode_number, source:item.source, type:'episode'});
        }
        for (const entry of (page.episode || page.title).videos || []) push(data.servers, entry.src, item.url);
        return data;
    }

    function readLinks(item, root, data) {
        const source = item.source;
        const episodeSelectors = {
            akwam:'a[href*="/episode/"]',
            wecima:'.tabcontent a[href*="watch.php?vid="]',
            royaldrama:'.tabcontent a[href*="watch.php?vid="]',
            faselhd:'.season-list a[href], [id^="season-"] a[href]',
            sahid4u:'.EpisodesList a[href]'
        };
        const groups = new Map();
        for (const anchor of root.querySelectorAll(episodeSelectors[source])) {
            const href = title(source, anchor.getAttribute('href'));
            if (!href || href === item.url || data.episodes.some(ep => ep.url === href)) continue;
            const parent = anchor.closest('[id^="season-"], .tabcontent');
            const text = clean(anchor.querySelector('.episode, h2')?.textContent || label(anchor, tr('Episode','حلقة')));
            const number = episodeNumber(text, href);
            const row = {name:text || tr('Episode','حلقة'), url:href, source, type:'episode', number};
            data.episodes.push(row);
            if (parent) {
                if (!groups.has(parent)) groups.set(parent, []);
                groups.get(parent).push(row);
            }
        }
        if (groups.size > 1) {
            for (const [node, episodes] of groups) {
                orderEpisodes(episodes);
                const toggle = [...root.querySelectorAll('.tablinks[onclick], [aria-controls]')].find(a =>
                    a.getAttribute('aria-controls') === node.id || (a.getAttribute('onclick') || '').includes("'" + node.id + "'"));
                const number = node.id.match(/\d+/)?.[0] || data.seasons.length + 1;
                data.seasons.push({name:clean(toggle?.textContent) || tr('Season ','الموسم ') + number, episodes});
            }
            data.episodes = [];
        } else orderEpisodes(data.episodes);
        const blocked = root.querySelector('[data-watch-player][data-player-locked="true"]');
        if (blocked) { data.locked = true; return; }
        const players = '#player, #Playerholder, [data-watch-player], .WatchServersList, .video-bibplayer';
        for (const node of root.querySelectorAll('video[src], video source[src], a[download][href]')) {
            if (!node.matches('a') && !node.closest(players)) continue;
            const href = url(node.getAttribute('src') || node.getAttribute('href'), item.url);
            if (!PublicMedia.direct(href) || source === 'akwam' && !PublicMedia.cdn(href)) continue;
            const quality = Downloads.resolution(node.getAttribute('label') || node.getAttribute('size') || node.dataset.quality || href);
            push(data.servers, href, item.url, (tr('Direct ','مباشر ') + quality).trim());
        }
        for (const player of root.players || []) push(data.servers, player, item.url);
        const embeds = '.WatchServersList [data-watch], .WatchServersList iframe[src], .list_servers [data-embed], ' +
            '#Playerholder iframe[src], #player iframe[src], [data-watch-player] iframe[src], [data-embed]:not([disabled])';
        for (const node of root.querySelectorAll(embeds)) {
            let src = node.dataset.watch || node.dataset.embed || node.getAttribute('src') || '';
            if (src.startsWith('<')) src = template(src).querySelector('iframe[src]')?.getAttribute('src') || '';
            if (/^(?:https:)?\/\//.test(src)) push(data.servers, src, item.url);
        }
        if (source === 'akwam') {
            for (const a of root.querySelectorAll('a[href]:not(.link-torrent)')) {
                const href = url(a.getAttribute('href'), item.url);
                if (!href) continue;
                const u = new URL(href);
                if (!/^(?:ak\.sv|akwam\.(?:ss|it|to))$/.test(u.hostname)) continue;
                const panel = a.closest('[id^="tab-"]');
                const tab = panel && [...root.querySelectorAll('a[href^="#tab-"]')].find(t => t.getAttribute('href') === '#' + panel.id);
                const quality = clean(tab?.textContent || a.dataset.quality || a.textContent).match(/(?:\d{3,4}\s*p|4k)\b/i)?.[0] || '';
                if (/^\/watch\/\d+/.test(u.pathname)) push(data.servers, href, item.url, 'Watch ' + quality);
                if (/^\/(?:download|link)\/\d+/.test(u.pathname)) {
                    const size = clean(a.textContent).match(/[\d,.]+\s*(?:GB|MB|KB)\b/i)?.[0] || '';
                    push(data.downloads, href, item.url, 'Download ' + quality, size);
                }
            }
        }
        for (const node of root.querySelectorAll('.List--Download--Wecima--Single a[href], .downloadlist a[href], a[href*="downloads.php?vid="], .download-links a[href], .cinema-download a[href]')) {
            const href = url(node.getAttribute('href'), item.url);
            if (!href || node.getAttribute('href').startsWith('#')) continue;
            if (new URL(href).pathname === '/downloads.php' && href !== item.url.replace('/watch.php?', '/downloads.php?')) continue;
            const name = clean(node.textContent);
            push(data.downloads, href, item.url, name || tr('Download page','صفحة التحميل'));
            if (PublicMedia.direct(href)) push(data.servers, href, item.url,
                (tr('Direct ','مباشر ') + Downloads.resolution(name)).trim());
        }
        if (source === 'akwam' && !data.servers.length) {
            for (const link of data.downloads.filter(d => PublicMedia.edition(d.url)))
                push(data.servers, link.url, item.url, link.name.replace('Download', 'Watch'));
        }
    }
    async function detail(item, signal) {
        const value = title(item.source, item.url);
        if (!value) throw new Error('Unknown catalogue address');
        const existing = (await index()).find(row => row.source === item.source &&
            (value === row.url || value.startsWith(row.url.replace(/\/$/, '') + '/season/') ||
             value.startsWith(row.url.replace(/\/$/, '') + '/season-')));
        if (existing && new URL(value).hostname === 'www.faselhd.si') return fromIndex(item, existing);
        const call = action => request(item.source, action, {url:value}, signal);
        try {
            const {page} = await call('title');
            if (item.source === 'egydead') return egydead(item, page);
            const data = empty();
            readLinks(item, page, data);
            if (!data.servers.length && (item.type !== 'series' || (!data.seasons.length && !data.episodes.length)) &&
                (item.source === 'wecima' || item.source === 'royaldrama')) {
                const view = await call('watch').catch(() => null);
                if (view) readLinks(item, view.page, data);
            }
            // Put an embeddable mirror first when the site also publishes
            // servers that require a separate window.
            const rank = entry => PublicMedia.direct(entry.url) ? (Downloads.resolution(entry.name) === '720p' ? -2 : -1) :
                needsHostPage(entry.url) ? 2 : new URL(entry.url).hostname === 'hgcloud.to' ? 0 : 1;
            data.servers.sort((a,b) => rank(a) - rank(b));
            return data;
        } catch (error) {
            if (existing && error.status !== 410 && !signal?.aborted) return fromIndex(item, existing);
            throw error;
        }
    }

    function element(tag, cls, text) {
        const node = document.createElement(tag);
        node.className = cls;
        if (text) node.textContent = text;
        return node;
    }
    function external(text, href, primary = false) {
        const a = element('a', (primary ? 'btn-primary' : 'btn-secondary') + ' btn-sm', text + ' ↗');
        a.href = href;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        return a;
    }
    let pending, panel;
    function stopPlayer() {
        const previous = pending;
        pending = null;
        previous?.abort();
    }
    function cancel() {
        stopPlayer();
        panel?.abort();
        panel = null;
    }

    function alternativeMovie(item, signal) {
        if (item.type !== 'movie' || item.source === 'akwam' || !/^(19|20)\d{2}$/.test(titleMeta(item).year)) return null;
        let pendingMatch;
        return () => pendingMatch ||= (async () => {
            const controller = new AbortController();
            const stop = () => controller.abort();
            signal.addEventListener('abort', stop, {once:true});
            const timer = setTimeout(stop, 11500);
            try {
                for (const provider of ['akwam', 'sahid4u']) {
                    if (signal.aborted || controller.signal.aborted) break;
                    const match = await PublicDirectory.matchingMovie(item, provider, controller.signal).catch(() => null);
                    if (!match || controller.signal.aborted) continue;
                    const data = await detail(match, controller.signal).catch(() => null);
                    if (data?.servers.length && !data.locked && PublicMedia.available(data)) return {item:match, data};
                }
                return null;
            } finally {
                clearTimeout(timer);
                signal.removeEventListener('abort', stop);
            }
        })();
    }

    function downloadPanel(container, item, data, signal, alternate) {
        const links = data.downloads.filter(link => !PublicMedia.direct(link.url));
        const direct = PublicMedia.available(data);
        if (!direct && !links.length && !alternate) return;
        const box = element('details', 'publisher-downloads downloads-section');
        const summary = element('summary', '');
        summary.innerHTML = icon('download') + (direct || alternate ? tr('Download','تحميل') : tr('Download servers','خوادم التحميل')) + icon('next');
        const list = element('div', 'publisher-files');
        const pages = element('div', 'publisher-actions');
        const status = element('p', 'publisher-note');
        status.setAttribute('role', 'status');
        const add = link => {
            const page = new URL(link.url);
            const text = PublicMedia.edition(link.url) ? link.name.replace('Download', tr('Source page','صفحة المصدر')) :
                page.pathname === '/downloads.php' ? tr('All download servers','كل خوادم التحميل') : link.name;
            pages.append(external([text, link.size].filter(Boolean).join(' · '), link.url));
        };
        links.forEach(add);
        box.append(summary, list, status, pages);
        container.append(box);
        let loaded = false, refreshed = 0;
        box.ontoggle = async () => {
            if (!box.open || signal.aborted || loaded && (!refreshed || Date.now() - refreshed < 60000)) return;
            loaded = true;
            refreshed = 0;
            list.replaceChildren();
            status.textContent = tr('Checking files…','جارٍ فحص الملفات…');
            const timeout = new AbortController();
            const stop = () => timeout.abort();
            signal.addEventListener('abort', stop, {once:true});
            const timer = setTimeout(stop, 24000);
            try {
                if (['wecima','royaldrama'].includes(item.source) &&
                        links.some(link => new URL(link.url).pathname === '/downloads.php')) {
                    const view = await request(item.source, 'downloads', {url:item.url}, timeout.signal).catch(() => null);
                    if (signal.aborted) return;
                    if (view) {
                        const extra = empty();
                        readLinks(item, view.page, extra);
                        for (const link of extra.downloads) {
                            if (data.downloads.some(d => d.url === link.url)) continue;
                            data.downloads.push(link);
                            if (!PublicMedia.direct(link.url)) add(link);
                        }
                    }
                }
                let files = await PublicSave.choices(data, timeout.signal);
                let via = '';
                if (!files.length && alternate && !timeout.signal.aborted) {
                    status.textContent = tr('Checking other sources for the same film and year…','نبحث في باقي المصادر عن نفس الفيلم وسنة الإصدار…');
                    const other = await alternate();
                    if (other && !timeout.signal.aborted) {
                        files = await PublicSave.choices(other.data, timeout.signal);
                        via = sourceLabels[other.item.source] + ' · ';
                    }
                }
                if (signal.aborted) return;
                let native = false;
                for (const file of files) {
                    const row = element('div', 'publisher-file');
                    const kind = PublicMedia.playlist(file.url) ? 'HLS' :
                        new URL(file.url).pathname.match(/\.(mp4|m4v|mov|mkv|webm)$/i)?.[1].toUpperCase() || 'Video';
                    const label = [file.quality === 'Original' ? '' : file.quality, kind, file.size].filter(Boolean).join(' · ');
                    // A cross-origin redirect without CORS can still open in the
                    // browser's media viewer. Don't show a one-click save there.
                    const openOnly = !PublicMedia.cdn(file.url) ||
                        /^(?:mycima-my\.com|ednlink\.cddn\.space)$/.test(new URL(file.url).hostname);
                    native ||= openOnly;
                    const download = openOnly ? external(tr('Open & save ','فتح وحفظ ') + label, file.url, true) :
                        element('button', 'btn-primary btn-sm', tr('Download ','تحميل ') + label);
                    download.classList.add('publisher-save');
                    const copy = element('button', 'btn-secondary btn-sm', tr('Copy link','نسخ الرابط'));
                    const message = element('p', 'file-message');
                    message.setAttribute('role', 'status');
                    copy.onclick = () => Downloads.copy(file.url, row);
                    if (!openOnly) download.onclick = async () => {
                        download.disabled = true;
                        try { await PublicSave.save(file.url, message, row, item.name + ' - ' + file.quality, signal); }
                        finally { download.disabled = false; }
                    };
                    row.append(download, copy);
                    if (!openOnly && !PublicMedia.playlist(file.url)) row.append(external(tr('Open file','فتح الملف'), file.url));
                    row.append(message);
                    list.append(row);
                }
                refreshed = Date.now();
                status.textContent = files.length ? via + (native ?
                    tr('For Open & save, use Download or Save video as in the new tab.','بعد «فتح وحفظ» اختَر تنزيل أو حفظ الفيديو في التبويب الجديد.') :
                    tr('Links may expire. Keep this tab open while downloading.','الروابط ممكن تنتهي صلاحيتها. سيب التبويب مفتوح لحد ما التحميل يخلص.')) :
                    pages.childElementCount ? tr('Choose a download server below.','اختر خادم التحميل من القائمة.') : tr('No direct download available for this video.','التحميل المباشر غير متاح للفيديو ده.');
                if (!files.length) {
                    loaded = false;
                    if (!pages.childElementCount) list.append(otherSourcesButton(item));
                }
            } catch {
                loaded = false;
                status.textContent = tr('Could not load files. Reopen to retry.','تعذّر تحميل الملفات. افتح القائمة مرة أخرى للمحاولة.');
            } finally {
                clearTimeout(timer);
                signal.removeEventListener('abort', stop);
            }
        };
    }
    function render(item, data, playNow = false, originalMovie = null) {
        state.activeItem = item;
        openModal(item.name, !!state.modalHistory.length, !!data.servers.length);
        const container = dom.modalList;
        const controls = panel = new AbortController();
        const actions = element('div', 'publisher-actions');
        const publisher = sourceLabels[item.source];
        const rows = data.seasons.length ? data.seasons : data.episodes;
        const alternate = !rows.length && !data.locked && !originalMovie && alternativeMovie(item, controls.signal);
        if (originalMovie) container.append(element('p', 'publisher-note', tr('Direct playback via ','تشغيل مباشر من ') + publisher));
        // Navigation is always to the selected catalogue title, never to an
        // arbitrary embed, a file URL or the original application's relay.
        const href = title(item.source, item.url);
        const source = element('a', (data.servers.length ? 'btn-secondary' : 'btn-primary') + ' btn-sm publisher-source', tr('Open ','فتح ') + publisher);
        let playFirst;
        if (href) {
            source.href = href;
            source.rel = 'noreferrer';
            source.onclick = cancel;
            actions.append(source);
        }
        function useMatch(match) {
            if (controls.signal.aborted || !match) return;
            state.modalHistory.push(() => render(item, data));
            render(match.item, match.data, true, item);
        }
        if (alternate && !data.servers.some(server => PublicMedia.direct(server.url))) {
            const button = element('button', 'btn-primary btn-sm publisher-direct', tr('Play direct','تشغيل مباشر'));
            button.onclick = async () => {
                button.disabled = true;
                button.textContent = tr('Checking direct files…','جارٍ فحص ملفات التشغيل المباشر…');
                const current = pending;
                const match = await alternate();
                if (controls.signal.aborted) return;
                button.disabled = !match;
                button.textContent = match ? tr('Play via ','تشغيل من ') + sourceLabels[match.item.source] : tr('No matching direct file','لا يوجد ملف مباشر مطابق');
                if (current === pending) useMatch(match);
            };
            actions.prepend(button);
        }
        if (data.servers.length) {
            const stage = element('div', 'publisher-video');
            const picker = element('div', 'publisher-actions');
            const selector = data.servers.length > 4 ? element('select', 'publisher-quality') : null;
            if (selector) {
                const label = element('label', 'publisher-server', tr('Server','الخادم'));
                selector.onchange = () => start(selector.selectedIndex);
                label.append(selector);
                picker.append(label);
            }
            const version = modalVersion;
            // Only video editions can be selected from inside our player. A
            // publisher embed stays in the separate list of servers.
            const editions = data.servers.flatMap((entry, value) => {
                if (!PublicMedia.direct(entry.url) && !PublicMedia.edition(entry.url)) return [];
                const label = Downloads.resolution(entry.name);
                if (!label) return [];
                return [{label, value, height:parseInt(label, 10)}];
            });
            // Akwam often lists the largest download first. Start with the
            // moderate edition without reordering any explicit server choices.
            const preferred = navigator.connection?.saveData ? 480 : 720;
            const ranked = [...editions].sort((a, b) => {
                if (a.height <= preferred && b.height <= preferred) return b.height - a.height;
                return a.height - b.height;
            });
            const initial = item.source === 'akwam' ? ranked[0]?.value ?? 0 : 0;
            const first = data.servers[initial];
            const original = external(tr('Open player','فتح المشغّل'), first.url);
            const backdrop = featuredMatch(item)?.backdrop;
            const poster = backdrop && packagedArtwork[backdrop];
            for (const row of editions) {
                const repeated = editions.filter(other => other.label === row.label);
                if (repeated.length > 1) repeated.forEach((edition, i) => {
                    const address = data.servers[edition.value].url.replace('/watch/', '/download/');
                    const size = data.downloads.find(file => file.url === address)?.size;
                    edition.label += ' · ' + (size || i + 1);
                });
            }
            // A second change can arrive during a catalogue request or before
            // the replacement file has metadata. Keep the last usable time.
            let resume = null;
            function capture(video, manual) {
                if (!video) return;
                const time = video.readyState || video.currentTime ? video.currentTime : resume?.time || 0;
                const paused = manual ? video.paused : !video.readyState && resume?.paused;
                resume = {time:video.ended ? 0 : time, rate:video.playbackRate, volume:video.volume,
                    muted:video.muted, paused:paused && !video.ended, fit:video.style.objectFit};
            }
            function resetStage() {
                cancel();
                stage.replaceChildren(play);
                original.hidden = false;
            }
            source.onclick = resetStage;
            function start(i, tried = new Set()) {
                capture(stage.querySelector('video'), !tried.size);
                stopPlayer();
                tried.add(i);
                const entry = data.servers[i];
                const alternative = ranked.find(row => !tried.has(row.value));
                const controller = pending = new AbortController();
                const current = () => version === modalVersion && pending === controller && !controller.signal.aborted && stage.isConnected;
                const failed = async () => {
                    if (!current()) return;
                    const next = alternative?.value ??
                        data.servers.findIndex((server, n) => !tried.has(n) &&
                            (!needsHostPage(server.url) || PublicMedia.edition(server.url)));
                    if (next !== -1 && tried.size < 4) return start(next, tried);
                    if (alternate) {
                        stage.replaceChildren(element('p','publisher-note',tr('Checking another source for this film…','جارٍ البحث عن الفيلم في مصدر آخر…')));
                        const match = await alternate();
                        if (!current()) return;
                        if (match) return useMatch(match);
                    }
                    if (originalMovie) source.href = title(originalMovie.source, originalMovie.url) || href;
                    if (href) source.click();
                };
                source.textContent = tr('Open ','فتح ') + publisher;
                original.href = entry.url;
                original.hidden = false;
                if (selector) selector.selectedIndex = i;
                else [...picker.children].forEach((btn, n) => btn.setAttribute('aria-pressed', String(i === n)));
                if (PublicMedia.direct(entry.url) || PublicMedia.edition(entry.url)) {
                    const files = PublicMedia.playback(entry, data, controller.signal);
                    const prompt = element('div', 'publisher-prompt');
                    const loading = element('span', 'publisher-note', tried.size > 1 ? tr('Trying another server…','بنجرّب خادم تاني…') : tr('Preparing video…','جارٍ تجهيز الفيديو…'));
                    loading.dir = isArabic ? 'rtl' : 'ltr';
                    const currentEdition = editions.find(row => row.value === i);
                    if (currentEdition) loading.append(' · ', element('bdi', '', currentEdition.label));
                    loading.setAttribute('role', 'status');
                    prompt.append(loading);
                    stage.replaceChildren(prompt);
                    async function attempt() {
                        if (!current()) return;
                        const next = await files.next().catch(() => null);
                        if (!current()) return;
                        if (!next || next.done) return failed();
                        const active = new AbortController();
                        controller.signal.addEventListener('abort', () => active.abort(), {once:true});
                        const retry = () => {
                            if (!current() || active.signal.aborted) return;
                            capture(stage.querySelector('video'), false);
                            active.abort();
                            stage.replaceChildren(prompt);
                            attempt();
                        };
                        const quality = editions.length > 1 && editions.some(row => row.value === i)
                            ? [editions, i, value => { if (current() && Number(value) !== i) start(Number(value)); }] : null;
                        PublicMedia.play(stage, next.value.url, item.name, active.signal, retry, resume,
                            {quality, poster, alternative, edition:currentEdition?.label, catalogueKey:href});
                    }
                    attempt();
                    return;
                }
                if (needsHostPage(entry.url)) return failed();
                // A cross-origin frame's load event cannot tell us whether
                // playback worked. Keep a first-party exit visible throughout.
                source.textContent = tr('Not playing? Open ','الفيديو مش شغّال؟ افتح ') + publisher;
                const frame = element('iframe', 'publisher-frame');
                frame.title = item.name + ' · ' + entry.name;
                frame.sandbox = 'allow-scripts allow-same-origin allow-presentation';
                frame.allow = 'autoplay; fullscreen; picture-in-picture';
                frame.allowFullscreen = true;
                frame.referrerPolicy = 'origin';
                frame.addEventListener('error', failed, {signal:controller.signal});
                frame.src = entry.url;
                stage.replaceChildren(frame);
            }
            data.servers.forEach((server, i) => {
                const same = data.servers.filter(other => other.name === server.name);
                const size = data.downloads.find(d => d.url === server.url.replace('/watch/', '/download/'))?.size;
                const label = server.name.replace(/^Watch /, tr('Watch ','شاهد '));
                const name = same.length > 1 ? label + ' · ' + (size || same.indexOf(server) + 1) : label;
                if (selector) return selector.add(new Option(name, i));
                const button = element('button', 'btn-secondary btn-sm', name);
                button.onclick = () => start(i);
                picker.append(button);
            });
            if (selector) selector.selectedIndex = initial;
            if (data.servers.length > 1) container.append(picker);
            const play = element('button', 'btn-primary publisher-play',
                item.source === 'akwam' ? first.name.replace(/^Watch /, tr('Watch ','شاهد ')) : PublicMedia.direct(first.url) ?
                    tr('Play ','تشغيل ') + (Downloads.resolution(first.name) || tr('video','الفيديو')) : tr('Play on ','تشغيل على ') + first.name);
            playFirst = () => start(initial);
            play.onclick = playFirst;
            stage.append(play);
            container.append(stage);
            actions.append(original);
            if (needsHostPage(first.url)) play.textContent = tr('Watch on ','شاهد على ') + publisher;
        }
        if (data.servers.length && rows.length) container.append(actions);
        if (!rows.length || data.servers.length) downloadPanel(container, item, data, controls.signal, alternate);
        if (!data.seasons.length && data.episodes.length && ['akwam','egydead','sahid4u'].includes(item.source)) {
            Downloads.seasonButton(item.source, data.episodes, () => render(item, data), null, item.name, container, PublicSave.season);
        }
        if (rows.length) {
            const buttons = rows.map((row, i) => {
                const button = element('button', 'list-item', row.name || tr('Episode ','الحلقة ') + (i + 1));
                button.dataset.epSearch = button.textContent.toLowerCase();
                button.onclick = () => {
                    state.modalHistory.push(() => render(item, data));
                    if (row.episodes) render({...item, name:item.name + ' · ' + row.name}, {...empty(), episodes:row.episodes});
                    else open(row).catch(() => titleUnavailable());
                };
                return button;
            });
            appendEpisodeFilter(container, buttons);
            container.append(...buttons);
        }
        if (data.servers.length && !rows.length) {
            const more = otherSourcesButton(item);
            more.className = 'btn-secondary btn-sm';
            actions.append(more);
        }
        if (!rows.length && !data.servers.length) {
            const text = data.locked ? tr('This title requires verification on ','هذا العمل يحتاج لتأكيد على ') + publisher + '.' :
                tr('Visit ','افتح ') + publisher + tr(' for its available playback and download options.',' لخيارات المشاهدة والتحميل المتاحة.');
            container.prepend(element('p', 'publisher-note', text));
            actions.append(otherSourcesButton(item));
        }
        if (!actions.isConnected) container.append(actions);
        if (playNow && playFirst) playFirst();
        else if (playNow && href && !rows.length) source.click();
    }
    async function open(item, playNow = false) {
        state.activeItem = item;
        openModal(item.name, !!state.modalHistory.length);
        const current = modalVersion;
        const safe = title(item.source, item.url);
        if (!safe) {
            dom.modalList.append(element('p', 'publisher-note', tr('This shared link is unavailable. Try searching by title.','الرابط غير متاح. جرّب البحث باسم العمل.')), otherSourcesButton(item));
            return;
        }
        showModalLoading(true);
        const version = pending = new AbortController();
        const timer = setTimeout(() => version.abort(), 11500);
        const data = await detail({...item, url:safe}, version.signal).catch(() => empty());
        clearTimeout(timer);
        if (version === pending && current === modalVersion) render(item, data, playNow);
    }
    return {open, detail, cancel};
})();

document.querySelectorAll('button[data-copy]').forEach(button => {
    button.addEventListener('click', () => copyToClipboard(button.dataset.copy, button));
});
