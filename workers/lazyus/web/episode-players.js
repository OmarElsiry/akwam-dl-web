// Each player uses the episode and provider selected in the guide.
// Nothing here preloads a video or mounts an embed to populate the choices.
const EpisodePlayers = (() => {
    function mount(signal, {detail, directServer, sizeFor, playServer, capture, downloadPanel, preferMedium,
            external, element, focusPlayerControl}) {
        const container = dom.modalList;
        const root = element('section', 'episode-player');
        const main = element('div', 'episode-main');
        const stage = element('div', 'publisher-video');
        const bar = element('div', 'episode-bar');
        const now = element('span', 'episode-now');
        now.setAttribute('role', 'status');
        const another = element('button', 'btn-secondary btn-sm episode-next');
        bar.append(now, another);
        main.append(stage, bar);
        main.hidden = true;
        const side = element('div', 'episode-side');
        const play = element('button', 'btn-primary publisher-play episode-auto');
        const heading = element('h2', 'episode-heading', tr('Servers & quality','السيرفرات والجودة'));
        const status = element('span', 'episode-status');
        status.setAttribute('role', 'status');
        heading.append(status);
        const list = element('div', 'episode-providers');
        const selected = state.activeItem;
        const url = PublicDirectory.title(selected.source, selected.url);
        const item = {...selected, url:url || selected.url};
        state.activeItem = item;
        const publisher = sourceLabels[item.source] + (item.dubbed ? tr(' · Dubbed',' · مدبلج') : '');
        const row = element('div','episode-provider');
        row.dataset.source = item.source;
        row.setAttribute('role', 'group');
        row.setAttribute('aria-label', publisher);
        const head = element('div','episode-provider-head');
        const info = element('span','');
        const save = saveButton(item);
        head.append(element('bdi','',publisher), info, save);
        const buttons = element('div','episode-options');
        row.append(head, buttons);
        list.append(row);
        const files = element('div', 'episode-files');
        const actions = element('div', 'publisher-actions');
        const source = element('a', 'btn-secondary btn-sm publisher-source', tr('Open ','فتح ') + sourceLabels[item.source]);
        source.rel = 'noreferrer';
        if (url) source.href = url;
        source.hidden = true;
        const original = external(tr('Open player','فتح المشغّل'), '#');
        original.hidden = true;
        const more = otherSourcesButton(item);
        more.className = 'btn-secondary btn-sm';
        actions.append(source, original, more);
        side.append(play, heading, list, files, actions);
        root.append(main, side);
        container.append(root);
        container.scrollTop = 0;

        const options = [];
        const tried = new Set();
        let data, job, playback, downloads, active, resume;
        let initialized = false;
        const label = option => [publisher, option.label].join(' · ');
        signal.addEventListener('abort', () => {
            playback?.abort();
            downloads?.abort();
            job?.abort();
        }, {once:true});

        // Keep the app's medium-quality starting preference. For equivalent
        // renditions a published file needs fewer requests than an edition page.
        function rank(a,b) {
            return Number(b.direct) - Number(a.direct) || Number(!!b.played) - Number(!!a.played) ||
                preferMedium(a,b) || Number(PublicMedia.direct(b.server.url)) - Number(PublicMedia.direct(a.server.url));
        }
        function nextChoice(recovering = false) {
            return options.filter(option => !option.failed && option.server.url !== active?.server.url &&
                (!tried.has(option.server.url) || (!recovering && option.direct))).sort(rank)[0];
        }
        function refresh() {
            if (signal.aborted) return;
            const best = nextChoice();
            const scanning = !initialized || !!job;
            status.textContent = !best && !scanning && !data?.servers.length
                ? tr('No playable source','مفيش مشغّل متاح') : '';
            another.hidden = !best;
            another.title = best ? label(best) : '';
            another.textContent = best?.direct ? tr('Try another','جرّب سيرفر تاني') : tr('Try external player','جرّب مشغّل خارجي');
            play.hidden = !!active || (!best?.direct && !scanning);
            if (!active) {
                play.disabled = !best?.direct;
                play.innerHTML = icon('play');
                if (best?.direct) {
                    play.append(element('span', '', tr('Play automatically','تشغيل تلقائي')), element('bdi', '', label(best)));
                } else play.append(tr('Checking sources…','بنفحص المصادر…'));
            }
            for (const option of options) {
                option.button.setAttribute('aria-pressed', String(option === active && !option.failed));
                option.button.classList.toggle('failed', !!option.failed);
                option.note.textContent = option.failed ? tr('Failed · Retry','تعذّر التشغيل · جرّب تاني') :
                    option.played ? tr('Played','اشتغل') : '';
                const visible = [option.label, option.note.textContent].filter(Boolean).join(' ');
                option.button.setAttribute('aria-label', visible + ' · ' + publisher);
            }
        }

        function showFailure() {
            const restoreFocus = stage.contains(document.activeElement) || document.activeElement === document.body;
            const message = element('p','publisher-note',tr('Couldn’t play this version.','النسخة دي مشتغلتش.'));
            message.setAttribute('role','alert');
            const retry = element('button','btn-secondary btn-sm',tr('Try again','حاول تاني'));
            retry.onclick = () => start(active, false);
            const prompt = element('div','publisher-prompt publisher-failed');
            prompt.append(message, retry);
            stage.classList.add('publisher-compact');
            stage.replaceChildren(prompt);
            now.replaceChildren(element('bdi','',label(active)));
            if (restoreFocus) focusPlayerControl(retry);
        }

        function start(option, auto = false) {
            if (!option || signal.aborted) return;
            const {index, direct} = option;
            const previous = active;
            resume = capture(stage.querySelector('video'), resume, !auto);
            if (resume && (auto || previous?.failed)) resume.paused = false;
            playback?.abort();
            playback = new AbortController();
            const life = playback.signal;
            active = option;
            tried.add(option.server.url);
            option.failed = false;
            main.hidden = false;
            root.classList.add('has-player');
            stage.classList.remove('publisher-compact');
            original.hidden = direct;
            if (!direct) original.href = option.server.url;
            const title = label(option);
            now.replaceChildren(element('bdi','',title));
            if (!direct) now.append(tr(' · Unverified',' · غير مؤكّد'));
            const editions = options.filter(o => o.direct && o.quality).map(o => ({label:o.label, value:o.index}));
            const alternative = editions.find(row => row.value !== index && !options.find(o => o.index === row.value)?.failed);
            const change = value => start(options.find(o => o.index === value));
            const failed = position => {
                if (life.aborted) return;
                resume = position;
                playback.abort();
                option.failed = true;
                option.played = false;
                const next = (auto || !direct) && nextChoice(true);
                if (next && (next.direct || !direct)) return start(next, true);
                showFailure();
                refresh();
            };
            // A frame load, a seek or restoring the watched position alone
            // is not confirmation. Wait for the video clock to advance.
            let lastTime;
            const progress = event => {
                const video = event.target;
                if (video.tagName !== 'VIDEO' || !video.videoWidth || video.seeking || video.paused ||
                    video.currentTime <= 0 || video.readyState < 2) return;
                if (!(video.currentTime > lastTime)) {
                    lastTime = video.currentTime;
                    return;
                }
                stage.removeEventListener('timeupdate', progress, true);
                option.played = true;
                refresh();
            };
            if (direct) stage.addEventListener('timeupdate', progress, {capture:true, signal:life});
            playServer(stage, item, data, index, {signal:life, editions, alternative, resume, change, failed,
                retrying:auto && !!previous});
            refresh();
            if (!auto || !previous) {
                if (container.scrollTop > 0) container.scrollTop = 0;
                if (direct) {
                    stage.tabIndex = -1;
                    stage.focus({preventScroll:true});
                } else focusPlayerControl(another.hidden ? option.button : another);
            }
        }
        play.onclick = () => {
            const best = nextChoice();
            if (best?.direct) start(best, true);
        };
        another.onclick = () => start(nextChoice());

        function render() {
            buttons.replaceChildren();
            source.hidden = !data?.servers.length;
            downloads?.abort();
            files.replaceChildren();
            if (data) {
                downloads = new AbortController();
                downloadPanel(files, item, data, downloads.signal);
            }
            if (!data || !data.servers.length) {
                info.textContent = data?.locked ? tr('Verification required','محتاج تأكيد') :
                    data?.unavailable ? tr('Playlist unavailable','قائمة التشغيل مش متاحة') :
                    data ? tr('No player available','مفيش مشغّل متاح') : tr('Couldn’t load','تعذّر التحميل');
                if (url) buttons.append(external(tr('Open source','فتح المصدر'), url));
                if (url && !data?.locked) {
                    const retry = element('button','btn-secondary btn-sm',tr('Retry','جرّب تاني'));
                    retry.onclick = load;
                    buttons.append(retry);
                }
                return;
            }
            const seen = new Map();
            data.servers.forEach((server,index) => {
                const direct = directServer(server);
                const host = new URL(server.url).hostname.replace(/^www\./,'');
                const quality = Downloads.resolution(server.name);
                const size = sizeFor(server,data);
                const levels = server.heights?.map(height => height + 'p').join(' / ');
                const name = direct ? quality || (PublicMedia.playlist(server.url) || PublicMedia.edition(server.url) === 'egydead' ?
                    ['HLS',levels].filter(Boolean).join(' · ') : tr('Direct video','فيديو مباشر')) :
                    [host,quality].filter(Boolean).join(' · ');
                const text = [name, size].filter(Boolean).join(' · ');
                const count = (seen.get(text) || 0) + 1;
                seen.set(text, count);
                const title = text + (count > 1 ? ' (' + count + ')' : '');
                if (!direct && needsHostPage(server.url)) {
                    const link = external(title, server.url);
                    link.dir = 'ltr';
                    buttons.append(link);
                    return;
                }
                const button = element('button', 'episode-option');
                const note = element('small','episode-outcome');
                const option = {server, index, direct, button, note, quality, label:title,
                    height:parseInt(quality,10) || server.heights?.find(h => h <= 480) ||
                        server.heights?.[server.heights.length - 1] || Infinity};
                options.push(option);
                button.innerHTML = icon('play');
                button.append(element('bdi','',title), ' ', note);
                button.onclick = () => start(option);
                buttons.append(button);
            });
            const hasDirect = options.some(option => option.direct);
            const externalOnly = !hasDirect && options.length;
            info.textContent = externalOnly ? tr('External · unverified','خارجي · غير مؤكّد') :
                !hasDirect ? tr('Opens separately','يفتح في تبويب جديد') :
                options.some(o => !o.direct) ? tr('Direct & external','مباشر وخارجي') : tr('Direct video','فيديو مباشر');
        }

        async function load() {
            buttons.replaceChildren();
            info.textContent = tr('Checking…','بنفحص…');
            const request = job = new AbortController();
            const timeout = setTimeout(() => request.abort(), 14500);
            refresh();
            try {
                const result = await detail(item, request.signal);
                if (!request.signal.aborted) data = result;
            } catch { /* Retry is available if the request fails. */ }
            finally {
                clearTimeout(timeout);
                job = null;
                if (!signal.aborted) {
                    render();
                    refresh();
                }
            }
        }
        function labelSave() {
            save.dataset.name = item.name + ' · ' + publisher;
            updateFavoriteButton(save, save.getAttribute('aria-pressed') === 'true');
        }
        labelSave();
        function update(entry, cached, pending) {
            if (signal.aborted) return;
            const renamed = item.name !== entry.name;
            Object.assign(item, entry, {url:url || selected.url});
            if (renamed) labelSave();
            if (initialized) return;
            // Reuse the guide's lookup when it is reading this episode for siblings.
            if (url && pending) {
                info.textContent = tr('Checking…','بنفحص…');
                return refresh();
            }
            initialized = true;
            if (url && (!cached?.servers?.length || item.source === 'egydead')) return load();
            if (url) data = cached;
            render();
            refresh();
        }
        return {update};
    }
    return {mount};
})();
