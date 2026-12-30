// Private catalogue reader. Only public listing fields cross the service boundary.
const origin = 'https://egydead.ca';
const titlePath = /^\/titles\/([1-9]\d{0,11})\/([\p{L}\p{N}\p{M}_-]+)(?:\/season\/(\d{1,5})(?:\/episode\/(\d{1,6}))?)?\/?$/u;
const maxHtmlBytes = 4 * 1024 * 1024;

function requestPage(input) {
    if (typeof input?.path !== 'string' || input.path.length > 4096 || Object.keys(input).length !== 1) return null;
    let path;
    try { path = decodeURIComponent(input.path); } catch { return null; }
    if (/[\u0000-\u001f\u007f]/.test(path)) return null;
    if (input.path === '/') return {kind:'channel', path:'/'};
    if (path.startsWith('/search/')) {
        const query = path.slice(8).trim();
        if (!query || query === '.' || query === '..' || query.length > 300) return null;
        return {kind:'search', path:'/search/' + encodeURIComponent(query)};
    }
    const match = titlePath.exec(path);
    if (!match) return null;
    const [, id, slug, season, episode] = match;
    const kind = episode ? 'episode' : season ? 'season' : 'title';
    let route = '/titles/' + id + '/' + encodeURIComponent(slug);
    if (season) route += '/season/' + season;
    if (episode) route += '/episode/' + episode;
    return {kind, path:route, id, season, episode};
}

function pick(entry, fields) {
    const result = {};
    for (const key of fields) {
        const value = entry?.[key];
        if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
            result[key] = value;
        }
    }
    return result;
}

const titleFields = ['id', 'model_type', 'is_series', 'name', 'poster', 'release_date', 'year', 'seasons_count'];
const seasonFields = ['id', 'title_id', 'number', 'episodes_count'];
const episodeFields = ['id', 'title_id', 'season_number', 'episode_number', 'name', 'poster'];

function list(block, fields) {
    if (!Array.isArray(block?.data)) return undefined;
    return {
        ...pick(block, ['current_page', 'next_page', 'last_page', 'per_page', 'total']),
        data: block.data.map(item => pick(item, fields)),
    };
}

function videos(entry, titleId, episodeId) {
    if (!Array.isArray(entry?.videos)) return [];
    return entry.videos.filter(v => v?.category === 'full' && v.approved === true &&
        v.title_id === titleId && (episodeId == null ? v.episode_id == null : v.episode_id === episodeId) &&
        typeof v.src === 'string' && /^(https:)?\/\//.test(v.src)
    ).map(v => pick(v, ['category', 'approved', 'title_id', 'episode_id', 'src']));
}

function catalogueData(html, route) {
    const start = /<script\b[^>]*>\s*window\.bootstrapData\s*=\s*/i.exec(html);
    if (!start) throw new Error('Missing catalogue');
    const offset = start.index + start[0].length;
    const end = html.indexOf('</script>', offset);
    if (end < 0) throw new Error('Incomplete catalogue');
    const json = html.slice(offset, end).trim().replace(/;$/, '');
    const data = JSON.parse(json)?.loaders?.[route.kind + 'Page'];
    if (route.kind === 'channel') {
        const sections = data?.channel?.content?.data;
        if (!Array.isArray(sections)) throw new Error('Invalid homepage');
        const fields = [...titleFields, 'backdrop', 'description', 'runtime'];
        function channelTitle(title) {
            const card = pick(title, fields);
            // A badge can be plain text or an object with extra private fields.
            const values = [title.quality, title.quality_label, title.video_quality, title.badge, title.label,
                ...(Array.isArray(title.badges) ? title.badges.slice(0, 12) : [])];
            const badges = values.map(v => typeof v === 'string' ? v : v?.label || v?.name)
                .filter(v => typeof v === 'string' && v.length <= 100);
            if (badges.length) card.badges = badges;
            return card;
        }
        const rows = sections.filter(s => ['trending', 'Movies', 'series'].includes(s?.slug) &&
            Array.isArray(s.content?.data)).map(s => ({
            slug:s.slug,
            content:{data:s.content.data.filter(t => t?.model_type === 'title')
                .slice(0, 20).map(channelTitle)},
        }));
        if (!rows.some(s => s.content.data.length)) throw new Error('Empty homepage');
        return {channel:{content:{data:rows}}};
    }
    if (route.kind === 'search') {
        if (!Array.isArray(data?.results)) throw new Error('Invalid search');
        return {results:data.results.filter(t => t?.model_type === 'title').map(t => pick(t, titleFields))};
    }
    if (String(data?.title?.id) !== route.id) throw new Error('Different title');
    const title = pick(data.title, titleFields);
    if (route.kind === 'episode') {
        const ep = data.episode;
        if (!Number.isInteger(ep?.id) || ep.title_id !== title.id ||
            String(ep.season_number) !== route.season || String(ep.episode_number) !== route.episode) {
            throw new Error('Different episode');
        }
        return {title, episode:{...pick(ep, episodeFields), videos:videos(ep, title.id, ep.id)}};
    }
    if (route.kind === 'season') {
        if (String(data.season?.number) !== route.season || data.season.title_id !== title.id) {
            throw new Error('Different season');
        }
        return {title, season:pick(data.season, seasonFields), episodes:list(data.episodes, episodeFields)};
    }
    title.videos = videos(data.title, title.id);
    return {title, seasons:list(data.seasons, seasonFields), episodes:list(data.episodes, episodeFields)};
}

async function readHtml(response) {
    const decoder = new TextDecoder();
    let html = '', size = 0;
    for await (const chunk of response.body) {
        size += chunk.byteLength;
        if (size > maxHtmlBytes) throw new Error('Listing too large');
        html += decoder.decode(chunk, {stream:true});
    }
    return html + decoder.decode();
}

function reject(status) {
    return new Response(null, {status, headers:{'Cache-Control':'no-store'}});
}

function privateResult(response) {
    return new Response(response.body, {
        headers:{'Content-Type':'application/json', 'Cache-Control':'private, no-store'},
    });
}

export default {
    async fetch(request, env, ctx) {
        const url = new URL(request.url);
        if (!env.CATALOGUE_TOKEN || request.headers.get('Authorization') !== 'Bearer ' + env.CATALOGUE_TOKEN ||
            request.method !== 'POST' || url.pathname !== '/v1/catalogue' || url.search) return reject(404);
        if (!request.headers.get('Content-Type')?.startsWith('application/json') ||
            Number(request.headers.get('Content-Length')) > 8192) return reject(400);
        const route = requestPage(await request.json().catch(() => null));
        if (!route) return reject(400);
        try {
            // Cache only the projected public data. Never forward visitor cookies or authorization.
            const key = new Request(url.origin + '/cache/v1' + route.path);
            const cache = globalThis.caches?.default;
            const cached = await cache?.match(key).catch(() => undefined);
            if (cached) return privateResult(cached);
            const response = await fetch(origin + route.path, {
                redirect:'manual', signal:AbortSignal.timeout(6500),
                headers:{Accept:'text/html', 'User-Agent':'Lazyus-Catalogue/1.0 (+https://lazyus.vercel.app/)'},
            });
            if (response.headers.get('cf-mitigated') === 'challenge' || response.status === 429) {
                return reject(503);
            }
            if (response.status === 404 || response.status === 410) return reject(410);
            if (!response.ok || !response.headers.get('content-type')?.includes('text/html')) return reject(502);
            const data = catalogueData(await readHtml(response), route);
            const result = Response.json(data, {headers:{'Cache-Control':'public, max-age=120'}});
            if (cache) ctx.waitUntil(cache.put(key, result.clone()).catch(() => {}));
            return privateResult(result);
        } catch {
            return reject(502);
        }
    },
};
