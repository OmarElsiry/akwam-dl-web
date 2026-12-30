// The two builds share the same controls. Embedded publisher frames own their UI.
const PlayerControls = (() => {
    // Kept only for the lifetime of this page. Each episode has its own
    // catalogue key. No expiring stream link or viewing history is persisted.
    const positions = new Map();
    const symbols = {
        play:'<path fill="currentColor" stroke="none" d="M5.8 4.6a1.6 1.6 0 0 1 2.4-1.4l13 7.4a1.6 1.6 0 0 1 0 2.8l-13 7.4a1.6 1.6 0 0 1-2.4-1.4Z"/>',
        pause:'<path fill="currentColor" stroke="none" d="M5 4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1ZM14 4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1Z"/>',
        replay:'<path d="M4 11a8 8 0 1 1 2 7M4 5v6h6"/>',
        volume:'<path d="M11 4 6 9H2v6h4l5 5zM15 8a5 5 0 0 1 0 8M18 5a9 9 0 0 1 0 14"/>',
        muted:'<path d="M11 4 6 9H2v6h4l5 5zm5 5 6 6m0-6-6 6"/>',
        settings:'<circle cx="12" cy="12" r="3.4"/><path d="m10 2 4 0 .8 2.5 2 .9 2.4-1.1 2.1 3.6-1.9 1.8.2 2.3-.2 2.3 1.9 1.8-2.1 3.6-2.4-1.1-2 .9L14 22h-4l-.8-2.5-2-.9-2.4 1.1-2.1-3.6 1.9-1.8-.2-2.3.2-2.3-1.9-1.8 2.1-3.6 2.4 1.1 2-.9Z"/>',
        pip:'<rect x="2" y="4" width="20" height="16" rx="2"/><rect x="12" y="11" width="7" height="6" rx=".5" fill="currentColor" stroke="none"/>',
        expand:'<path d="M8 3H3v5m13-5h5v5M8 21H3v-5m13 5h5v-5"/>',
        collapse:'<path d="M3 8h5V3m13 5h-5V3M3 16h5v5m13-5h-5v5"/>',
        close:'<path d="m5 5 14 14M5 19 19 5"/>',
    };
    const svg = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${symbols[name]}</svg>`;
    const skip = back => `<svg class="icon" viewBox="0 0 32 32" aria-hidden="true">
        <path ${back ? 'transform="translate(32 0) scale(-1 1)"' : ''} d="M22.5 6.8A12 12 0 1 0 28 17M22.5 1.8v6h-6"/>
        <text x="16" y="20.6" text-anchor="middle" fill="currentColor" stroke="none" font-size="11.5" font-weight="750">${tr('10','١٠')}</text></svg>`;
    const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
    function time(seconds) {
        if (!Number.isFinite(seconds)) return '--:--';
        const s = Math.floor(Math.max(seconds, 0));
        const pair = n => String(n).padStart(2, '0');
        const minutes = Math.floor(s / 60);
        return (s >= 3600 ? Math.floor(s / 3600) + ':' + pair(minutes % 60) : minutes) + ':' + pair(s % 60);
    }

    function build(video, stage, layer, life, options) {
        const {signal} = life;
        const on = (target, event, fn, opts) => target.addEventListener(event, fn, {...opts, signal});
        const find = selector => layer.querySelector(selector);
        const text = (node, value) => { if (node.textContent !== value) node.textContent = value; };
        function label(el, name) {
            el.title = name;
            el.setAttribute('aria-label', name);
        }
        function button(name, content, title, action) {
            const b = find('[data-action="' + name + '"]');
            b.innerHTML = content;
            label(b, title);
            on(b, 'click', action);
            return b;
        }
        const direction = isArabic ? 'rtl' : 'ltr';
        layer.className = 'watch-ui';
        layer.dir = 'ltr'; // Playback time and physical skip directions stay left to right.
        layer.setAttribute('role', 'group');
        layer.setAttribute('aria-label', tr('Video controls','التحكم في الفيديو'));
        layer.innerHTML = `
            <div class="watch-title" dir="auto"></div>
            <div class="watch-transport">
                <button type="button" data-action="back-minutes" class="watch-minutes" hidden></button>
                <button type="button" data-action="back"></button>
                <button type="button" data-action="play"></button>
                <button type="button" data-action="forward"></button>
                <button type="button" data-action="forward-minutes" class="watch-minutes" hidden></button>
            </div>
            <div class="watch-dock">
                <div class="watch-progress">
                    <span class="watch-preview" hidden></span>
                    <input type="range" class="watch-seek" min="0" value="0" step="0.1" disabled>
                </div>
                <div class="watch-tools">
                    <button type="button" data-action="mute"></button>
                    <input type="range" class="watch-volume" min="0" max="1" value="1" step="0.05">
                    <span class="watch-clock"><span class="watch-now"></span><span class="watch-total"></span></span>
                    <span class="watch-space"></span>
                    <select class="watch-rate" dir="ltr"></select>
                    <button type="button" data-action="settings" aria-expanded="false"></button>
                    <button type="button" data-action="pip"></button>
                    <button type="button" data-action="fullscreen"></button>
                </div>
            </div>
            <div class="watch-settings" dir="${direction}" hidden>
                <div class="watch-settings-heading"><strong>${tr('Playback','التشغيل')}</strong><button type="button" data-action="close"></button></div>
                <label hidden>${tr('Quality','الجودة')}<select class="watch-quality"></select></label>
                <label hidden>${tr('Captions','الترجمة')}<select class="watch-captions"></select></label>
                <label>${tr('Picture size','حجم الصورة')}<select class="watch-fit">
                    <option value="contain">${tr('Fit','ملاءمة')}</option>
                    <option value="cover">${tr('Fill screen','ملء الإطار')}</option>
                </select></label>
            </div>
            <button type="button" class="watch-resume" hidden></button>
            <div class="watch-opening" dir="${direction}" hidden>
                <span role="status">${tr('Loading video','جارٍ تحميل الفيديو')}<bdi></bdi></span>
                <button type="button" hidden></button>
            </div>
            <div class="watch-feedback" role="status" dir="auto" hidden></div>
            <div class="watch-spinner" role="status" hidden><span class="sr-only">${tr('Buffering','جارٍ التحميل')}</span></div>`;
        text(find('.watch-title'), options.title || '');
        const panel = find('.watch-settings');
        const seek = find('.watch-seek');
        const volume = find('.watch-volume');
        const preview = find('.watch-preview');
        const clock = find('.watch-now');
        const total = find('.watch-total');
        const feedback = find('.watch-feedback');
        const spinner = find('.watch-spinner');
        const rate = find('.watch-rate');
        const fit = find('.watch-fit');
        const quality = find('.watch-quality');
        const captions = find('.watch-captions');
        const resume = find('.watch-resume');
        const opening = find('.watch-opening');
        const tryOther = find('.watch-opening button');
        if (options.edition) text(find('.watch-opening bdi'), ' · ' + options.edition);
        if (options.quality && options.alternative) {
            const [, , change] = options.quality;
            text(tryOther, tr('Try ','جرّب ') + options.alternative.label);
            on(tryOther, 'click', () => change(options.alternative.value));
        }
        let idle, notice, waiting, slowStart, tap, tapSide, touch;
        let started = false, dragging = false, navigating = false;
        const duration = () => Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
        const active = () => !video.paused && !video.ended;
        function reveal() {
            clearTimeout(idle);
            stage.classList.remove('watch-idle');
            if (active() && !dragging && panel.hidden) {
                idle = setTimeout(() => {
                    if (!active() || dragging || !panel.hidden || (navigating && layer.contains(document.activeElement))) return;
                    stage.classList.add('watch-idle');
                    preview.hidden = true;
                }, 3000);
            }
        }
        function show(value) {
            clearTimeout(notice);
            feedback.hidden = false;
            text(feedback, value);
            notice = setTimeout(() => { feedback.hidden = true; }, 960);
            reveal();
        }
        function usePlay() {
            if (active()) return video.pause();
            if (video.ended) video.currentTime = 0;
            video.play()?.catch(error => {
                if (!signal.aborted && error.name === 'NotAllowedError') show(tr('Press play to start','اضغط على تشغيل للبدء'));
            });
        }
        function go(target) {
            if (!duration()) return;
            resume.hidden = true;
            video.currentTime = clamp(target, 0, duration());
            progress();
            reveal();
        }
        function skipBy(delta) {
            if (!duration()) return;
            go(video.currentTime + delta);
            show(time(video.currentTime));
        }
        const shortBack = button('back', skip(true), tr('Back 10 seconds','ترجيع ١٠ ثواني'), () => skipBy(-10));
        const play = button('play', svg('play'), tr('Play','تشغيل'), usePlay);
        const shortForward = button('forward', skip(false), tr('Forward 10 seconds','تقديم ١٠ ثواني'), () => skipBy(10));
        const back = button('back-minutes', tr('−10 min','−١٠ د'), tr('Back 10 minutes','ترجيع ١٠ دقايق'), () => skipBy(-600));
        const forward = button('forward-minutes', tr('+10 min','+١٠ د'), tr('Forward 10 minutes','تقديم ١٠ دقايق'), () => skipBy(600));
        // Include the printed sign and units in the name used by voice control.
        back.setAttribute('aria-label', back.textContent + tr(' · Rewind',' · ترجيع'));
        forward.setAttribute('aria-label', forward.textContent + tr(' · Skip forward',' · تقديم'));
        play.setAttribute('aria-keyshortcuts', 'Space K');
        shortBack.setAttribute('aria-keyshortcuts', 'ArrowLeft J');
        shortForward.setAttribute('aria-keyshortcuts', 'ArrowRight L');
        back.setAttribute('aria-keyshortcuts', 'Shift+ArrowLeft');
        forward.setAttribute('aria-keyshortcuts', 'Shift+ArrowRight');
        function playback(event) {
            if (event?.type === 'playing') started = true;
            const playing = active();
            const state = video.ended ? 'replay' : playing ? 'pause' : 'play';
            if (state !== play.dataset.state) {
                play.dataset.state = state;
                play.innerHTML = svg(state);
                label(play, video.ended ? tr('Replay','إعادة التشغيل') : playing ? tr('Pause','إيقاف مؤقت') : tr('Play','تشغيل'));
            }
            if (!playing || video.readyState >= 3) {
                clearTimeout(waiting);
                clearTimeout(slowStart);
                waiting = null;
                if (document.activeElement === tryOther) play.focus({preventScroll:true});
                opening.hidden = tryOther.hidden = spinner.hidden = true;
            } else if (!waiting) {
                // Metadata can arrive several seconds before the first frame.
                // Repeated waiting events must not reset the alternative button.
                waiting = setTimeout(() => {
                    if (!active() || video.readyState >= 3) return;
                    if (!started && options.edition) {
                        opening.hidden = false;
                        if (tryOther.textContent) slowStart = setTimeout(() => {
                            if (!opening.hidden) tryOther.hidden = false;
                        }, 4500);
                    } else spinner.hidden = false;
                }, 450);
            }
            reveal();
        }
        function progress() {
            const end = duration();
            const now = video.currentTime || 0;
            if (!dragging) {
                seek.value = now;
                seek.style.setProperty('--watched', (end ? now / end * 100 : 0) + '%');
                text(clock, time(now));
            }
            seek.setAttribute('aria-valuetext', time(now) + ' / ' + time(video.duration));
        }
        function buffered() {
            const end = duration();
            let through = 0;
            for (let i = 0; end && i < video.buffered.length; i++) {
                if (video.buffered.start(i) <= video.currentTime + 0.1 && video.buffered.end(i) >= video.currentTime) {
                    through = video.buffered.end(i);
                    break;
                }
            }
            seek.style.setProperty('--buffered', (end ? Math.min(100, through / end * 100) : 0) + '%');
        }
        function metadata() {
            const end = duration();
            seek.max = end || 1;
            seek.disabled = shortBack.disabled = shortForward.disabled = !end;
            back.hidden = forward.hidden = end < 600;
            text(total, ' / ' + (video.duration === Infinity ? tr('Live','مباشر') : time(video.duration)));
            progress();
            buffered();
        }
        const key = options.catalogueKey;
        const previous = key && !options.switching && positions.get(key);
        if (previous) on(video, 'loadedmetadata', () => {
            if (Math.abs(duration() - previous.duration) > 3 || video.currentTime > 1 || video.seeking) return;
            video.currentTime = previous.position;
            resume.textContent = tr('Resumed at ', 'كمّلنا من ') + time(previous.position) +
                tr(' · Start over',' · ابدأ من الأول');
            resume.dir = direction;
            resume.hidden = false;
            const timeout = setTimeout(() => { resume.hidden = true; }, 7000);
            signal.addEventListener('abort', () => clearTimeout(timeout), {once:true});
        }, {once:true});
        on(resume, 'click', () => { go(0); play.focus({preventScroll:true}); });
        if (key) {
            on(video, 'ended', () => positions.delete(key));
            signal.addEventListener('abort', () => {
                const position = video.currentTime;
                const end = duration();
                if (!end || video.error) return;
                positions.delete(key);
                if (position >= 15 && end - position >= 15) {
                    positions.set(key, {position, duration:end});
                    if (positions.size > 30) positions.delete(positions.keys().next().value);
                }
            }, {once:true});
        }
        label(seek, tr('Seek','تغيير موضع التشغيل'));
        function previewAt(fraction) {
            if (!duration()) return;
            preview.hidden = false;
            text(preview, time(duration() * fraction));
            preview.style.left = 'clamp(40px, ' + (fraction * 100) + '%, 100% - 40px)';
        }
        on(seek, 'pointermove', event => {
            const rect = seek.getBoundingClientRect();
            previewAt(clamp((event.clientX - rect.left) / rect.width, 0, 1));
        });
        on(seek, 'pointerleave', () => { if (!dragging) preview.hidden = true; });
        on(seek, 'pointerdown', () => { dragging = true; reveal(); });
        on(seek, 'input', () => {
            const fraction = Number(seek.value) / Number(seek.max);
            if (!dragging) return go(Number(seek.value));
            // Dragging the thumb previews time without starting a network request per pixel.
            previewAt(fraction);
            seek.style.setProperty('--watched', fraction * 100 + '%');
            text(clock, time(Number(seek.value)));
        });
        function release(event) {
            if (!dragging) return;
            dragging = false;
            preview.hidden = true;
            if (event.type === 'pointercancel') progress();
            else go(Number(seek.value));
        }
        for (const event of ['pointerup','pointercancel']) on(window, event, release, {capture:true});
        on(seek, 'change', release);
        function setVolume(value) {
            try { video.volume = clamp(value, 0, 1); } catch { /* Some devices use hardware volume. */ }
            video.muted = value <= 0;
        }
        function toggleMute() {
            if (video.volume === 0) setVolume(0.5);
            else video.muted = !video.muted;
        }
        const mute = button('mute', '', '', toggleMute);
        label(volume, tr('Volume','مستوى الصوت'));
        on(volume, 'input', () => setVolume(Number(volume.value)));
        function sound() {
            const off = video.muted || !video.volume;
            mute.innerHTML = svg(off ? 'muted' : 'volume');
            label(mute, off ? tr('Unmute','تشغيل الصوت') : tr('Mute','كتم الصوت'));
            volume.value = off ? 0 : video.volume;
            const percent = Math.round(Number(volume.value) * 100) + '%';
            volume.setAttribute('aria-valuetext', percent);
            volume.style.setProperty('--watched', percent);
        }
        label(rate, tr('Playback speed','سرعة التشغيل'));
        for (const v of [0.5,0.75,1,1.25,1.5,1.75,2]) rate.add(new Option(v + '×', v));
        function speed() {
            const value = String(video.playbackRate);
            if (![...rate.options].some(option => option.value === value)) rate.add(new Option(value + '×', value));
            rate.value = value;
        }
        on(rate, 'change', () => {
            video.defaultPlaybackRate = video.playbackRate = Number(rate.value);
            show(rate.value + '×');
        });
        const settings = button('settings', svg('settings'), tr('Playback settings','إعدادات التشغيل'),
            () => togglePanel(panel.hidden));
        const close = button('close', svg('close'), tr('Close settings','إغلاق الإعدادات'), () => togglePanel(false));
        function togglePanel(open, restore = true) {
            panel.hidden = !open;
            settings.setAttribute('aria-expanded', String(open));
            layer.classList.toggle('watch-config', open);
            if (open) close.focus({preventScroll:true});
            else if (restore) settings.focus({preventScroll:true});
            reveal();
        }
        let dismissTap = false;
        on(document, 'pointerdown', e => {
            navigating = false;
            dismissTap = !panel.hidden && e.target === video;
            if (!panel.hidden && !panel.contains(e.target) && !settings.contains(e.target)) togglePanel(false, false);
        }, {capture:true});
        on(document, 'focusin', e => {
            if (!panel.hidden && !panel.contains(e.target) && e.target !== settings) togglePanel(false, false);
            if (stage.contains(e.target) || !stage.classList.contains('watch-idle')) reveal();
        });
        fit.value = options.fit === 'cover' ? 'cover' : 'contain';
        video.style.objectFit = fit.value;
        on(fit, 'change', () => { video.style.objectFit = fit.value; togglePanel(false); });
        let choose;
        function setQuality(rows, selected, change) {
            quality.replaceChildren();
            for (const {label, value} of rows) quality.add(new Option(label, value));
            quality.value = String(selected);
            quality.parentElement.hidden = rows.length < 2;
            choose = change;
        }
        on(quality, 'change', () => {
            togglePanel(false);
            choose?.(quality.value);
        });
        if (options.quality) setQuality(...options.quality);
        function tracks() {
            const list = [...video.textTracks].filter(track => ['subtitles','captions'].includes(track.kind));
            captions.parentElement.hidden = !list.length;
            captions.replaceChildren(new Option(tr('Off','إيقاف'), '-1'));
            list.forEach((track, index) => captions.add(new Option(track.label || track.language ||
                tr('Track ','مسار ') + (index + 1), index)));
            captions.value = String(list.findIndex(track => track.mode === 'showing'));
            captions.onchange = () => {
                const selected = Number(captions.value);
                list.forEach((track, i) => { track.mode = i === selected ? 'showing' : 'disabled'; });
                togglePanel(false);
            };
        }
        const pip = button('pip', svg('pip'), tr('Picture in picture','صورة داخل صورة'), async () => {
            try {
                if (document.pictureInPictureElement === video) await document.exitPictureInPicture();
                else await video.requestPictureInPicture();
            } catch { show(tr('Picture in picture unavailable','الصورة داخل صورة غير متاحة')); }
        });
        pip.hidden = !(document.pictureInPictureEnabled && video.requestPictureInPicture) || video.disablePictureInPicture;
        const pipState = () => pip.setAttribute('aria-pressed', String(document.pictureInPictureElement === video));
        const expanded = () => (document.fullscreenElement || document.webkitFullscreenElement) === stage;
        async function fullscreen() {
            try {
                if (expanded()) await (document.exitFullscreen || document.webkitExitFullscreen).call(document);
                else if (stage.requestFullscreen || stage.webkitRequestFullscreen) {
                    await (stage.requestFullscreen || stage.webkitRequestFullscreen).call(stage);
                } else video.webkitEnterFullscreen();
            } catch { show(tr('Fullscreen unavailable','ملء الشاشة غير متاح')); }
        }
        const full = button('fullscreen', svg('expand'), '', fullscreen);
        full.hidden = !(stage.requestFullscreen || stage.webkitRequestFullscreen || video.webkitEnterFullscreen);
        function size() {
            full.innerHTML = svg(expanded() ? 'collapse' : 'expand');
            label(full, expanded() ? tr('Exit fullscreen','الخروج من ملء الشاشة') : tr('Fullscreen','ملء الشاشة'));
            reveal();
        }
        on(document, 'fullscreenchange', size);
        on(document, 'webkitfullscreenchange', size);
        on(video, 'enterpictureinpicture', pipState);
        on(video, 'leavepictureinpicture', pipState);
        for (const event of ['play','playing','pause','ended','waiting','seeking','seeked','canplay','loadedmetadata']) on(video, event, playback);
        for (const event of ['loadedmetadata','durationchange']) on(video, event, metadata);
        for (const event of ['addtrack','removetrack','change']) on(video.textTracks, event, tracks);
        on(video, 'timeupdate', progress);
        on(video, 'progress', buffered);
        on(video, 'seeked', buffered);
        on(video, 'ratechange', speed);
        on(video, 'volumechange', sound);
        // Pointer taps on the picture are separate from presses on the controls.
        on(stage, 'pointermove', event => {
            if (event.pointerType === 'mouse') {
                navigating = false;
                reveal();
            }
        });
        on(stage, 'pointerdown', event => {
            touch = event.pointerType === 'touch' || event.pointerType === 'pen';
            if (layer.contains(event.target)) reveal();
        });
        on(video, 'click', e => {
            if (dismissTap) return;
            const rect = video.getBoundingClientRect();
            const x = (e.clientX - rect.left) / rect.width;
            const side = x < 0.35 ? -1 : x > 0.65 ? 1 : 0;
            if (tap && side === tapSide) {
                clearTimeout(tap);
                tap = null;
                if (side) skipBy(side * 10);
                else fullscreen();
                return;
            }
            clearTimeout(tap);
            tapSide = side;
            const tapped = touch;
            tap = setTimeout(() => {
                tap = null;
                if (!tapped || !active()) usePlay();
                else if (stage.classList.contains('watch-idle')) reveal();
                else stage.classList.add('watch-idle');
            }, 265);
        });
        function keys(event) {
            if (event.defaultPrevented || event.altKey || event.metaKey || event.ctrlKey || !stage.isConnected) return;
            const el = event.target;
            const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
            if (key === 'Tab') navigating = true;
            if (!panel.hidden) {
                if (key === 'Escape') togglePanel(false);
                else if (['Tab','ArrowLeft','ArrowRight'].includes(key) || (el === close && key === 'ArrowDown')) {
                    const fields = [...panel.querySelectorAll('button,select')].filter(field => field.offsetWidth);
                    const step = key === 'ArrowLeft' || event.shiftKey ? -1 : 1;
                    fields[(fields.indexOf(el) + step + fields.length) % fields.length].focus();
                } else return;
            } else if (key === 'Escape' && expanded()) {
                fullscreen();
            } else {
                if (!stage.contains(el) && el !== document.body && el.id !== 'closeModal') return;
                if (el.matches('textarea, [contenteditable]')) return;
                const bar = el.closest('.watch-tools');
                if (bar && (key === 'ArrowLeft' || key === 'ArrowRight') && !event.shiftKey) {
                    const controls = [...bar.querySelectorAll('button, input, select')].filter(control => control.offsetWidth);
                    const next = controls[controls.indexOf(el) + (key === 'ArrowLeft' ? -1 : 1)];
                    navigating = !!next;
                    (next || play).focus();
                } else if (el === rate && ['ArrowUp','ArrowDown','Home','End',' '].includes(key)) return;
                else if (el === volume && ['ArrowUp','ArrowDown','Home','End'].includes(key)) return;
                else if (key === 'ArrowUp' && (bar || el === seek)) {
                    navigating = false;
                    play.focus();
                } else if (key === 'ArrowUp' && (tryOther.offsetWidth || resume.offsetWidth)) {
                    navigating = true;
                    (tryOther.offsetWidth ? tryOther : resume).focus();
                } else if (key === 'ArrowDown' && (el === tryOther || el === resume)) {
                    navigating = false;
                    play.focus();
                } else if (key === 'ArrowDown' && !bar) {
                    navigating = true;
                    (el === seek || seek.disabled ? mute : seek).focus();
                } else if (key === 'ArrowLeft' || key === 'ArrowRight') {
                    skipBy((key === 'ArrowRight' ? 1 : -1) * (event.shiftKey ? 600 : 10));
                } else if (key === 'MediaRewind' || key === 'j') skipBy(-10);
                else if (key === 'MediaFastForward' || key === 'l') skipBy(10);
                else if (key === 'Home') go(0);
                else if (key === 'End') go(duration());
                else if (key === 'm') toggleMute();
                else if (key === 'f' && !full.hidden && !event.repeat) fullscreen();
                else if (key === 'k' || key === 'MediaPlayPause' || (key === 'Enter' && el === play) ||
                        (key === ' ' && (el === play || !el.matches('button')))) {
                    navigating = false;
                    if (!event.repeat) usePlay();
                } else return;
            }
            event.preventDefault();
            event.stopPropagation();
            reveal();
        }
        on(document, 'keydown', keys, {capture:true});
        signal.addEventListener('abort', () => {
            for (const id of [idle, notice, waiting, slowStart, tap]) clearTimeout(id);
            stage.classList.remove('watch-idle', 'watch-stage');
            layer.remove();
        }, {once:true});
        metadata();
        playback();
        speed();
        sound();
        tracks();
        pipState();
        size();
        stage.classList.add('watch-stage');
        stage.append(layer);
        video.controls = false;
        const frame = requestAnimationFrame(() => {
            const focused = document.activeElement;
            if (stage.isConnected && (focused === document.body || focused.id === 'closeModal')) {
                play.focus({preventScroll:true});
            }
        });
        signal.addEventListener('abort', () => cancelAnimationFrame(frame), {once:true});
        return {setQuality, destroy:() => life.abort()};
    }

    function attach(video, options = {}) {
        if (!video.parentElement || !window.AbortController) return;
        const life = new AbortController();
        try {
            video._controls = build(video, video.parentElement, document.createElement('div'), life, options);
        } catch (error) {
            // Old TV browsers can lack standard media events. Keep native controls usable.
            life.abort();
            video.controls = true;
            console.warn('Using browser video controls.', error.name);
        }
    }
    return {attach};
})();
