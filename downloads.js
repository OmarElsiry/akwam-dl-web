// File choices live only for the open dialog. Export catalogue-backed links so a
// download manager can open them later, even on a different server instance.
const Downloads = (() => {
    let active;
    let workerReady;

    // Start installing while the quality list loads. Direct attachments also
    // work without a service worker, e.g. in a private or insecure context.
    function prepareAkwam() {
        if (!('serviceWorker' in navigator)) return;
        if (!workerReady) workerReady = (async () => {
            const registration = await navigator.serviceWorker.register('/download-worker.js', {
                scope: '/api/akwam-stream'
            });
            if (registration.active) return;
            const worker = registration.installing || registration.waiting;
            if (!worker) return;
            await new Promise(resolve => {
                const changed = () => {
                    if (worker.state === 'activated' || worker.state === 'redundant') {
                        worker.removeEventListener('statechange', changed);
                        resolve();
                    }
                };
                worker.addEventListener('statechange', changed);
                changed();
            });
        })().catch(() => {});
        return workerReady;
    }

    function cancel() {
        active?.abort();
        active = null;
    }

    function start() {
        cancel();
        active = new AbortController();
        return active.signal;
    }

    function fileLink(path, title, height = 0) {
        const url = new URL(path, location.origin);
        const akwam = url.pathname === '/api/akwam-stream';
        if (url.origin !== location.origin || url.username || url.password ||
            !(akwam || /^\/api\/download\/(?:[\w-]+\/)?[\w-]+$/.test(url.pathname))) {
            throw new Error('Download link unavailable');
        }
        if (height && !akwam) url.searchParams.set('height', height);
        url.searchParams.set(akwam ? 'download' : 'filename', title || 'video');
        return url.href;
    }

    function akwamPath(choice) {
        const raw = choice.download_url || choice.watch_url || choice.link_id || '';
        try {
            const page = new URL(/^https?:/i.test(raw) ? raw : 'https://' + raw);
            if (!/^(?:ak\.sv|akwam\.(?:to|it|ss))$/i.test(page.host) || page.username || page.password ||
                !/^\/(?:watch|download|link)\/\d+/.test(page.pathname)) return '';
            const params = new URLSearchParams({url:page.href});
            const quality = resolution(choice.quality);
            if (quality) {
                params.set('quality', quality);
                if (choice.watch_url && page.pathname.startsWith('/download/')) {
                    params.set('watch', new URL(choice.watch_url, page).href);
                }
            }
            return '/api/akwam-stream?' + params;
        } catch { return ''; }
    }

    function titlePath(source, item, server) {
        const {hostname, searchParams} = new URL(server.url);
        const query = new URLSearchParams({url:item.url || '', host:hostname});
        if (source === 'sahid4u' && hostname === 'mycima-my.com') {
            const player = ['edn_player', 'mycimafsd', 'vidoneplayer'].find(name => searchParams.has(name));
            if (player) query.set('player', player);
        }
        if (server.quality) query.set('quality', server.quality);
        if (source === 'faselhd' && (item.post_id || item.id)) query.set('post_id', item.post_id || item.id);
        return '/api/download/title/' + source.toLowerCase() + '?' + query;
    }

    function resolution(text) {
        const s = String(text || '').trim();
        if (/\b4k\b/i.test(s)) return '2160p';
        const match = s.match(/(?:^|\D)([1-9]\d{2,3})\s*p\b/i) || s.match(/^([1-9]\d{2,3})$/);
        return match ? match[1] + 'p' : '';
    }

    const rank = value => parseInt(value, 10) || 0;
    const descending = (a, b) => rank(b) - rank(a);
    function sizeLabel(file) {
        if (file.size) return file.size;
        if (!file.bytes) return '';
        const mb = file.bytes / 1048576;
        return mb >= 1024 ? (mb / 1024).toFixed(2) + ' GB' : Math.max(1, Math.round(mb)) + ' MB';
    }

    function fileOrigin(file) {
        return file.source === 'egydead' ? 'EgyDead' : '';
    }

    function editionName(title, file) {
        return [title, fileOrigin(file), file.quality].filter(Boolean).join(' - ');
    }

    async function files(source, item, signal) {
        const controller = new AbortController();
        const stop = () => controller.abort();
        signal.addEventListener('abort', stop, {once:true});
        const timer = setTimeout(stop, 50000);
        try {
            const response = await fetch('/api/download-options/' + source, {
                method: 'POST', signal: controller.signal,
                headers: {'Content-Type':'application/json'},
                body: JSON.stringify({url: item.url || '', post_id: Number(item.post_id || item.id) || 0})
            });
            if (!response.ok) throw new Error('Could not check files');
            const {qualities} = await response.json();
            const choices = new Map();
            for (const file of qualities || []) {
                // Reject alternate-provider links from cached FaselHD responses.
                if (source === 'faselhd' && ((file?.source && file.source !== source) ||
                        typeof file?.url !== 'string' || !file.url.startsWith('/api/download/title/faselhd?'))) continue;
                try { fileLink(file.url); } catch { continue; }
                const quality = resolution(file.quality) || 'Original';
                if (!choices.has(quality)) choices.set(quality, {...file, quality});
            }
            return [...choices.values()].sort((a, b) => descending(a.quality, b.quality));
        } finally {
            clearTimeout(timer);
            signal.removeEventListener('abort', stop);
        }
    }

    async function copy(text, anchor) {
        try {
            await navigator.clipboard.writeText(text);
            showToast(text.includes('\n') ? tr('Links copied','تم نسخ الروابط') : tr('Link copied','تم نسخ الرابط'));
        } catch {
            if (!anchor.isConnected) return;
            const box = document.createElement('textarea');
            box.className = 'links-box';
            box.readOnly = true;
            box.setAttribute('aria-label', tr('Download links','روابط التحميل'));
            box.value = text;
            dom.modalList.querySelector('.links-box')?.remove();
            anchor.after(box);
            box.focus();
            box.select();
            if (document.execCommand?.('copy')) {
                box.remove();
                showToast(tr('Copied','تم النسخ'));
            } else showToast(tr('Select and copy the links below.','حدّد الروابط وانسخها.'));
        }
    }

    function iconButton(name, label, action) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-icon file-action';
        button.innerHTML = icon(name);
        button.setAttribute('aria-label', label);
        button.title = label;
        button.onclick = action;
        return button;
    }

    function qualityMenu(choices, select, title) {
        const list = document.createElement('div');
        list.className = 'quality-menu';
        const status = document.createElement('p');
        status.className = 'file-message';
        status.setAttribute('role', 'status');
        for (const choice of [...choices].sort((a, b) => descending(a.quality, b.quality))) {
            const path = akwamPath(choice);
            const quality = resolution(choice.quality) || choice.quality || 'Original';
            const size = sizeLabel(choice);
            const row = document.createElement('div');
            row.className = 'quality-option';
            const play = document.createElement('button');
            play.type = 'button';
            play.className = 'quality-play';
            play.setAttribute('aria-label', tr('Play ','تشغيل ') + quality + (size ? ' · ' + size : ''));
            play.innerHTML = `${icon('play')}<span class="quality-tag">${escapeHtml(quality)}</span>
                <span class="size-tag">${escapeHtml(size)}</span>`;
            play.onclick = () => select(choice);
            row.append(play);
            if (path) {
                const name = title + ' - ' + quality;
                row.append(iconButton('download', tr('Download ','تحميل ') + quality, () =>
                    requestVideoDownload(path, status, row, name)));
            }
            list.append(row);
        }
        dom.modalList.append(list, status);
    }

    function attachPanel(source, item, hasPlayer, onEditions = null) {
        source = source.toLowerCase();
        const panel = document.createElement('details');
        panel.className = 'downloads-section';
        const label = onEditions ? tr('Quality & download options','الجودة وخيارات التحميل') : tr('Download options','خيارات التحميل');
        panel.innerHTML = `<summary>${icon('download')}${label}${icon('next')}</summary>
            <div class="file-list"></div><p role="status" class="file-message"></p>`;
        const container = dom.modalList.querySelector('.watch-container');
        container.insertBefore(panel, container.querySelector('.player-alternatives, .btn-open-page'));
        const list = panel.querySelector('.file-list');
        const status = panel.querySelector('.file-message');
        let pending = false;
        const load = async () => {
            if (!panel.open || pending || list.childElementCount) return;
            const signal = start();
            pending = true;
            status.textContent = tr('Checking available files…','جارٍ فحص الملفات…');
            let options;
            try { options = await files(source, item, signal); }
            catch { options = null; }
            pending = false;
            if (signal.aborted) return;
            status.textContent = '';
            if (!options?.length) {
                status.textContent = options ? tr('No direct files available for this title.','لا توجد ملفات مباشرة لهذا العمل.') : tr('Couldn’t check files.','تعذّر فحص الملفات.');
                const retry = document.createElement('button');
                retry.textContent = tr('Retry','إعادة المحاولة');
                retry.onclick = load;
                status.append(retry);
                return;
            }
            onEditions?.(options);
            for (const file of options) {
                const row = document.createElement('div');
                row.className = 'quality-option';
                const name = editionName(item.name, file);
                const description = [fileOrigin(file), sizeLabel(file)].filter(Boolean).join(' · ');
                row.innerHTML = `<span class="quality-tag">${escapeHtml(file.quality)}</span>
                    <span class="size-tag">${escapeHtml(description)}</span>
                    <button type="button" class="btn-secondary btn-sm file-save">${icon('download')}Download</button>`;
                const button = row.querySelector('.file-save');
                button.setAttribute('aria-label', tr('Download ','تحميل ') + file.quality);
                button.onclick = () => requestVideoDownload(file.url, status, row, name);
                row.append(iconButton('copy', 'Copy ' + file.quality + ' download link', () =>
                    copy(fileLink(file.url, name), list)));
                list.append(row);
            }
        };
        panel.ontoggle = load;
        if (!hasPlayer) panel.open = true;
        return panel;
    }

    function seasonButton(source, episodes, back, pagination, title = dom.modalTitle.textContent, container = dom.modalList, delivery) {
        if (!episodes.length && !pagination?.hasMore()) return;
        const parent = state.activeItem;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'season-button';
        button.innerHTML = `${icon('download')}<span>${tr('Download season','تحميل الموسم')}</span>${icon('next')}`;
        button.onclick = () => {
            state.modalHistory.push(() => {
                state.activeItem = parent;
                back();
            });
            openModal(tr('Download season','تحميل الموسم'), true);
            showSeason(source.toLowerCase(), title, episodes, pagination, delivery);
        };
        container.append(button);
    }

    // Use the closest smaller file if the preferred edition is missing. Always
    // show the replacement in the row and never start a download automatically.
    function preferredFile(options, preferred) {
        if (preferred === 'best') return options[0];
        return options.find(file => rank(file.quality) && rank(file.quality) <= rank(preferred)) ||
            options.slice().reverse().find(file => rank(file.quality)) || options[0];
    }

    function showSeason(source, title, episodes, pagination, delivery) {
        if (!delivery && source === 'akwam') prepareAkwam();
        const signal = start();
        const optionsFor = delivery?.files || files;
        const exportLink = delivery?.link || fileLink;
        const save = delivery?.save || requestVideoDownload;
        const root = document.createElement('div');
        root.className = 'season-files';
        root.innerHTML = `<div class="season-title">
                <strong dir="auto">${escapeHtml(title)}</strong>
                <span class="provider-badge">${escapeHtml(sourceLabels[source])}</span>
            </div>
            <label class="season-preference">${tr('Preferred quality','الجودة المفضّلة')}
                <select><option value="best">${tr('Best available','أفضل جودة متاحة')}</option><option selected>720p</option></select>
            </label>
            <div class="season-progress">
                <progress value="0" max="1" aria-label="${tr('Episodes checked','الحلقات التي تم فحصها')}"></progress>
                <span role="status">${tr('Getting episodes…','جارٍ تحميل الحلقات…')}</span>
                <button type="button" class="retry-missing" hidden>${tr('Retry missing','إعادة فحص الناقص')}</button>
            </div>
            <div class="season-selection">
                <label><input type="checkbox" checked>${tr('Select all','تحديد الكل')}</label>
                <label>${tr('From','من')} <select aria-label="${tr('From','من')}"></select></label><label>${tr('To','إلى')} <select aria-label="${tr('To','إلى')}"></select></label>
            </div>
            <div class="season-rows"></div>
            <div class="season-footer">
                <p class="selection-count"></p>
                <div class="season-actions">
                    <button type="button" class="btn-primary download-selected" disabled>${icon('download')}<span>${tr('Download','تحميل')}</span></button>
                    <button type="button" class="btn-secondary copy-selected" disabled>${icon('copy')}${tr('Copy links','نسخ الروابط')}</button>
                    <button type="button" class="btn-secondary save-links" disabled title="${tr('Save links as a text file','حفظ الروابط في ملف نصي')}">${tr('Save TXT','حفظ TXT')}</button>
                    <button type="button" class="btn-secondary stop-downloads" hidden>${tr('Stop queue','إيقاف القائمة')}</button>
                </div>
                <p class="file-message" role="status"></p>
            </div>`;
        dom.modalList.append(root);
        const find = selector => root.querySelector(selector);
        const preference = find('.season-preference select');
        const progress = find('progress');
        const summary = find('.season-progress span');
        const retry = find('.retry-missing');
        const selectAll = find('.season-selection input');
        const [from, to] = root.querySelectorAll('.season-selection select');
        const list = find('.season-rows');
        const count = find('.selection-count');
        const download = find('.download-selected');
        const copyLinks = find('.copy-selected');
        const saveLinks = find('.save-links');
        const stop = find('.stop-downloads');
        const status = find('.file-message');
        const rows = [];
        let more = false;
        let scanning = false;
        let timer;
        let queueId = 0;
        const selected = () => rows.filter(row => row.file && row.check.checked);
        const fileName = row => editionName(title + ' - E' + String(row.number).padStart(2, '0'), row.file);
        const links = () => selected().map(row => exportLink(row.file.url, fileName(row))).join('\n');
        if (delivery?.notice) {
            const notice = document.createElement('p');
            notice.className = 'publisher-note';
            notice.textContent = delivery.notice;
            root.querySelector('.season-title').after(notice);
        }

        function update() {
            const chosen = selected();
            const ready = rows.filter(row => row.file).length;
            const checked = rows.filter(row => row.options).length;
            const missing = checked - ready;
            const different = chosen.filter(row => row.file.quality !== preference.value).length;
            const quantity = chosen.length;
            selectAll.checked = ready > 0 && quantity === ready;
            selectAll.indeterminate = quantity > 0 && quantity !== ready;
            selectAll.disabled = !ready;
            from.disabled = to.disabled = !rows.length || !ready;
            progress.max = rows.length || 1;
            progress.value = checked;
            progress.hidden = !scanning;
            summary.textContent = [
                scanning ? tr(`Checked ${checked} of ${rows.length}`,`تم فحص ${checked} من ${rows.length}`) : tr(`${ready} of ${rows.length} available`,`متاح ${ready} من ${rows.length}`),
                missing ? tr(`${missing} unavailable`, `${missing} غير متاح`) : '', more ? tr('Incomplete episode list','قائمة الحلقات غير مكتملة') : ''
            ].filter(Boolean).join(' · ');
            retry.hidden = scanning || !(missing || more);
            count.textContent = tr(`${quantity} selected`, `تم اختيار ${quantity}`) + (preference.value !== 'best' && different ?
                tr(` · ${different} at a different quality`, ` · ${different} بجودة مختلفة`) : '');
            download.querySelector('span').textContent = quantity ? tr('Download ','تحميل ') + quantity : tr('Download','تحميل');
            download.disabled = copyLinks.disabled = saveLinks.disabled = !quantity;
        }

        function choose(row, file) {
            row.file = file;
            row.select.value = file.quality;
            const preferred = preference.value;
            const missing = preferred !== 'best' && !row.options.some(q => q.quality === preferred);
            row.detail.classList.toggle('quality-gap', missing);
            const choices = row.options.map(option => option.quality).join(' · ');
            row.detail.textContent = [fileOrigin(file), missing ? tr('No ','غير متاح ') + preferred : '',
                file.quality === 'Original' ? tr('Resolution unlisted','الجودة غير محددة') :
                    row.options.length > 1 ? choices : sizeLabel(file) || (fileOrigin(file) ? '' : tr('One quality','جودة واحدة'))
            ].filter(Boolean).join(' · ');
            row.button.title = tr('Download episode ','تحميل الحلقة ') + row.number + tr(' at ',' بجودة ') + file.quality;
            row.button.setAttribute('aria-label', row.button.title);
        }

        function makeRow(ep, index) {
            const number = ep.episode || ep.number || index + 1;
            const el = document.createElement('div');
            el.className = 'season-row';
            const label = tr('Episode ','الحلقة ') + number;
            el.innerHTML = `<label><input type="checkbox" disabled checked>
                    <span>${escapeHtml(label)}<small>${tr('Waiting…','في الانتظار…')}</small></span></label>
                <select aria-label="${escapeHtml(label)} ${tr('quality','الجودة')}" hidden></select>
                <p class="file-message" role="status"></p>`;
            const row = {
                ep, number, el, check: el.querySelector('input'), select: el.querySelector('select'),
                detail: el.querySelector('small'), message: el.querySelector('.file-message')
            };
            row.button = iconButton('download', tr('Download episode ','تحميل الحلقة ') + number, () =>
                save(row.file.url, row.message, el, fileName(row), signal));
            row.button.hidden = true;
            el.insertBefore(row.button, row.message);
            row.check.onchange = update;
            row.select.onchange = () => {
                choose(row, row.options[row.select.selectedIndex]);
                row.check.checked = true;
                update();
            };
            return row;
        }

        async function check(row) {
            row.detail.textContent = tr('Checking…','جارٍ الفحص…');
            try { row.options = await optionsFor(source, row.ep, signal); }
            catch { row.options = []; }
            if (signal.aborted) return;
            if (row.options.length) {
                row.select.replaceChildren(...row.options.map(file => new Option(file.quality)));
                row.select.hidden = row.button.hidden = row.check.disabled = false;
                choose(row, preferredFile(row.options, preference.value));
                for (const file of row.options) {
                    if (file.quality === 'Original' || [...preference.options].some(o => o.value === file.quality)) continue;
                    const before = [...preference.options].find(o => o.value !== 'best' && rank(o.value) < rank(file.quality));
                    preference.add(new Option(file.quality), before || null);
                }
            } else {
                row.detail.textContent = tr('No direct file','لا يوجد ملف مباشر');
                row.check.checked = false;
                row.el.classList.add('file-missing');
            }
            update();
        }

        async function scan() {
            if (scanning || signal.aborted) return;
            scanning = true;
            retry.hidden = true;
            status.textContent = '';
            const cursors = new Set();
            try {
                while (pagination?.hasMore()) {
                    const cursor = pagination.cursor();
                    if (cursors.has(cursor)) break;
                    cursors.add(cursor);
                    summary.textContent = tr(`Getting episodes… ${episodes.length} found`, `جارٍ التحميل… وجدنا ${episodes.length} حلقة`);
                    await pagination.load(signal);
                    if (signal.aborted) return;
                }
            } catch { /* Keep the retrieved episodes and offer a retry. */ }
            if (signal.aborted) return;
            more = !!(pagination?.hasMore() || pagination?.partial?.());
            const previous = new Map(rows.filter(row => row.file).map(row => [row.ep, row]));
            rows.length = 0;
            from.replaceChildren();
            to.replaceChildren();
            episodes.forEach((ep, i) => {
                const row = previous.get(ep) || makeRow(ep, i);
                rows.push(row);
                from.add(new Option(row.number, i));
                to.add(new Option(row.number, i));
            });
            to.selectedIndex = rows.length - 1;
            list.replaceChildren(...rows.map(row => row.el));
            update();
            const pending = rows.filter(row => !row.file).values();
            const worker = async () => {
                for (const row of pending) {
                    if (signal.aborted) return;
                    await check(row);
                }
            };
            await Promise.all([worker(), worker(), worker()]);
            if (signal.aborted) return;
            scanning = false;
            update();
        }


        preference.onchange = () => {
            for (const row of rows) {
                if (row.file) choose(row, preferredFile(row.options, preference.value));
            }
            update();
        };
        selectAll.onchange = () => {
            for (const row of rows) {
                if (row.file || !row.options) row.check.checked = selectAll.checked;
            }
            from.selectedIndex = 0;
            to.selectedIndex = rows.length - 1;
            update();
        };
        from.onchange = to.onchange = () => {
            const a = Math.min(from.selectedIndex, to.selectedIndex);
            const b = Math.max(from.selectedIndex, to.selectedIndex);
            rows.forEach((row, i) => {
                row.check.checked = !!(row.file || !row.options) && i >= a && i <= b;
            });
            update();
        };
        retry.onclick = scan;
        copyLinks.onclick = () => copy(links(), find('.season-actions'));
        saveLinks.onclick = () => {
            const url = URL.createObjectURL(new Blob([links() + '\n'], {type:'text/plain;charset=utf-8'}));
            const anchor = document.createElement('a');
            anchor.href = url;
            anchor.download = title.replace(/[\\/:*?"<>|]/g, '_') + ' - links.txt';
            anchor.click();
            setTimeout(() => URL.revokeObjectURL(url), 30000);
        };
        function stopQueue() {
            queueId++;
            clearTimeout(timer);
            stop.hidden = true;
            download.hidden = false;
        }
        stop.onclick = () => {
            stopQueue();
            status.textContent = tr('Queue stopped. Files already requested may still download.','توقفت القائمة. الملفات اللي طلبتها ممكن تكمل تحميل.');
        };
        signal.addEventListener('abort', stopQueue, {once:true});
        download.onclick = () => {
            // Snapshot the user's choices. Subsequent row updates cannot change
            // which files are requested or their names while the queue runs.
            const batch = selected().map(row => ({row, name: fileName(row), path:row.file.url}));
            if (!batch.length) return;
            download.hidden = true;
            stop.hidden = false;
            let i = 0;
            const current = ++queueId;
            const next = async () => {
                if (signal.aborted || current !== queueId) return;
                const {row, name, path} = batch[i++];
                const ready = save(path, row.message, row.el, name, signal);
                // A browser using temporary disk storage must finish writing
                // the current episode before it can start the next one.
                if (delivery) await ready;
                if (signal.aborted || current !== queueId) return;
                status.textContent = tr(`Requested ${i} of ${batch.length}. `, `تم طلب ${i} من ${batch.length}. `) +
                    (batch.length > 1 ? tr('Allow multiple downloads in your browser or copy the links.','اسمح بتنزيل عدة ملفات في المتصفح أو انسخ الروابط.') : '');
                if (i < batch.length) timer = setTimeout(next, 1200);
                else stopQueue();
            };
            next();
        };
        scan();
    }

    return {attachPanel, akwamPath, cancel, copy, fileLink, prepareAkwam, qualityMenu, resolution, seasonButton, titlePath};
})();
