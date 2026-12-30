function movieKey(name) {
    return name.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

// Public, dated review scores are a single optional first-party asset.
// No per-card network lookups and no substitution of a publisher's own votes.
const filmRatings = (() => {
    const key = (type, year, name) => [type, year, movieKey(name)].join('|');
    const ids = new Map([[key('movie', 2026, 'Ghost Soldier'), 'tt38686316']]);
    for (const item of Object.values(catalog).flat()) {
        const id = item.imdb || item.poster?.match(/\/poster\/medium\/(tt\d{7,10})\//)?.[1];
        if (/^tt\d{7,10}$/.test(id)) ids.set(key(item.type, item.year, item.name), id);
    }
    const ratings = new Map();
    let loading, ready = false, seeded = false, retryAt = 0;
    function index(rows) {
        for (const [id, type, year, score, date, qid, ...names] of rows) {
            if (!/^tt\d{7,10}$/.test(id) || !/^Q\d+$/.test(qid) || !Number.isFinite(score) ||
                score < 1 || score > 10 || !/^\d{4}-\d\d-\d\d$/.test(date)) continue;
            const result = {id, score:score.toFixed(1), date, qid};
            for (const name of names) {
                const k = key(type, year, name);
                if (ids.has(k) && ids.get(k) !== id) continue;
                // Two different IMDb IDs for the same title and year
                // need a curated ID. Keep a search link otherwise.
                if (ratings.has(k) && ratings.get(k)?.id !== id) ratings.set(k, null);
                else ratings.set(k, result);
            }
        }
    }
    async function load() {
        try {
            const response = await fetch('/ratings.json', {priority:'low', credentials:'omit', signal:AbortSignal.timeout(8000)});
            if (!response.ok) return;
            index(await response.json());
            ready = true;
        } catch { /* Keep the title and search links when offline. */ }
        finally { loading = null; retryAt = Date.now() + 60000; }
    }
    function add(root, item, mode) {
        if (!['movie','series'].includes(item.type)) return;
        if (!seeded && typeof packagedRatings !== 'undefined') {
            index(packagedRatings);
            seeded = true;
        }
        const {title, year} = titleMeta(item);
        const k = key(item.type, year, title);
        const direct = ids.get(k);
        const compact = mode !== 'detail';
        const dated = /^(?:19|20)\d\d$/.test(year);
        const movieCard = mode === 'card' && item.type === 'movie';
        if (compact && !dated && !movieCard) return;
        const query = [title, year].filter(Boolean).join(' ');
        let link, box;
        function showScore() {
            const result = ratings.get(k);
            if (!result) return;
            const {id, score, date, qid} = result;
            const label = 'IMDb · ' + score + '/10 · ' + date + ' · Wikidata · ' + query;
            if (!link) {
                const badge = document.createElement('span');
                badge.className = 'imdb-' + mode;
                badge.title = label;
                const mark = document.createElement('bdi');
                mark.dir = 'ltr';
                mark.className = 'imdb-link scored';
                mark.textContent = '★ ' + score + ' IMDb';
                badge.append(mark);
                root.append(badge);
                return;
            }
            link.href = 'https://www.imdb.com/title/' + id + '/ratings/';
            link.textContent = '★ ' + score + ' IMDb ↗';
            link.dir = 'ltr';
            link.classList.add('scored');
            link.title = label;
            link.setAttribute('aria-label', link.textContent + ' · ' + query + ' · Wikidata · ' + date);
            if (compact) return;
            const source = document.createElement('a');
            source.href = 'https://www.wikidata.org/wiki/' + qid + '#P444';
            source.target = '_blank';
            source.rel = 'noopener noreferrer';
            const stamp = document.createElement('bdi');
            stamp.textContent = date;
            source.append(tr('Archived by Wikidata · ','تقييم محفوظ في ويكي بيانات · '), stamp);
            box.append(source);
        }
        if (!compact || movieCard) {
            box = document.createElement('span');
            box.className = 'imdb-' + mode;
            link = document.createElement('a');
            link.className = 'imdb-link';
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.dir = compact ? 'ltr' : 'auto';
            const description = direct ? tr('View on IMDb','عرض على IMDb') : tr('Search IMDb','بحث في IMDb');
            link.href = direct ? 'https://www.imdb.com/title/' + direct + '/' :
                'https://www.imdb.com/find/?s=tt&q=' + encodeURIComponent(query);
            link.title = description + ' · ' + query;
            link.setAttribute('aria-label', link.title);
            link.textContent = (compact ? 'IMDb' : description) + ' ↗';
            box.append(link);
            root.append(box);
        }
        if (ratings.has(k)) showScore();
        else if (dated && !ready && Date.now() >= retryAt && (!compact || !lightMode)) {
            (loading ||= load()).then(() => { if (root.isConnected) showScore(); });
        }
    }
    return {add};
})();

// A local, art-directed lead is ready on first paint. On alternate days a
// publisher film with a wide still and a synopsis takes the first slot. The
// remaining films always come from today's catalogue, when available.
function highlights(feed) {
    const day = feed?.day ?? cairoDay();
    const classics = rotate(offlineFeatures, day);
    if (!feed?.featured.length) return classics;
    const live = feed.featured;
    const landscape = live.find(item => item.backdrop && item.summary);
    const lead = landscape ? offlineFeatures[Math.floor(day / 2) % offlineFeatures.length] : classics[0];
    const items = day % 2 || !landscape ? [lead, ...live] : [landscape, lead, ...live];
    const seen = new Set();
    return items.filter(item => {
        if (!item) return false;
        const id = movieKey(titleMeta(item).title);
        if (seen.has(id)) return false;
        seen.add(id);
        return true;
    });
}

function featureArt(hero, item) {
    const container = hero.querySelector('.backdrop');
    const original = featuredMatch(item);
    container.classList.remove('portrait', 'no-picture');
    container.replaceChildren();
    loadArtwork(container, [original?.backdrop, item.backdrop, releasePortrait(item), item.poster], img => {
        if (img.naturalWidth < img.naturalHeight * 1.25) {
            container.classList.add('portrait');
            img.className = 'feature-cover';
            if (!lightMode) container.append(artworkBackground(img));
        }
        container.append(img);
    }, () => container.classList.add('no-picture'), true);
}

function filmMeta(item) {
    const {year} = titleMeta(item);
    const minutes = Number(item.runtime);
    const duration = minutes > 0 ? [
        minutes >= 60 && Math.floor(minutes / 60) + tr('h',' س'),
        minutes % 60 && (minutes % 60) + tr('m',' د')
    ].filter(Boolean).join(' ') : '';
    const genres = (isArabic && item.arGenres) || item.genres;
    return [year, duration, ...(Array.isArray(genres) ? genres.slice(0, 2) : []),
        /مدبلج/.test(item.name) && tr('Dubbed','مدبلج')].filter(Boolean)
        .map(s => `<span><bdi>${escapeHtml(s)}</bdi></span>`).join('');
}

function filmSummary(item) {
    return (isArabic && item.arSummary) || item.summary || '';
}

function featureBanner(featured, day) {
    const hero = document.createElement('section');
    hero.className = 'feature';
    hero.setAttribute('aria-label', tr('Featured movies','أفلام مختارة'));
    hero.setAttribute('aria-roledescription', tr('carousel','عرض شرائح'));
    hero.innerHTML = `<div class="backdrop" aria-hidden="true"></div>
        <div class="container feature-inner">
            <div class="feature-copy">
                <a class="feature-link" href="/?view=today" data-view="today">
                    ${icon('sparkle')}${tr('Today’s picks','اختيارات اليوم')}
                </a>
                <div class="feature-text" aria-live="polite" aria-atomic="true"></div>
            </div>
            <div class="feature-controls">
                <button class="arrow" aria-label="${tr('Previous featured movie','الفيلم السابق')}">${icon('back')}</button>
                <div class="steps"></div>
                <button class="arrow" aria-label="${tr('Next featured movie','الفيلم التالي')}">${icon('next')}</button>
            </div>
        </div>`;
    const content = hero.querySelector('.feature-text');
    let current = 0;
    const dots = featured.map((item, i) => {
        const button = document.createElement('button');
        const {title} = titleMeta(item);
        button.title = title;
        button.setAttribute('aria-label', tr('Show ', 'عرض ') + title);
        button.onclick = () => show(i);
        hero.querySelector('.steps').append(button);
        return button;
    });
    function show(index, manual = true) {
        const i = current = (index + featured.length) % featured.length;
        const item = featured[i];
        if (manual) chosenFeature = {url:item.url, day};
        const {title} = titleMeta(item);
        const summary = filmSummary(item);
        const original = featuredMatch(item);
        const logo = original?.logo;
        hero.dataset.feature = logo ? catalog.movies.indexOf(original) : 'live';
        featureArt(hero, item);
        clearArtwork(content);
        content.innerHTML = `<h1 dir="auto">${escapeHtml(title)}</h1>
            <div class="film-meta">${filmMeta(item)}<span class="provider-badge">${escapeHtml(sourceLabels[item.source])}</span></div>
            ${summary ? '<p dir="auto">' + escapeHtml(summary) + '</p>' : ''}
            <div class="feature-actions">
                <button class="btn-primary">${icon('play')}${tr('Watch now','شاهد الآن')}</button>
                <button class="btn-secondary details-btn">${icon('info')}${tr('Details','التفاصيل')}</button>
            </div>`;
        filmRatings.add(content.querySelector('.film-meta'), item, 'hero');
        if (logo) {
            const heading = content.querySelector('h1');
            loadArtwork(heading, [logo], img => {
                img.className = 'film-logo';
                img.alt = title;
                heading.dir = document.documentElement.dir;
                heading.replaceChildren(img);
            }, () => { heading.textContent = title; });
        }
        content.querySelector('.btn-primary').onclick = () =>
            handleItemClick(item, item.type, offlineFeatures.includes(item) ? 'auto' : true);
        content.querySelector('.details-btn').onclick = () => showFilmDetails(item);
        content.querySelector('.feature-actions').append(saveButton(item, true));
        dots.forEach((button, idx) => button.setAttribute('aria-pressed', String(idx === i)));
    }
    const [prev, next] = hero.querySelectorAll('.arrow');
    hero.querySelector('.feature-controls').hidden = featured.length < 2;
    prev.onclick = () => show(current - 1);
    next.onclick = () => show(current + 1);
    let start;
    hero.ontouchstart = event => { start = event.touches[0]; };
    hero.ontouchend = event => {
        if (!start || event.target.closest('button, a') || event.touches.length) return;
        const dx = event.changedTouches[0].clientX - start.clientX;
        const dy = event.changedTouches[0].clientY - start.clientY;
        if (Math.abs(dx) > Math.max(50, Math.abs(dy) * 1.75)) show(current + (isArabic ? 1 : -1) * Math.sign(dx));
    };
    // Only a deliberate choice takes priority over a newly loaded lead.
    const selected = chosenFeature?.day === day ? featured.findIndex(item => item.url === chosenFeature.url) : -1;
    show(Math.max(0, selected), false);
    return hero;
}

function showFilmDetails(item) {
    state.modalHistory = [];
    state.activeItem = item;
    const {title} = titleMeta(item);
    openModal(title);
    const panel = document.createElement('div');
    panel.className = 'film-details';
    const summary = filmSummary(item);
    panel.innerHTML = `<div class="detail-copy">
        <div class="film-meta">${filmMeta(item)}<span class="provider-badge">${escapeHtml(sourceLabels[item.source])}</span></div>
        ${summary ? '<p dir="auto">' + escapeHtml(summary) + '</p>' : ''}
        <div class="detail-actions">
            <button class="btn-primary">${icon('play')}${tr('Watch now','شاهد الآن')}</button>
            <button class="btn-secondary">${icon('download')}${tr('Quality & downloads','الجودة والتحميل')}</button>
        </div>
    </div>`;
    panel.prepend(poster(item));
    filmRatings.add(panel.querySelector('.film-meta'), item, 'detail');
    const [watch, options] = panel.querySelectorAll('button');
    watch.onclick = () => handleItemClick(item, item.type, offlineFeatures.includes(item) ? 'auto' : true, true);
    options.onclick = () => handleItemClick(item, item.type, false, true);
    panel.querySelector('.detail-actions').append(saveButton(item, true));
    dom.modalList.append(panel);
}

function rail(heading, items, view) {
    const section = document.createElement('section');
    section.className = 'rail-section';
    section.dataset.section = view;
    section.setAttribute('aria-label', heading);
    section.innerHTML = `<div class="rail-head"><h2>${heading}</h2>
        <div class="rail-controls">
            <a href="/?view=${view}" data-view="${view}">${tr('View all','عرض الكل')}${icon('next')}</a>
            <button class="arrow" aria-label="${tr('Previous ', 'السابق من ')}${heading}">${icon('back')}</button>
            <button class="arrow" aria-label="${tr('More ', 'المزيد من ')}${heading}">${icon('next')}</button>
        </div></div><div class="rail"></div>`;
    const strip = section.querySelector('.rail');
    items.forEach((item, index) => strip.append(titleCard(item, 'pick', index)));
    const [prev, next] = section.querySelectorAll('button.arrow');
    const refresh = () => {
        const left = Math.abs(strip.scrollLeft);
        prev.disabled = left < 2;
        next.disabled = left + strip.clientWidth >= strip.scrollWidth - 2;
        prev.hidden = next.hidden = strip.scrollWidth <= strip.clientWidth + 2;
    };
    const move = n => strip.scrollBy({left:(isArabic ? -1 : 1) * n * strip.clientWidth});
    prev.onclick = () => move(-1);
    next.onclick = () => move(1);
    strip.onscroll = refresh;
    if (window.ResizeObserver) railObserver.observe(strip);
    requestAnimationFrame(refresh);
    return section;
}

const browseLabels = {
    home:['Home','الرئيسية'], movies:['Movies','أفلام'], series:['Series','مسلسلات'],
    egypt:['Arabic cinema','سينما عربية'], today:['Today’s picks','اختيارات اليوم'],
    library:['My library','مكتبتي'], search:['Search','البحث']
};
const pageName = view => tr(...browseLabels[view]);

function todayTitles(feed) {
    const day = feed.day;
    const movies = feed.movies.length ? feed.movies : offlinePicks.movies;
    const shows = feed.series.length ? feed.series : offlinePicks.series;
    const local = feed.arabic.length ? feed.arabic : offlinePicks.egypt;
    const seen = new Set();
    // Spotlight films come first. Change the supporting lineup each day too.
    return [...highlights(feed), ...rotate(movies, day).slice(0, 6),
        ...rotate(local, day).slice(0, 4), ...rotate(shows, day).slice(0, 6)].filter(item => {
        const key = movieKey(titleMeta(item).title) + item.type;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
    });
}

// Filter and sort the full data first. Only the displayed page owns DOM
// nodes, image observers and event handlers.
const titlesPerPage = lightMode ? 12 : 24;
function pageItems(items, nav, requested, change) {
    const size = titlesPerPage;
    const total = Math.ceil(items.length / size);
    const page = Math.max(1, Math.min(requested || 1, total));
    const start = (page - 1) * size;
    const rows = items.slice(start, start + size);
    const focused = nav.contains(document.activeElement) && document.activeElement;
    nav.replaceChildren();
    nav.hidden = total <= 1;
    if (nav.hidden) return {rows, page};
    nav.className = 'pagination';
    nav.setAttribute('aria-label', tr('Pages','الصفحات'));
    function add(number, name, arrow) {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.page = number;
        button.setAttribute('aria-label', name);
        button.disabled = number < 1 || number > total;
        if (arrow) {
            button.className = 'page-' + arrow;
            button.innerHTML = icon(arrow);
        } else button.textContent = number;
        if (number === page) button.setAttribute('aria-current','page');
        else button.onclick = () => change(number);
        nav.append(button);
    }
    add(page - 1, tr('Previous page','الصفحة السابقة'), 'back');
    const first = Math.max(1, Math.min(page - 1, total - 2));
    for (let n = first; n <= Math.min(total, first + 2); n++) {
        add(n, tr('Page ','صفحة ') + n + tr(' of ',' من ') + total);
    }
    add(page + 1, tr('Next page','الصفحة التالية'), 'next');
    const range = document.createElement('span');
    range.dir = 'ltr';
    range.textContent = (start + 1) + '–' + (start + rows.length) + ' / ' + items.length;
    nav.append(range);
    if (focused) {
        const same = [...nav.querySelectorAll('button:enabled')].find(button => button.className === focused.className &&
            (button.className || button.dataset.page === focused.dataset.page));
        (same || nav.querySelector('[aria-current]'))?.focus({preventScroll:true});
    }
    return {rows, page};
}

function focusPage(grid) {
    const first = grid.querySelector('.pick, .result-item, .drawer-item');
    first?.focus({preventScroll:true});
    if (grid === dom.favoritesList) grid.scrollTop = 0;
    else grid.scrollIntoView({block:'start', behavior:'instant'});
}

function cataloguePage(section, view, items) {
    const header = document.createElement('div');
    header.className = 'collection-header';
    const title = document.createElement('div');
    title.innerHTML = `<h1>${pageName(view)}</h1><span role="status" class="collection-count"></span>`;
    if (view === 'today') {
        const date = new Intl.DateTimeFormat(tr('en-GB','ar-EG'), {
            timeZone:'Africa/Cairo', weekday:'long', month:'long', day:'numeric'
        }).format(new Date());
        const line = document.createElement('p');
        line.className = 'day-label';
        line.textContent = date;
        title.prepend(line);
    }
    header.append(title);
    const tools = document.createElement('div');
    tools.className = 'collection-tools';
    const grid = document.createElement('div');
    grid.className = 'grid';
    const pager = document.createElement('nav');
    pager.hidden = true;
    const empty = document.createElement('div');
    empty.className = 'empty-state';
    empty.hidden = true;
    const cards = items.map(item => ({item, ...titleMeta(item)}));
    const filters = state.browseFilters;
    function control(name, label, options) {
        const select = document.createElement('select');
        select.name = name;
        select.setAttribute('aria-label', label);
        for (const [value, text] of options) select.add(new Option(text, value));
        if (options.some(([value]) => value === filters[name])) select.value = filters[name];
        select.onchange = () => { filters[name] = select.value; update(1); };
        tools.append(select);
        return select;
    }
    const sources = [...new Set(items.map(item => item.source))];
    const years = [...new Set(cards.map(entry => String(entry.year)).filter(y => /^(19|20)\d{2}$/.test(y)))].sort().reverse();
    const mixed = view === 'today' || view === 'library';
    const kind = mixed && control('kind', tr('Content type','نوع المحتوى'), [
        ['',tr('All types','كل الأنواع')],['movie',pageName('movies')],['series',pageName('series')]
    ]);
    const source = sources.length > 1 && control('source', tr('Filter by source','تصفية حسب المصدر'), [
        ['',tr('All sources','كل المصادر')], ...sources.map(id => [id,sourceLabels[id]])
    ]);
    const year = !mixed && years.length > 1 && control('year', tr('Release year','سنة الإصدار'),
        [['',tr('All years','كل السنوات')], ...years.map(value => [value,value])]);
    const sort = control('sort', tr('Sort by','الترتيب'), [
        ['',view === 'library' ? tr('Recently saved','حُفظ مؤخرًا') : tr('Recommended','مقترح لك')],
        ['year',tr('Newest first','الأحدث أولًا')], ['az',tr('Title A–Z','حسب الاسم')]
    ]);
    header.append(tools);
    section.append(header, grid, pager, empty);
    if (view === 'library') {
        const share = document.createElement('button');
        share.className = 'btn-secondary';
        share.innerHTML = icon('share') + tr('Share','مشاركة');
        share.onclick = shareFavoritesList;
        tools.append(share);
        if (!items.length) {
            tools.hidden = true;
            empty.hidden = false;
            empty.innerHTML = `${icon('save')}<h2>${tr('Your library is empty','مكتبتك فارغة')}</h2>
                <p>${tr('Save films and series with the bookmark on any title.','اضغط على علامة الحفظ على أي فيلم أو مسلسل لإضافته هنا.')}</p>
                <a class="btn-primary" data-view="home" href="/">${tr('Browse titles','تصفّح الأعمال')}</a>`;
            return;
        }
    }
    empty.innerHTML = `<p>${tr('No titles match these filters.','مفيش نتائج تناسب الفلاتر دي.')}</p>
        <button class="btn-secondary">${tr('Reset filters','إلغاء الفلاتر')}</button>`;
    empty.querySelector('button').onclick = () => {
        tools.querySelectorAll('select').forEach(select => { select.value = filters[select.name] = ''; });
        update(1);
        tools.querySelector('select').focus();
    };

    function update(requested) {
        const showing = cards.filter(entry =>
            (!kind || !kind.value || (kind.value === 'movie') === (entry.item.type === 'movie')) &&
            (!source || !source.value || source.value === entry.item.source) &&
            (!year || !year.value || year.value === String(entry.year)));
        if (sort.value === 'az') showing.sort((a,b) => a.title.localeCompare(b.title, tr('en','ar'), {sensitivity:'base'}));
        if (sort.value === 'year') showing.sort((a,b) => (+b.year || 0) - (+a.year || 0));
        const count = showing.length;
        title.querySelector('.collection-count').textContent = tr(count + (count === 1 ? ' title' : ' titles'), count + ' عمل');
        empty.hidden = count > 0;
        const {rows, page} = pageItems(showing, pager, requested, number => {
            update(number);
            focusPage(grid);
        });
        filters.page = page;
        clearArtwork(grid);
        grid.replaceChildren(...rows.map(({item}) => titleCard(item, 'pick')));
    }
    update(filters.page);
}

// Keep native editing and video controls intact. The same navigation bar
// moves from the header to the bottom of the viewport on small screens.
function panelKeys(event) {
    const start = event.target;
    const panel = start.closest('#drawer, #mainModal');
    if (!panel || start.closest('.watch-ui, video, textarea, [contenteditable]') ||
        panel === dom.mainModal && !panel.querySelector('.movie-sources, .choice, .series-guide, .guide-navigation')) return;
    // Arrows move between controls on a TV remote. Enter or Space opens
    // a native picker and the picker handles arrows until it closes.
    const select = start.matches('.guide-season, .guide-navigation select');
    if (start.matches('select') && (!select || CSS.supports('selector(:open)') && start.matches(':open'))) return;
    const horizontal = event.key === 'ArrowLeft' || event.key === 'ArrowRight';
    if (horizontal && start.matches('input') && (start.value || !start.closest('.guide-toolbar'))) return;
    const step = event.key === 'ArrowDown' || event.key === 'ArrowRight' ? 1 : -1;
    const origin = start.getBoundingClientRect();
    let target, best = Infinity;
    for (const control of panel.querySelectorAll('button:enabled, a[href], input, summary, select')) {
        if (control === start || control.closest('.watch-ui')) continue;
        const rect = control.getBoundingClientRect();
        if (!rect.width || !rect.height) continue;
        const dx = (rect.left + rect.right - origin.left - origin.right) / 2;
        const dy = (rect.top + rect.bottom - origin.top - origin.bottom) / 2;
        const distance = (horizontal ? dx : dy) * step;
        const across = Math.abs(horizontal ? dy : dx);
        if (distance < 8 || horizontal && across > 20) continue;
        const score = distance + across * (horizontal ? 2 : .28);
        if (score < best) { best = score; target = control; }
    }
    if (select) event.preventDefault();
    if (target) {
        event.preventDefault();
        target.focus({preventScroll:true});
        target.scrollIntoView({block:'nearest', inline:'nearest', behavior:'instant'});
    }
}

function browseKeys(event) {
    if (event.defaultPrevented || !/^Arrow(Up|Down|Left|Right)$/.test(event.key) ||
        event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (document.body.classList.contains('is-locked')) return panelKeys(event);
    if (event.target.closest('input, textarea, select, video, [contenteditable], .popover')) return;
    const start = event.target;
    const nav = document.getElementById('navigation');
    const dock = getComputedStyle(nav).position === 'fixed';
    const forward = event.key === 'ArrowRight' || event.key === 'ArrowDown';
    const horizontal = event.key === 'ArrowLeft' || event.key === 'ArrowRight';
    const step = forward ? 1 : -1;
    const rect = node => node.getBoundingClientRect();
    const center = node => rect(node).left + rect(node).width / 2;
    const enabled = node => !node.disabled && node.getClientRects().length;
    const rows = [];
    function add(nodes) {
        const row = [...nodes].filter(enabled);
        if (row.length) rows.push(row);
    }
    const links = [...nav.querySelectorAll('a')];
    add([...(dock ? [] : links), dom.searchBtn, dom.sourceToggle, dom.favoritesBtn, document.getElementById('languageBtn')]);
    for (const group of document.querySelectorAll('.feature-actions, .feature-controls, .rail-controls, .rail, .grid, .pagination, .empty-state')) {
        if (group.classList.contains('grid')) {
            let row = [];
            for (const button of group.querySelectorAll('.pick, .result-item')) {
                if (!enabled(button)) continue;
                if (row.length && Math.abs(rect(button).top - rect(row[0]).top) > 4) {
                    rows.push(row);
                    row = [];
                }
                row.push(button);
            }
            if (row.length) rows.push(row);
        } else add(group.querySelectorAll('a:not(.imdb-link), button:not(.fav-toggle), .hero-save'));
    }
    if (dock) add(links);
    const index = rows.findIndex(row => row.includes(start));
    let next;
    if (start === document.body) next = nav.querySelector('[aria-current]') || links[0];
    else if (start.id === 'main' && !horizontal) next = rows[forward ? 1 : 0]?.[0];
    else if (index < 0) return;
    else if (horizontal) {
        const row = rows[index];
        next = row[row.indexOf(start) + step * (isArabic ? -1 : 1)];
    } else {
        const x = center(start);
        const nearest = row => row.reduce((a, b) => Math.abs(center(a) - x) <= Math.abs(center(b) - x) ? a : b);
        if (dock && nav.contains(start)) {
            // ArrowUp from a pinned tab returns to the bottom visible row,
            // without jumping to the end of an off-screen catalogue.
            const bottom = rect(nav).top;
            if (!forward) {
                for (let i = index - 1; i > 0; i--) {
                    const visible = rows[i].filter(node => rect(node).top < bottom - 8 && rect(node).bottom > 0);
                    if (visible.length) { next = nearest(visible); break; }
                }
            }
            next ||= forward ? null : rows[0][0];
            event.preventDefault();
        } else {
            const row = rows[index + step];
            if (row) next = row === rows.at(-1) && dock ? nav.querySelector('[aria-current]') || nearest(row) : nearest(row);
        }
    }
    if (!next) return;
    event.preventDefault();
    next.focus({preventScroll:true});
    if (!next.closest('.site-header')) next.scrollIntoView({block:'nearest', inline:'nearest', behavior:'instant'});
}
document.addEventListener('keydown', browseKeys);
