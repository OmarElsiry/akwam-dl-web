// All embeds and downloads use their original HTTPS URLs. There is no relay.
const PublicPlayer = (() => {
    const {url, title, request, index, clean, template} = PublicDirectory;
    const label = (node, text) => node.getAttribute('title') || node.getAttribute('aria-label') || clean(node.textContent) || text;
    const empty = () => ({servers:[], downloads:[], episodes:[], seasons:[]});
    const fileSize = text => SearchTitles.digits(text).replace(/٫/g,'.')
        .match(/(?:^|[^\d,.])(\d+(?:[.,]\d+)*\s*(?:GB|MB|KB|GiB|MiB|KiB))\b/i)?.[1] || '';
    const qualityFor = text => Downloads.resolution(SearchTitles.digits(text));
    const sizeFor = (entry, data) => entry.size ||
        data.downloads.find(d => d.url === entry.url.replace('/watch/', '/download/'))?.size || '';
    function push(list, raw, base, name, size = '') {
        const href = url(raw, base);
        if (!href) return;
        const existing = list.find(row => row.url === href);
        if (existing) {
            // A second listing of the same URL may have a more useful label.
            existing.size ||= size;
            if (qualityFor(name) && !qualityFor(existing.name)) existing.name = clean(name).slice(0, 50);
            return;
        }
        if (list.length >= 24) return;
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
        const path = decodeURIComponent(new URL(href).pathname).split('/').filter(Boolean).pop() || '';
        const simple = SearchTitles.digits(label).match(/^(\d{1,5})(?:\s|$)/);
        return SearchTitles.numbers(label).episode ?? SearchTitles.numbers(path).episode ??
            (simple ? Number(simple[1]) : undefined);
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
                else if (!selection) data.seasons.push({name:season.name, number:season.number, episodes});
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
                    type:'season', number:season.number, source:item.source});
            }
        }
        for (const ep of page.episodes?.data || []) {
            if (ep.title_id !== page.title.id || !Number.isInteger(ep.season_number) || !Number.isInteger(ep.episode_number)) continue;
            data.episodes.push({name:name + tr(' · S',' · م') + ep.season_number + tr(' E',' ح') + ep.episode_number,
                number:ep.episode_number, seasonNumber:ep.season_number,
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
        const seen = new Set(data.episodes.map(ep => ep.url));
        const tabs = [...root.querySelectorAll('.tablinks[onclick], [aria-controls]')];
        function seasonOf(node, text) {
            const toggle = tabs.find(a => a.getAttribute('aria-controls') === node.id ||
                (a.getAttribute('onclick') || '').includes("'" + node.id + "'"));
            const name = clean(toggle?.textContent);
            const id = node.id.match(/^season-(\d{1,3})$/i);
            const number = SearchTitles.labelNumber(name) ?? SearchTitles.numbers(text).season ??
                (id ? Number(id[1]) : null);
            return {name, number};
        }
        for (const anchor of root.querySelectorAll(episodeSelectors[source])) {
            const href = title(source, anchor.getAttribute('href'));
            if (!href || seen.has(href)) continue;
            seen.add(href);
            const parent = anchor.closest('[id^="season-"], .tabcontent');
            const text = clean(anchor.querySelector('.episode, h2')?.textContent || label(anchor, tr('Episode','حلقة')));
            if (href === item.url) {
                if (parent) data.currentSeason = seasonOf(parent, text).number;
                continue;
            }
            const number = episodeNumber(text, href);
            const row = {name:text || tr('Episode','حلقة'), url:href, source, type:'episode', number};
            data.episodes.push(row);
            if (parent) {
                if (!groups.has(parent)) groups.set(parent, []);
                groups.get(parent).push(row);
            }
        }
        if (groups.size) {
            for (const [node, episodes] of groups) {
                orderEpisodes(episodes);
                const {name, number:explicit} = seasonOf(node, episodes[0].name);
                if (groups.size === 1) {
                    if (explicit != null) episodes.forEach(ep => { ep.seasonNumber = explicit; });
                } else {
                    const number = explicit ?? data.seasons.length + 1;
                    data.seasons.push({name:name || tr('Season ','الموسم ') + number, number, episodes});
                }
            }
            if (groups.size > 1) {
                const grouped = new Set([...groups.values()].flat());
                data.episodes = data.episodes.filter(ep => !grouped.has(ep));
            }
        }
        orderEpisodes(data.episodes);
        const blocked = root.querySelector('[data-watch-player][data-player-locked="true"]');
        if (blocked) { data.locked = true; return; }
        const players = '#player, #Playerholder, [data-watch-player], .WatchServersList, .video-bibplayer';
        for (const node of root.querySelectorAll('video[src], video source[src], a[download][href]')) {
            if (!node.matches('a') && !node.closest(players)) continue;
            const href = url(node.getAttribute('src') || node.getAttribute('href'), item.url);
            if (!PublicMedia.direct(href) || source === 'akwam' && !PublicMedia.cdn(href)) continue;
            const quality = qualityFor(node.getAttribute('label') || node.dataset.quality || node.getAttribute('size')) ||
                qualityFor(new URL(href).pathname);
            push(data.servers, href, item.url, (tr('Direct ','مباشر ') + quality).trim(),
                fileSize(node.dataset.size || node.textContent));
        }
        for (const player of root.players || []) push(data.servers, player, item.url);
        const embeds = '.WatchServersList [data-watch], .WatchServersList iframe[src], .list_servers [data-embed], ' +
            '#Playerholder iframe[src], #player iframe[src], [data-watch-player] iframe[src], [data-embed]:not([disabled])';
        for (const node of root.querySelectorAll(embeds)) {
            let src = node.dataset.watch || node.dataset.embed || node.getAttribute('src') || '';
            if (src.startsWith('<')) src = template(src).querySelector('iframe[src]')?.getAttribute('src') || '';
            if (!/^(?:https:)?\/\//.test(src)) continue;
            const href = url(src, item.url);
            if (!href || root.removedPlayers?.has(href)) continue;
            const host = new URL(href).hostname;
            const quality = qualityFor(node.dataset.quality || node.title) || qualityFor(clean(node.textContent));
            push(data.servers, href, item.url, quality ? host + ' · ' + quality : '',
                fileSize(node.dataset.size || node.textContent));
        }
        if (source === 'akwam') {
            const work = new URL(item.url).pathname.match(/^\/(?:movie|episode)\/(\d+)\b/);
            for (const a of root.querySelectorAll('a[href]:not(.link-torrent)')) {
                const href = url(a.getAttribute('href'), item.url);
                if (!href) continue;
                const u = new URL(href);
                if (!/^(?:ak\.sv|akwam\.(?:ss|it|to))$/.test(u.hostname)) continue;
                if (work && /^\/(?:watch|download)\//.test(u.pathname) &&
                    u.pathname.split('/')[3] !== work[1]) continue;
                const panel = a.closest('[id^="tab-"]');
                const tab = panel && [...root.querySelectorAll('a[href^="#tab-"]')].find(t => t.getAttribute('href') === '#' + panel.id);
                const quality = qualityFor(tab?.textContent) || qualityFor(a.dataset.quality || clean(a.textContent));
                const size = fileSize(a.dataset.size || a.textContent);
                if (/^\/watch\/\d+/.test(u.pathname)) push(data.servers, href, item.url, 'Watch ' + quality, size);
                if (/^\/(?:download|link)\/\d+/.test(u.pathname)) {
                    push(data.downloads, href, item.url, 'Download ' + quality, size);
                }
            }
        }
        for (const node of root.querySelectorAll('.List--Download--Wecima--Single a[href], .downloadlist a[href], a[href*="downloads.php?vid="], .download-links a[href], .cinema-download a[href]')) {
            let href = url(node.getAttribute('href'), item.url);
            if (!href || node.getAttribute('href').startsWith('#')) continue;
            if (new URL(href).pathname === '/downloads.php') {
                if (title(source, href.replace('/downloads.php?', '/watch.php?')) !== item.url) continue;
                href = item.url.replace('/watch.php?', '/downloads.php?');
            }
            const name = clean(node.textContent);
            const size = fileSize(node.dataset.size || name);
            push(data.downloads, href, item.url, name || tr('Download page','صفحة التحميل'), size);
            if (PublicMedia.direct(href)) push(data.servers, href, item.url,
                (tr('Direct ','مباشر ') + (qualityFor(node.dataset.quality) || qualityFor(name))).trim(), size);
        }
        // The redundant Shahid4u wrapper can redirect to the host's home
        // page. Prefer its published direct stream when both are available.
        if (source === 'sahid4u' && data.servers.some(server => new URL(server.url).hostname === 'mycima-my.com' &&
            PublicMedia.direct(server.url))) {
            data.servers = data.servers.filter(server => {
                const u = new URL(server.url);
                return u.hostname !== 'mycima-my.com' || !u.searchParams.has('edn_player') || PublicMedia.direct(server.url);
            });
        }
        if (source === 'akwam') {
            for (const link of data.downloads.filter(d => PublicMedia.edition(d.url))) {
                const watch = link.url.replace('/download/', '/watch/');
                if (!data.servers.some(server => server.url === watch))
                    push(data.servers, link.url, item.url, link.name.replace('Download', 'Watch'), link.size);
            }
        }
    }
    // The live catalogue can return the same expired player as the release
    // index. A successful title request alone does not make an HLS choice usable.
    async function checkPlaylists(item, data, signal) {
        if (!['movie','episode'].includes(item.type) || item.source !== 'egydead' || !signal) return data;
        const available = [];
        for (const server of data.servers) {
            const check = PublicMedia.edition(server.url) === 'egydead' ||
                (PublicMedia.cdn(server.url) && PublicMedia.playlist(server.url));
            if (check) {
                server.heights = await PublicMedia.playlistHeights(server, signal);
                if (!server.heights) {
                    data.unavailable = true;
                    continue;
                }
            }
            available.push(server);
        }
        data.servers = available;
        return data;
    }
    async function detail(item, signal, catalogueOnly = false) {
        const value = title(item.source, item.url);
        if (!value) throw new Error('Unknown catalogue address');
        const existing = ['egydead', 'faselhd'].includes(item.source) && (await index()).find(row => row.source === item.source &&
            (value === row.url || value.startsWith(row.url.replace(/\/$/, '') + '/season/') ||
             value.startsWith(row.url.replace(/\/$/, '') + '/season-')));
        if (existing && new URL(value).hostname === 'www.faselhd.si') return fromIndex(item, existing);
        if (signal?.aborted) throw signal.reason;
        item = {...item, url:value};
        const call = action => request(item.source, action, {url:value}, signal);
        try {
            const {page} = await call('title');
            if (item.source === 'egydead') return checkPlaylists(item, egydead(item, page), catalogueOnly ? null : signal);
            const data = empty();
            readLinks(item, page, data);
            if (!catalogueOnly && !data.servers.length && (item.type !== 'series' || (!data.seasons.length && !data.episodes.length)) &&
                (item.source === 'wecima' || item.source === 'royaldrama')) {
                const view = await call('watch').catch(() => null);
                if (view) readLinks(item, view.page, data);
            }
            // Put an embeddable mirror first when the site also publishes
            // servers that require a separate window.
            const rank = entry => {
                if (directServer(entry)) return -1;
                if (needsHostPage(entry.url)) return 2;
                const host = new URL(entry.url).hostname;
                return host === 'hgcloud.to' || (item.source === 'wecima' && host === 'upzur.com') ? 0 : 1;
            };
            data.servers.sort((a,b) => rank(a) - rank(b));
            return data;
        } catch (error) {
            if (existing && error.status !== 410 && !signal?.aborted) {
                return checkPlaylists(item, fromIndex(item, existing), catalogueOnly ? null : signal);
            }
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
    function focusPlayerControl(control) {
        control.focus({preventScroll:true});
        // Wait for the stage to resize. Keep pointer users on the video.
        requestAnimationFrame(() => {
            if (document.activeElement === control &&
                (!CSS.supports('selector(:focus-visible)') || control.matches(':focus-visible'))) {
                control.scrollIntoView({block:'nearest', inline:'nearest', behavior:'instant'});
            }
        });
    }
    function separatePlayers(servers, expanded) {
        const section = element('details', 'publisher-external');
        section.open = expanded;
        const toggle = element('summary', '', tr('Open in a new tab', 'فتح في تبويب جديد') + ' · ' + servers.length);
        toggle.insertAdjacentHTML('beforeend', icon('next'));
        const links = element('div', 'publisher-actions');
        const counts = new Map();
        for (const server of servers) {
            const host = new URL(server.url).hostname;
            const count = (counts.get(host) || 0) + 1;
            counts.set(host, count);
            const link = external(host + (count > 1 ? ' (' + count + ')' : ''), server.url);
            link.dir = 'ltr';
            links.append(link);
        }
        section.append(toggle, links);
        return section;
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

    const directServer = entry => PublicMedia.direct(entry.url) || !!PublicMedia.edition(entry.url);
    function editionsFor(data) {
        const rows = data.servers.flatMap((entry, value) => {
            const label = directServer(entry) && Downloads.resolution(entry.name);
            return label ? [{label, value, height:parseInt(label, 10)}] : [];
        });
        for (const row of rows) {
            const same = rows.filter(other => other.height === row.height);
            const size = sizeFor(data.servers[row.value], data);
            if (size || same.length > 1) row.label += ' · ' + (size || same.indexOf(row) + 1);
        }
        return rows;
    }
    const preferMedium = (a, b) => a.height <= 480 && b.height <= 480 ? b.height - a.height : a.height - b.height;

    function addEditions(row, name, options, choose) {
        for (const {value,label,height} of options) {
            const button = element('button', 'movie-quality');
            if (height === 480) button.classList.add('medium-edition');
            button.innerHTML = icon('play');
            button.append(element('bdi','',label));
            button.setAttribute('aria-label', name + ' · ' + label);
            button.onclick = () => choose(value);
            row.append(button);
        }
    }

    // In grouped search results the matching title URLs are already known.
    // Only request metadata from the two catalogues with labelled editions.
    function groupEditions(items, rows, back) {
        const controls = panel ||= new AbortController();
        const editions = new Map();
        for (const [i, item] of items.entries()) {
            const provider = item.source, row = rows[i];
            if (!['akwam','sahid4u'].includes(provider) || item.type !== 'movie' ||
                item.catalogue_only || !isDiscoveryPick(item) || !title(provider, item.url)) continue;
            const key = groupKey(item);
            if (!editions.has(key)) editions.set(key, new Map());
            const known = editions.get(key);
            const controller = new AbortController();
            const stop = () => controller.abort();
            controls.signal.addEventListener('abort', stop, {once:true});
            const signal = controller.signal;
            const timeout = setTimeout(stop, 9500);
            detail(item, signal).then(data => {
                if (signal.aborted || !row.isConnected || data.seasons.length || data.episodes.length || data.locked) return;
                const options = editionsFor(data).sort(preferMedium);
                if (!options.length) return;
                known.set(provider, {item, data});
                const buttons = element('div', 'choice-editions');
                const open = row.querySelector('.list-item');
                const name = row.dataset.edition || sourceLabels[provider];
                row.classList.add('has-editions');
                open.querySelector('span').textContent = name;
                open.onclick = () => {
                    state.modalHistory = [back];
                    render(item, data, false, {known});
                };
                addEditions(buttons, name, options, value => {
                    state.modalHistory = [back];
                    render(item, data, true, {selected:value, known});
                });
                open.after(buttons);
            }).catch(() => { /* The normal title button remains available. */ })
                .finally(() => {
                    clearTimeout(timeout);
                    controls.signal.removeEventListener('abort', stop);
                });
        }
    }

    // Inspect catalogue metadata only. Never load an iframe or a video until
    // the viewer picks it. One slow publisher cannot block the other rows.
    function movieSources(item, signal, choose, known) {
        if (item.type !== 'movie' || !/^(19|20)\d{2}$/.test(titleMeta(item).year)) return null;
        const providers = ['akwam','sahid4u','egydead','faselhd','wecima','royaldrama'].filter(s => s !== item.source);
        const panel = element('details', 'downloads-section movie-sources');
        const summary = element('summary', '');
        summary.innerHTML = icon('play') + tr('Other sources & quality','مصادر وجودات تانية') + icon('next');
        const list = element('div', 'movie-source-list');
        const status = element('p', 'publisher-note');
        status.setAttribute('role', 'status');
        const retry = element('button','btn-secondary btn-sm',tr('Check again','إعادة الفحص'));
        retry.hidden = true;
        panel.append(summary, list, status, retry);
        let lookup, complete;
        const waiting = new Set();
        const notify = () => { for (const wake of waiting) wake(); };
        function display(match) {
            const {item:other, data} = match;
            const name = sourceLabels[other.source];
            const row = element('div', 'movie-source');
            row.dataset.source = other.source;
            const order = providers.indexOf(other.source);
            row.append(element('strong', '', name));
            const options = editionsFor(data).sort(preferMedium);
            if (!options.length) {
                const direct = data.servers.findIndex(directServer);
                const value = direct >= 0 ? direct : data.servers.findIndex(s => !needsHostPage(s.url));
                if (value < 0) {
                    const href = title(other.source, other.url);
                    if (!href) return;
                    const label = data.locked ? tr('Verification required','يتطلب تأكيد') :
                        data.unavailable ? tr('Source page only','صفحة المصدر فقط') : tr('Open source','فتح المصدر');
                    row.append(external(label, href));
                } else {
                    const href = data.servers[value].url;
                    const label = direct < 0 ? tr('Embedded player','مشغّل خارجي') :
                        PublicMedia.playlist(href) || PublicMedia.edition(href) === 'egydead' ? 'HLS' : tr('Play','تشغيل');
                    options.push({value, label});
                }
            }
            addEditions(row, name, options, value => choose(match, value));
            list.insertBefore(row, [...list.children].find(child => providers.indexOf(child.dataset.source) > order) || null);
        }
        function check() {
            if (lookup || signal.aborted) return lookup;
            status.textContent = tr('Checking the same film and year…','بنراجع نفس الفيلم وسنة الإصدار…');
            retry.hidden = true;
            const queue = providers.slice();
            complete = false;
            let missed = false;
            async function probe() {
                while (queue.length && !signal.aborted) {
                    const provider = queue.shift();
                    const controller = new AbortController();
                    const stop = () => controller.abort();
                    signal.addEventListener('abort', stop, {once:true});
                    const timer = setTimeout(stop, 9500);
                    try {
                        let match = known.get(provider);
                        if (!match) {
                            const other = await PublicDirectory.matchingMovie(item, provider, controller.signal);
                            if (!other || controller.signal.aborted) continue;
                            const data = await detail(other, controller.signal).catch(() => {
                                missed = true;
                                return empty();
                            });
                            if (signal.aborted || data.episodes.length || data.seasons.length) continue;
                            match = {item:other, data};
                            if (data.servers.length && !data.locked) known.set(provider, match);
                        }
                        display(match);
                        notify();
                    } catch { missed = true; }
                    finally {
                        clearTimeout(timer);
                        signal.removeEventListener('abort', stop);
                    }
                }
            }
            lookup = Promise.all([probe(), probe()]).then(() => {
                complete = true;
                notify();
                if (signal.aborted) return;
                status.textContent = list.childElementCount ? '' : missed
                    ? tr('Some sources did not respond. Try again or search by title.','بعض المصادر مردّتش. جرّب تاني أو ابحث بالاسم.')
                    : tr('No other matching release found.','ملقيناش نسخة تانية مطابقة.');
                retry.hidden = !!list.querySelector('button') && !missed;
            });
            return lookup;
        }
        // A published player may have no downloadable files. Keep checking
        // newly available sources, but never outlive the download request.
        async function downloads(timeout) {
            check();
            const tried = new Set();
            while (!timeout.aborted) {
                const provider = providers.find(p => !tried.has(p) && known.has(p) && PublicMedia.available(known.get(p).data));
                if (provider) {
                    tried.add(provider);
                    const files = await PublicSave.choices(known.get(provider).data, timeout).catch(() => []);
                    if (files.length) return {provider, files};
                } else if (complete) return;
                else await new Promise(resolve => {
                    const wake = () => {
                        waiting.delete(wake);
                        timeout.removeEventListener('abort', wake);
                        resolve();
                    };
                    waiting.add(wake);
                    timeout.addEventListener('abort', wake, {once:true});
                });
            }
        }
        retry.onclick = () => {
            lookup = null;
            list.replaceChildren();
            summary.focus();
            check();
        };
        panel.ontoggle = () => { if (panel.open) check(); };
        return {panel, downloads, reveal() { panel.open = true; check(); }};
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
            pages.append(external([text, !fileSize(text) && link.size].filter(Boolean).join(' · '), link.url));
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
                    const other = await alternate(timeout.signal);
                    if (other && !timeout.signal.aborted) {
                        files = other.files;
                        via = sourceLabels[other.provider] + ' · ';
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
    // A second change can arrive during a catalogue request or before
    // the replacement file has metadata. Keep the last usable time.
    function capture(video, resume, manual) {
        if (!video) return resume;
        const time = video.readyState || video.currentTime ? video.currentTime : resume?.time || 0;
        const paused = manual ? video.paused : !video.readyState && resume?.paused;
        return {time:video.ended ? 0 : time, rate:video.playbackRate, volume:video.volume,
            duration:video.readyState ? video.duration : resume?.duration, crossSource:!video.readyState && resume?.crossSource,
            muted:video.muted, paused:paused && !video.ended, fit:video.style.objectFit};
    }

    // Both the single-title player and the episode chooser share one media
    // transport. The caller owns the decision to try a different edition.
    function playServer(stage, item, data, i, {signal, editions, alternative, resume, poster, change, retrying, failed}) {
        const current = () => !signal.aborted && stage.isConnected;
        const entry = data.servers[i];
        if (directServer(entry)) {
            const files = PublicMedia.playback(entry, data, signal);
            const prompt = element('div', 'publisher-prompt');
            const loading = element('span', 'publisher-note', retrying ? tr('Trying another server…','بنجرّب خادم تاني…') : tr('Preparing video…','جارٍ تجهيز الفيديو…'));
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
                if (!next || next.done) return failed(resume);
                const active = new AbortController();
                signal.addEventListener('abort', () => active.abort(), {once:true});
                const retry = () => {
                    if (!current() || active.signal.aborted) return;
                    resume = capture(stage.querySelector('video'), resume, false);
                    active.abort();
                    stage.replaceChildren(prompt);
                    attempt();
                };
                const quality = editions.length > 1 && editions.some(row => row.value === i)
                    ? [editions, i, value => { if (current() && Number(value) !== i) change(Number(value)); }] : null;
                PublicMedia.play(stage, next.value.url, item.name, active.signal, retry, resume,
                    {quality, poster, alternative, edition:currentEdition?.label, catalogueKey:item.url});
            }
            attempt();
            return;
        }
        if (needsHostPage(entry.url)) return failed(resume);
        // The catalogue filters confirmed missing pages. A cross-origin
        // frame's load event gives no further signal about video playback.
        const frame = element('iframe', 'publisher-frame');
        frame.title = item.name + ' · ' + entry.name;
        frame.sandbox = 'allow-scripts allow-same-origin allow-presentation';
        frame.allow = 'autoplay; fullscreen; picture-in-picture';
        frame.allowFullscreen = true;
        frame.referrerPolicy = 'origin';
        frame.addEventListener('error', () => failed(resume), {signal});
        signal.addEventListener('abort', () => frame.remove(), {once:true});
        frame.src = entry.url;
        stage.replaceChildren(frame);
    }

    function episode(item) {
        state.activeItem = item;
        openModal(item.name, !!state.modalHistory.length, true);
        panel = new AbortController();
        return EpisodePlayers.mount(panel.signal, {
            detail, directServer, sizeFor, playServer, capture, downloadPanel, preferMedium, external, element, focusPlayerControl
        });
    }

    function render(item, data, playNow = false, {selected, known = new Map(), position = null, expanded = false} = {}) {
        state.activeItem = item;
        // Keep the original indices for the quality menu and the Back stack.
        // Separate-only hosts never enter the iframe or automatic retry queue.
        const inline = [], separate = [];
        data.servers.forEach((server, index) => {
            if (!directServer(server) && needsHostPage(server.url)) separate.push(server);
            else inline.push(index);
        });
        const embeddedMovie = item.type === 'movie' && inline.length && !data.servers.some(directServer);
        openModal(item.name, !!state.modalHistory.length, !!inline.length && !embeddedMovie);
        const container = dom.modalList;
        const controls = panel = new AbortController();
        const actions = element('div', 'publisher-actions');
        const publisher = sourceLabels[item.source];
        const rows = data.seasons.length ? data.seasons : data.episodes;
        filmRatings.add(container, item, 'detail');
        const alternatives = !rows.length && movieSources(item, controls.signal, useMatch, known);
        if (alternatives && data.servers.length && !data.locked) known.set(item.source, {item, data});
        if (selected !== undefined && playNow) container.append(element('p', 'publisher-note', tr('Playing via ','التشغيل من ') + publisher));
        // Navigation is always to the selected catalogue title, never to an
        // arbitrary embed, a file URL or the original application's relay.
        const href = title(item.source, item.url);
        const source = element('a', 'btn-secondary btn-sm publisher-source', tr('Open ','فتح ') + publisher);
        let playFirst;
        if (href) {
            source.href = href;
            source.rel = 'noreferrer';
            source.onclick = cancel;
            actions.append(source);
        }
        let resume = position, activeIndex = selected;
        function useMatch(match, value) {
            if (controls.signal.aborted || !match) return;
            const video = container.querySelector('video');
            if (video?.readyState && !video.ended) resume = {time:video.currentTime, rate:video.playbackRate,
                muted:video.muted, volume:video.volume, fit:video.style.objectFit, paused:video.paused, duration:video.duration};
            state.modalHistory.push((time, duration) => {
                const previous = time > 0 && Math.abs(duration - resume?.duration) <= 2 ? {...resume, time} : resume;
                render(item, data, false, {selected:activeIndex, known, position:previous, expanded:true});
            });
            render(match.item, match.data, true, {selected:value, known, position:resume && {...resume, crossSource:true}});
        }
        if (inline.length) {
            const stage = element('div', 'publisher-video');
            // An idle third-party player has no preview. Leave room for
            // the direct editions and expand the stage only on demand.
            if (embeddedMovie) stage.classList.add('publisher-compact');
            const picker = element('div', 'publisher-actions');
            const selector = inline.length > 4 ? element('select', 'publisher-quality') : null;
            if (selector) {
                picker.classList.add('publisher-picker');
                const label = element('label', 'publisher-server');
                label.append(element('span', '', tr('Server','الخادم')));
                selector.onchange = () => start(Number(selector.value));
                label.append(selector);
                picker.append(label);
            }
            const version = modalVersion;
            // Only video editions can be selected from inside our player. A
            // publisher embed stays in the separate list of servers.
            const editions = editionsFor(data);
            const ranked = [...editions].sort(preferMedium);
            const initial = inline.includes(selected) ? selected : ranked[0]?.value ?? inline[0];
            const first = data.servers[initial];
            const original = external(tr('Open player','فتح المشغّل'), first.url);
            const nextServer = element('button', 'btn-secondary btn-sm publisher-next', tr('Next server','السيرفر التالي'));
            nextServer.hidden = true;
            function nextMirror(index, tried) {
                const after = inline.indexOf(index) + 1;
                return [...inline.slice(after), ...inline.slice(0, after)].find(value => !tried?.has(value));
            }
            nextServer.onclick = () => start(nextMirror(activeIndex));
            const backdrop = featuredMatch(item)?.backdrop;
            const poster = backdrop && packagedArtwork[backdrop];
            function resetStage() {
                cancel();
                stage.replaceChildren(play);
                original.hidden = false;
                nextServer.hidden = true;
            }
            source.onclick = resetStage;
            function start(i, tried = new Set()) {
                const restoreFocus = stage.contains(document.activeElement) || document.activeElement === nextServer;
                stage.classList.remove('publisher-compact');
                if (embeddedMovie) {
                    dom.mainModal.classList.add('modal-wide');
                    dom.modalExpandBtn.style.display = 'inline-flex';
                }
                activeIndex = i;
                resume = capture(stage.querySelector('video'), resume, !tried.size);
                stopPlayer();
                tried.add(i);
                const entry = data.servers[i];
                const alternative = ranked.find(row => !tried.has(row.value));
                const controller = pending = new AbortController();
                const current = () => version === modalVersion && pending === controller && !controller.signal.aborted && stage.isConnected;
                const failed = () => {
                    if (!current()) return;
                    const next = alternative?.value ?? nextMirror(i, tried);
                    if (next !== undefined) return start(next, tried);
                    const hadFocus = stage.contains(document.activeElement) || document.activeElement === original;
                    stopPlayer();
                    known.delete(item.source);
                    const error = element('div','publisher-prompt publisher-failed');
                    const message = element('p', 'publisher-note', tr('This source could not play the video.','تعذّر تشغيل الفيديو من المصدر ده.'));
                    message.setAttribute('role', 'status');
                    const retry = element('button','btn-secondary btn-sm',tr('Try again','حاول تاني'));
                    retry.onclick = () => start(i);
                    error.append(message, retry);
                    stage.classList.add('publisher-compact');
                    stage.replaceChildren(error);
                    original.hidden = true;
                    nextServer.hidden = true;
                    if (hadFocus) focusPlayerControl(retry);
                    if (alternatives) alternatives.reveal();
                };
                source.textContent = tr('Open ','فتح ') + publisher;
                original.href = entry.url;
                original.hidden = false;
                nextServer.hidden = inline.length < 2 || directServer(entry);
                if (selector) selector.value = String(i);
                else [...picker.children].forEach((btn, n) => btn.setAttribute('aria-pressed', String(i === inline[n])));
                // Replacing Play, Retry or a focused frame must not strand a TV remote on the document.
                if (restoreFocus) {
                    const control = !nextServer.hidden ? nextServer : selector || picker.querySelector('[aria-pressed="true"]');
                    focusPlayerControl(control?.isConnected ? control : source);
                }
                if (inline.length === 1 && !directServer(entry)) source.textContent = tr('Not playing? Open ','الفيديو مش شغّال؟ افتح ') + publisher;
                playServer(stage, item, data, i, {
                    signal:controller.signal, editions, alternative, resume, poster, change:start,
                    retrying:tried.size > 1, failed:position => { resume = position; failed(); }
                });
            }
            inline.forEach(i => {
                const server = data.servers[i];
                const same = data.servers.filter(other => other.name === server.name);
                const size = sizeFor(server, data);
                const label = server.name.replace(/^Watch /, tr('Watch ','شاهد '));
                const name = size || same.length > 1 ? label + ' · ' + (size || same.indexOf(server) + 1) : label;
                if (selector) return selector.add(new Option(name, i));
                const button = element('button', 'btn-secondary btn-sm', name);
                button.onclick = () => start(i);
                picker.append(button);
            });
            if (selector) selector.value = String(initial);
            if (inline.length > 1) container.append(picker);
            const play = element('button', (embeddedMovie ? 'btn-secondary' : 'btn-primary') + ' publisher-play',
                item.source === 'akwam' ? first.name.replace(/^Watch /, tr('Watch ','شاهد ')) : PublicMedia.direct(first.url) ?
                    tr('Play ','تشغيل ') + (Downloads.resolution(first.name) || tr('video','الفيديو')) :
                    embeddedMovie ? tr('Play via ','تشغيل من ') + publisher : tr('Play on ','تشغيل على ') + first.name);
            playFirst = () => {
                if (resume && !playNow) resume.paused = false;
                start(initial);
            };
            play.onclick = playFirst;
            stage.append(play);
            container.append(stage);
            if (selector) picker.append(nextServer);
            else if (inline.length > 1) actions.prepend(nextServer);
            actions.append(original);
            if (PublicMedia.edition(first.url) === 'egydead') play.textContent = tr('Watch on ','شاهد على ') + publisher;
            if (embeddedMovie) play.insertAdjacentHTML('afterbegin', icon('play'));
        }
        if (data.servers.length && rows.length) container.append(actions);
        if (separate.length) container.append(separatePlayers(separate, !inline.length));
        if (alternatives) {
            container.append(alternatives.panel);
            if (expanded || !data.servers.some(directServer)) alternatives.reveal();
        }
        if (!rows.length || data.servers.length) downloadPanel(container, item, data, controls.signal, !data.locked && alternatives?.downloads);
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
        if (!rows.length || (separate.length && !inline.length)) {
            const more = otherSourcesButton(item);
            more.className = 'btn-secondary btn-sm';
            actions.append(more);
        }
        if (!rows.length && !data.servers.length) {
            const text = data.locked ? tr('This title requires verification on ','هذا العمل يحتاج لتأكيد على ') + publisher + '.' :
                tr('Playback is unavailable on ','التشغيل مش متاح حاليًا على ') + publisher + '.';
            container.prepend(element('p', 'publisher-note', text));
        }
        if (!actions.isConnected) container.append(actions);
        if (playNow && playFirst) playFirst();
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
        if (version !== pending || current !== modalVersion) return;
        render({...item, url:safe}, data, playNow);
    }
    return {open, episode, detail, groupEditions, cancel};
})();

document.querySelectorAll('button[data-copy]').forEach(button => {
    button.addEventListener('click', () => copyToClipboard(button.dataset.copy, button));
});
