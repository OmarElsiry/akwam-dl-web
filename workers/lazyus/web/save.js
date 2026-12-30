// Browser-only downloads. Save the publisher's bytes as-is. Never hand a
// challenge page, a master playlist or a truncated first range to the user.
const PublicSave = (() => {
    const {direct, cdn, playlist} = PublicMedia;
    const smallLimit = 32 * 1024 * 1024;
    const visible = value => value.replace(/[\\/:*?"<>|\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g,'_').trim();
    const filename = (title, extension) => Array.from(visible(title) || 'video').slice(0, 85).join('') + '.' + extension;
    const address = (value, base) => {
        const link = PublicDirectory.url(value, base);
        if (!link || !cdn(link)) throw new Error('Unsupported file host');
        return link;
    };
    async function load(href, signal) {
        const response = await fetch(address(href), {
            credentials:'omit', referrerPolicy:'no-referrer', cache:'no-store', signal
        });
        if (response.status !== 200 || !response.body || !cdn(response.url) ||
            /(?:html|json|xml|javascript)/i.test(response.headers.get('Content-Type') || '')) {
            await response.body?.cancel();
            throw new Error('Publisher did not supply a complete file');
        }
        return response;
    }
    async function manifest(href, signal) {
        const response = await load(href, signal);
        const reader = response.body.getReader();
        let result = '', size = 0;
        const decoder = new TextDecoder();
        try {
            for (;;) {
                const chunk = await reader.read();
                if (chunk.done) break;
                size += chunk.value.byteLength;
                if (size > 1024 * 1024) throw new Error('Playlist too large');
                result += decoder.decode(chunk.value, {stream:true});
            }
        } finally { await reader.cancel().catch(() => {}); }
        const lines = (result + decoder.decode()).trim().split(/\r?\n/).map(s => s.trim()).filter(Boolean);
        if (lines[0] !== '#EXTM3U' || lines.some(s =>
            /^#EXT-X-(?:KEY|SESSION-KEY|BYTERANGE|DISCONTINUITY|GAP|I-FRAMES-ONLY|PART|SKIP|MEDIA):?/.test(s) &&
            !s.startsWith('#EXT-X-MEDIA-SEQUENCE:') && !s.startsWith('#EXT-X-MEDIA:TYPE=SUBTITLES'))) {
            throw new Error('This playlist requires the original player');
        }
        const variants = [], segments = [];
        for (const [i, line] of lines.entries()) {
            if (line.startsWith('#EXT-X-STREAM-INF:')) {
                const height = line.match(/\bRESOLUTION=\d+x(\d{2,4})/i)?.[1];
                if (!lines[i+1] || lines[i+1].startsWith('#') || variants.length >= 16) throw new Error('Invalid variants');
                const url = address(lines[i+1], response.url);
                if (!playlist(url)) throw new Error('Not a playlist');
                variants.push({url, quality:height ? height + 'p' : 'Original'});
            } else if (line.startsWith('#EXT-X-MAP:')) {
                const init = line.match(/\bURI="([^"]+)"/)?.[1];
                if (!init || segments.length || line.includes('BYTERANGE')) throw new Error('Invalid map');
                segments.push(address(init, response.url));
            } else if (!line.startsWith('#') && lines[i-1]?.startsWith('#EXTINF:')) {
                if (segments.length >= 12000) throw new Error('Too many segments');
                segments.push(address(line, response.url));
            } else if (!line.startsWith('#') && !lines[i-1]?.startsWith('#EXT-X-STREAM-INF:')) {
                throw new Error('Incomplete playlist');
            }
        }
        if (variants.length && !segments.length) return {variants};
        const init = lines.some(line => line.startsWith('#EXT-X-MAP:'));
        if (variants.length || segments.length <= Number(init) || !lines.includes('#EXT-X-ENDLIST') ||
            segments.length !== lines.filter(line => line.startsWith('#EXTINF:')).length + Number(init)) {
            throw new Error('Only completed videos can be saved');
        }
        return {segments, extension:init ? 'mp4' : 'ts'};
    }
    async function choices(data, signal) {
        const files = await PublicMedia.files(data, signal);
        const choices = new Map();
        for (const file of files) {
            if (signal.aborted) return [];
            let group = [file];
            if (playlist(file.url)) {
                try {
                    const list = await manifest(file.url, signal);
                    group = list.variants || group;
                } catch { continue; }
            }
            for (const option of group) {
                if (!choices.has(option.url)) choices.set(option.url, option);
            }
        }
        return [...choices.values()].sort((a,b) => (parseInt(b.quality) || 0) - (parseInt(a.quality) || 0));
    }

    // Require a recognized container signature even when the server says
    // application/octet-stream. The first bytes can span several reads.
    function format(bytes) {
        if (bytes[0] === 0x47 && bytes[188] === 0x47) return 'ts';
        if ([0x1a,0x45,0xdf,0xa3].every((n,i) => bytes[i] === n)) return 'mkv';
        const atom = String.fromCharCode(...bytes.slice(4,8));
        if (['ftyp','moov','mdat','wide','free','styp','moof'].includes(atom)) return 'mp4';
        return '';
    }
    async function* chunks(files, extension, controller, info) {
        const signal = controller.signal;
        const limit = async promise => {
            const timer = setTimeout(() => controller.abort(), 35000);
            try { return await promise; }
            finally { clearTimeout(timer); }
        };
        try {
            for (const file of files) {
                const response = await limit(load(file, signal));
                const length = Number(response.headers.get('Content-Length'));
                const reader = response.body.getReader();
                let received = 0;
                try {
                    const prefix = new Uint8Array(192);
                    const initial = [];
                    while (received < prefix.length) {
                        const {value, done} = await limit(reader.read());
                        if (done) break;
                        prefix.set(value.subarray(0, prefix.length - received), received);
                        received += value.length;
                        initial.push(value);
                    }
                    const type = format(prefix);
                    if (!type || received < prefix.length || extension && type !== extension) throw new Error('Not a video file');
                    if (!extension) {
                        info.extension = type === 'mkv' && /\.webm$/i.test(new URL(file).pathname) ? 'webm' : type;
                        info.length = length || 0;
                    }
                    yield* initial;
                    for (;;) {
                        const {value, done} = await limit(reader.read());
                        if (done) break;
                        received += value.length;
                        yield value;
                    }
                    if (length && length !== received) throw new Error('Incomplete file');
                } finally { await reader.cancel().catch(() => {}); }
            }
        } finally { controller.abort(); }
    }
    async function prepare(href, controller) {
        let files = [href], extension;
        if (playlist(href)) {
            const list = await manifest(href, controller.signal);
            if (list.variants) throw new Error('Select a quality first');
            files = list.segments;
            extension = list.extension;
        }
        const info = {extension, length:0};
        const iterator = chunks(files, extension, controller, info);
        let current = await iterator.next();
        info.stream = new ReadableStream({
            async pull(sink) {
                const next = current || await iterator.next();
                current = null;
                if (next.done) sink.close();
                else sink.enqueue(next.value);
            },
            cancel() {
                controller.abort();
                return iterator.return();
            }
        });
        return info;
    }

    let registration;
    async function worker() {
        if (!('serviceWorker' in navigator) || !crypto.randomUUID) return null;
        if (!registration) registration = (async () => {
            // Safari and older Chromium releases may support workers but not
            // transferable streams. Test before fetching a large file.
            const probe = new ReadableStream({start(c) { c.close(); }});
            structuredClone(probe, {transfer:[probe]});
            const reg = await navigator.serviceWorker.register('/save-worker.js', {scope:'/save/'});
            const sw = reg.active || reg.installing || reg.waiting;
            if (!sw) throw new Error('No local download worker');
            if (sw.state !== 'activated') await new Promise((resolve, reject) => {
                const timer = setTimeout(() => reject(new Error('Download worker timeout')), 6000);
                const changed = () => {
                    if (!['activated','redundant'].includes(sw.state)) return;
                    sw.removeEventListener('statechange', changed);
                    clearTimeout(timer);
                    if (sw.state === 'activated') resolve();
                    else reject(new Error('Worker replaced'));
                };
                sw.addEventListener('statechange', changed);
                changed();
            });
            return reg;
        })().catch(() => { registration = null; return null; });
        return (await registration)?.active;
    }
    function handoff(sw, stream, name, length) {
        return new Promise((resolve,reject) => {
            const id = crypto.randomUUID();
            const ports = new MessageChannel();
            const timer = setTimeout(() => finish(false), 12000);
            function finish(success) {
                clearTimeout(timer);
                ports.port1.close();
                if (success) resolve();
                else reject(new Error('Browser did not accept the download'));
            }
            ports.port1.onmessage = event => {
                if (event.data === 'ready') {
                    // A navigation is needed so the /save/ scope receives the
                    // request even though the catalogue tab is uncontrolled.
                    const frame = document.createElement('iframe');
                    frame.hidden = true;
                    frame.title = tr('Download ','تحميل ') + name;
                    frame.src = '/save/' + id;
                    document.body.append(frame);
                    setTimeout(() => frame.remove(), 60000);
                } else finish(event.data === 'claimed');
            };
            try { sw.postMessage({id, stream, name, length}, [stream, ports.port2]); }
            catch { finish(false); }
        });
    }
    function offer(file, name) {
        const href = URL.createObjectURL(file);
        const a = document.createElement('a');
        a.href = href;
        a.download = name;
        a.click();
        setTimeout(() => URL.revokeObjectURL(href), 60000);
    }
    async function temporaryDirectory() {
        const root = await navigator.storage.getDirectory();
        const folder = await root.getDirectoryHandle('lazyus-downloads', {create:true});
        // A closed tab can miss its cleanup timer. Only remove our own old
        // staging files, and leave concurrent downloads in other tabs alone.
        for await (const key of folder.keys()) {
            const match = /^(\d{13})-[\da-f-]{36}\.part$/.exec(key);
            if (match && Number(match[1]) < Date.now() - 86400000) await folder.removeEntry(key).catch(() => {});
        }
        return folder;
    }
    async function local(info, name, status) {
        // A small bounded fallback for browsers without transferable streams.
        // Large files go to a temporary private file on disk, never a giant Blob.
        if (info.length > 0 && info.length <= smallLimit) {
            const reader = info.stream.getReader();
            const parts = [];
            let size = 0;
            try {
                for (;;) {
                    const {value, done} = await reader.read();
                    if (done) break;
                    if ((size += value.length) > smallLimit) throw new Error('File too large');
                    parts.push(value);
                }
            } finally { await reader.cancel().catch(() => {}); }
            offer(new Blob(parts, {type:'application/octet-stream'}), name);
            return;
        }
        const root = await temporaryDirectory();
        const temp = Date.now() + '-' + crypto.randomUUID() + '.part';
        const handle = await root.getFileHandle(temp, {create:true});
        let saved = false;
        try {
            let total = 0, updated = 0;
            const progress = new TransformStream({transform(chunk, sink) {
                total += chunk.byteLength;
                if (Date.now() - updated > 500) {
                    updated = Date.now();
                    const amount = info.length ? Math.floor(100 * total / info.length) + '%' : Math.round(total / 1048576) + ' MB';
                    status.textContent = tr('Saving ','جارٍ حفظ ') + amount + tr(' · Keep this window open.',' · سيب النافذة مفتوحة.');
                }
                sink.enqueue(chunk);
            }});
            await info.stream.pipeThrough(progress).pipeTo(await handle.createWritable());
            offer(await handle.getFile(), name);
            saved = true;
        } finally {
            const remove = () => root.removeEntry(temp).catch(() => {});
            if (saved) setTimeout(remove, 60000);
            else await remove();
        }
    }
    async function save(href, status, row, title, signal) {
        if (row.dataset.saving || !direct(href) || signal?.aborted) return;
        row.dataset.saving = 'true';
        status.textContent = tr('Preparing download…','جارٍ تجهيز التحميل…');
        const controller = new AbortController();
        const stop = () => controller.abort();
        signal?.addEventListener('abort', stop, {once:true});
        const timer = setTimeout(stop, 45000);
        try {
            const [sw, info] = await Promise.all([worker(), prepare(href, controller)]);
            if (signal?.aborted) return;
            clearTimeout(timer);
            const name = filename(title, info.extension);
            if (sw) {
                await handoff(sw, info.stream, name, info.length);
                status.textContent = tr('Sent to browser downloads. Keep this tab open until it finishes.','بدأ التحميل في المتصفح. سيب التبويب مفتوح لحد ما يخلص.');
            } else {
                status.textContent = tr('Saving on this device… Keep this window open.','جارٍ الحفظ على جهازك… سيب النافذة مفتوحة.');
                await local(info, name, status);
                status.textContent = tr('File ready. Check your browser downloads.','الملف جاهز. راجع التنزيلات في المتصفح.');
            }
        } catch {
            stop();
            if (!signal?.aborted) {
                status.textContent = playlist(href) ? tr('This stream cannot be saved here. Try another source.','تعذّر حفظ الفيديو. جرّب مصدر تاني.') :
                    tr('Direct saving is unavailable. ','الحفظ المباشر غير متاح. ');
                if (!playlist(href)) {
                    const a = document.createElement('a');
                    a.href = href;
                    a.target = '_blank';
                    a.rel = 'noopener noreferrer';
                    a.textContent = tr('Open the file to save it ↗','افتح الملف لحفظه ↗');
                    status.append(a);
                }
            }
        } finally {
            clearTimeout(timer);
            signal?.removeEventListener('abort', stop);
            delete row.dataset.saving;
        }
    }
    const season = {
        async files(source, item, signal) {
            const controller = new AbortController();
            const stop = () => controller.abort();
            const timer = setTimeout(stop, 32000);
            signal.addEventListener('abort', stop, {once:true});
            try {
                const data = await PublicPlayer.detail({...item, source}, controller.signal);
                const options = await choices(data, controller.signal);
                return options.filter((file, i) => options.findIndex(f => f.quality === file.quality) === i);
            } finally {
                signal.removeEventListener('abort', stop);
                clearTimeout(timer);
            }
        },
        link:href => direct(href) ? href : '',
        get notice() {
            return tr('Only direct files are listed. Links can expire. Keep this tab open while downloading.',
                'القائمة فيها ملفات مباشرة فقط. الروابط ممكن تنتهي صلاحيتها. سيب التبويب مفتوح أثناء التحميل.');
        },
        save
    };
    return {save, choices, season};
})();
