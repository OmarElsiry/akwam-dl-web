// Catalogue lookups return short-lived file URLs. Media is always requested
// by the visitor's browser, never through a server-side stream endpoint.
const PublicMedia = (() => {
    const {url, request} = PublicDirectory;
    const {resolution} = Downloads;
    const playlist = href => /(?:\.m3u8?|\/master\.txt)$/i.test(new URL(href).pathname);
    const direct = href => !!url(href) && publishedMedia(href);
    const cdn = href => !!url(href) &&
        /^(?:(?:[a-z0-9-]+\.)+(?:downet\.net|dl365s\.com|egybestvid\.com)|mycima-my\.com|ednlink\.cddn\.space)$/.test(new URL(href).hostname);
    function edition(href) {
        const u = new URL(href);
        if (/^(ak\.sv|akwam\.(ss|it|to))$/.test(u.hostname) && /^\/(watch|download)\/\d+\/\d+/.test(u.pathname)) return 'akwam';
        if (u.hostname === 'egybestvid.com' && /^\/embed-[A-Za-z0-9_-]{1,128}\.html$/.test(u.pathname)) return 'egydead';
        return '';
    }
    function file(entry) {
        return {url:entry.url, quality:resolution(entry.quality || entry.name) || resolution(new URL(entry.url).pathname)};
    }
    // Cache only in the open title, never in localStorage, service worker or CDN.
    const results = new WeakMap();
    async function read(entry, signal) {
        const source = edition(entry.url);
        if (!source) return direct(entry.url) ? [file(entry)] : [];
        const cached = results.get(entry);
        if (cached && Date.now() < cached.until) return cached.files;
        const controller = new AbortController();
        const stop = () => controller.abort();
        if (signal.aborted) return [];
        signal.addEventListener('abort', stop, {once:true});
        const timer = setTimeout(stop, 13000);
        try {
            const {page} = await request(source, 'edition', {url:entry.url}, controller.signal);
            const files = page.files.filter(row => {
                if (!direct(row.url) || !cdn(row.url)) return false;
                const host = new URL(row.url).hostname;
                return source === 'akwam' ? /\.(dl365s\.com|downet\.net)$/.test(host) :
                    /^[\w-]+\.egybestvid\.com$/.test(host) && playlist(row.url);
            }).slice(0, 8).map(file);
            if (files.length) results.set(entry, {files, until:Date.now() + 60000});
            return files;
        } catch { return []; }
        finally {
            clearTimeout(timer);
            signal.removeEventListener('abort', stop);
        }
    }
    function twin(entry, data) {
        if (edition(entry.url) !== 'akwam') return null;
        const address = entry.url.replace('/watch/', '/download/');
        return data.downloads.find(d => d.url === address);
    }
    function ambiguous(entry, data) {
        const height = resolution(entry.name);
        return height && data.downloads.filter(d => edition(d.url) === 'akwam' && resolution(d.name) === height).length > 1;
    }
    async function* playback(entry, data, signal) {
        const quality = resolution(entry.name);
        const seen = new Set();
        const exact = twin(entry, data);
        const pages = exact && ambiguous(entry, data) ? [exact, entry] : [entry, exact];
        for (const page of pages) {
            if (!page || signal.aborted || page !== entry && page.url === entry.url) continue;
            const files = await read(page, signal);
            for (const source of files) {
                if (quality && source.quality !== quality && (source.quality || files.length !== 1)) continue;
                if (seen.has(source.url)) continue;
                seen.add(source.url);
                yield source;
            }
        }
    }
    function available(data) {
        return [...data.servers, ...data.downloads].some(entry => direct(entry.url) || edition(entry.url));
    }
    // A published embed ID can still yield a signed link whose manifest is
    // unavailable to this browser. Read a bounded prefix of the manifest for
    // advertised resolutions. A media playlist can be valid without any.
    async function playlistHeights(entry, signal) {
        try {
            const [file] = await read(entry, signal);
            if (!file || !cdn(file.url) || !playlist(file.url)) return null;
            const response = await fetch(file.url, {
                signal, credentials:'omit', referrerPolicy:'no-referrer', redirect:'error', cache:'no-store'
            });
            if (!response.ok || !response.body) {
                await response.body?.cancel();
                return null;
            }
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let prefix = '', remaining = 16 * 1024;
            try {
                while (remaining > 0) {
                    const {value, done} = await reader.read();
                    if (done) break;
                    const part = value.subarray(0,remaining);
                    remaining -= part.byteLength;
                    prefix += decoder.decode(part, {stream:true});
                    if (prefix.length >= 7 && !prefix.startsWith('#EXTM3U')) return null;
                    if (prefix.includes('#EXTINF:')) break;
                }
                if (!/^#EXTM3U[ \t]*\r?\n/.test(prefix)) return null;
                const heights = new Set();
                for (const match of prefix.matchAll(/^#EXT-X-STREAM-INF:[^\r\n]*\bRESOLUTION=\d+x([1-9]\d{1,3})\b/gmi))
                    heights.add(Number(match[1]));
                return [...heights].sort((a,b) => b - a).slice(0, 8);
            } finally { await reader.cancel(); }
        } catch { return null; }
    }
    async function files(data, signal) {
        const entries = [...data.servers, ...data.downloads];
        const choices = new Map(), qualities = new Set();
        const seen = new Set();
        // A watch page typically lists every quality. Only look up a separate
        // download page if the watch page didn't supply that edition.
        let lookups = 0;
        for (const entry of entries) {
            if (signal.aborted) return [];
            const quality = resolution(entry.name);
            const duplicate = ambiguous(entry, data);
            const exact = duplicate && twin(entry, data);
            const page = exact || entry;
            if (seen.has(page.url) || (quality && qualities.has(quality) && !duplicate)) continue;
            if (!direct(page.url) && (!edition(page.url) || ++lookups > 5)) continue;
            seen.add(page.url);
            const sources = await read(page, signal);
            for (const f of sources) {
                const label = f.quality || (sources.length === 1 && quality) || 'Original';
                if (!duplicate && data.downloads.some(d => resolution(d.name) === label && ambiguous(d, data))) continue;
                const link = exact || data.downloads.find(d => resolution(d.name) === label);
                if (!choices.has(f.url)) choices.set(f.url, {...f, quality:label, size:link?.size});
                qualities.add(label);
            }
        }
        return [...choices.values()].sort((a,b) => (parseInt(b.quality) || 0) - (parseInt(a.quality) || 0));
    }

    function play(stage, src, name, signal, failed, resume, options) {
        const video = document.createElement('video');
        video.className = 'publisher-frame';
        video.controls = true;
        video.playsInline = true;
        if (options?.poster) video.poster = options.poster;
        video.setAttribute('aria-label', name);
        let timer, stopped = false;
        const clear = () => { clearTimeout(timer); timer = null; };
        const fail = () => {
            if (signal.aborted || stopped) return;
            stopped = true;
            clear();
            failed();
        };
        const buffering = () => !video.paused && !video.ended && video.readyState < 3;
        function watch(event) {
            // Incoming bytes and repeated waiting events don't imply a
            // playable frame. Only a new seek or new metadata restarts the wait.
            if (event.type === 'seeking' || event.type === 'loadedmetadata') clear();
            if (!buffering() || timer != null) return;
            // Large MP4 files may keep their index at the end. Some browsers
            // emit no progress events until the second range arrives.
            const openingFile = !video.readyState && !playlist(src);
            timer = setTimeout(() => {
                timer = null;
                if (buffering()) fail();
            }, openingFile ? 30000 : 15000);
        }
        for (const event of ['play', 'waiting', 'progress', 'seeking', 'loadedmetadata']) video.addEventListener(event, watch, {signal});
        for (const event of ['canplay', 'playing', 'pause', 'ended']) video.addEventListener(event, clear, {signal});
        signal.addEventListener('abort', () => {
            clear();
            teardownPlayerVideo(video);
            video.remove();
        }, {once:true});
        video.addEventListener('error', () => {
            if (video.error?.code !== 1) fail();
        }, {signal});
        if (resume?.time) video.addEventListener('loadedmetadata', () => {
            // A different provider may publish a cut with a different timeline.
            if (resume.time < video.duration && (!resume.crossSource || Math.abs(resume.duration - video.duration) <= 2)) {
                video.currentTime = resume.time;
            }
        }, {signal, once:true});
        if (resume?.rate) video.defaultPlaybackRate = video.playbackRate = resume.rate;
        if (resume) {
            video.defaultMuted = video.muted = !!resume.muted;
            if (Number.isFinite(resume.volume)) {
                try { video.volume = resume.volume; } catch { /* Hardware volume only. */ }
            }
        }
        stage.replaceChildren(video);
        if (typeof PlayerControls !== 'undefined') {
            PlayerControls.attach(video, {...options, title:name, fit:resume?.fit, switching:!!resume});
        }
        function begin() {
            if (signal.aborted || stopped || resume?.paused) return;
            video.play().catch(error => {
                // Browsers can require a second tap for playback with sound.
                if (error.name === 'NotSupportedError') fail();
            });
        }
        if (!playlist(src) || video.canPlayType('application/vnd.apple.mpegurl')) {
            video.src = src;
            begin();
            return;
        }
        if (!cdn(src)) return fail();
        loadHlsLibrary().then(Hls => {
            if (signal.aborted || stopped) return;
            if (!Hls.isSupported()) return fail();
            const hls = video._hls = new Hls({
                autoStartLoad:false, enableWorker:false, maxBufferLength:30, maxMaxBufferLength:60, backBufferLength:30,
                xhrSetup(xhr, address) {
                    if (!cdn(address)) throw new Error('Unknown playlist host');
                    xhr.withCredentials = false;
                },
            });
            hls.on(Hls.Events.ERROR, (_, event) => { if (event.fatal) fail(); });
            hls.on(Hls.Events.MANIFEST_PARSED, () => {
                clear();
                if (signal.aborted || stopped) return;
                if (hls.levels.length > 1) {
                    const picker = document.createElement('select');
                    picker.className = 'publisher-quality';
                    picker.setAttribute('aria-label', tr('Playback quality','جودة التشغيل'));
                    picker.add(new Option(tr('Auto','تلقائي'), '-1'));
                    hls.levels.forEach((level, i) => picker.add(new Option(
                        level.height ? level.height + 'p' : Math.round(level.bitrate / 1000) + ' kbps', i)));
                    const medium = hls.levels.findIndex(level => level.height === 480);
                    if (medium !== -1) hls.startLevel = hls.loadLevel = medium;
                    picker.value = String(medium);
                    picker.onchange = () => { hls.currentLevel = Number(picker.value); };
                    if (video._controls) {
                        video._controls.setQuality([...picker.options], picker.value, value => { hls.currentLevel = Number(value); });
                    } else {
                        stage.after(picker);
                        signal.addEventListener('abort', () => picker.remove(), {once:true});
                    }
                }
                hls.startLoad();
                begin();
            });
            timer = setTimeout(fail, 15000);
            hls.attachMedia(video);
            hls.loadSource(src);
        }).catch(fail);
    }
    return {available, playlistHeights, direct, cdn, edition, playlist, playback, files, play};
})();
