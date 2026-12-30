// This Worker reads public catalogue documents only. Players, posters and files
// belong to the publisher. No request, credential or Range header is relayed.
import { catalogueRedirect, editions, egyBestFiles, inertListing, readPage } from './listing.mjs';
import { catalogueData, requestPage } from './egydead.mjs';
import wecimaHosts from '../../../api/wecima_hosts.json' with {type:'json'};

const currentWecima = new Map(wecimaHosts.flatMap(hosts => hosts.map(host => [host, hosts[0]])));

const sites = {
  akwam: 'https://akwam.ss',
  egydead: 'https://egydead.ca',
  sahid4u: 'https://shahid4u.fans',
  wecima: 'https://' + wecimaHosts[0][0],
  royaldrama: 'https://w13.royal-drama.com',
  faselhd: 'https://faselhd.online',
};
const listings = {
  akwam: { movies: '/movies', series: '/series', arabic: '/movies?section=29' },
  egydead: { home: '/' },
  wecima: { movies: '/movies.php', series: '/all-series.php', arabic: '/category.php?cat=arabic-movies' },
  royaldrama: { movies: '/movies.php', series: '/all-series1.php' },
  faselhd: { home: '/', trending: '/trends' },
  sahid4u: Object.fromEntries(Object.entries({
    movies: 'افلام-اجنبي', series: 'مسلسلات-اجنبي', arabic: 'افلام-عربي'
  }).map(([key, category]) => [key, '/category/' + encodeURIComponent(category).toLowerCase() + '/'])),
};
const searches = {
  akwam: (q, kind) => '/search?q=' + q + '&section=' + kind + '&page=1',
  egydead: q => '/search/' + q,
  sahid4u: q => '/filtering/?keywords=' + q,
  wecima: q => '/search.php?keywords=' + q,
  royaldrama: () => '/ajax-search.php',
  faselhd: q => '/search?q=' + q,
};
const maxPage = 4 * 1024 * 1024;

// Always build the upstream URL from a fixed origin and a validated catalogue
// identifier. Other provider pages, signed URLs, files and redirects are out of scope.
function titlePage(source, value, action) {
  if (!value || value.length > 2048 || /[\\\u0000-\u001f\u007f#]/.test(value)) return;
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.port || url.username || url.password) return;
  const path = decodeURIComponent(url.pathname);
  if (/[%\\?#\u0000-\u001f\u007f]/.test(path)) return;
  const base = sites[source];
  if (action === 'edition') {
    if (source === 'egydead' && url.origin === 'https://egybestvid.com' && !url.search &&
        /^\/embed-[A-Za-z0-9_-]{1,128}\.html$/.test(url.pathname)) return url.href;
    if (source !== 'akwam' || url.search || !/^(ak\.sv|akwam\.(ss|it|to))$/.test(url.hostname)) return;
    if (!/^\/(?:watch|download)\/\d{1,12}\/\d{1,12}(?:\/[\p{L}\p{N}\p{M}_+ -]{1,350}){0,3}\/?$/u.test(path)) return;
    return url.origin + url.pathname;
  }
  if ((action === 'watch' || action === 'downloads') && source !== 'wecima' && source !== 'royaldrama') return;
  if (source === 'wecima' || source === 'royaldrama') {
    // Old bookmarks use the same video ID. Rebuild on the current origin
    // without following publisher redirects to arbitrary destinations.
    if (source === 'wecima') {
      const current = currentWecima.get(url.hostname);
      if (!current) return;
      url.hostname = current;
    } else if (url.origin !== base) return;
    if (path !== '/watch.php' || !/^\?vid=[\w-]{1,64}$/.test(url.search)) return;
    if (action === 'downloads') return url.origin + '/downloads.php' + url.search;
    return url.origin + (action === 'watch' ? (source === 'wecima' ? '/play.php' : '/view.php') : path) + url.search;
  }
  if (url.search || action === 'watch') return;
  if (source === 'akwam') {
    if (!/^(ak\.sv|akwam\.(ss|it|to))$/.test(url.hostname)) return;
    if (!/^\/(movie|series|episode)\/[0-9]{1,12}(?:\/[\p{L}\p{N}\p{M}_+ -]{1,350}){0,2}\/?$/u.test(path)) return;
    return url.origin + url.pathname;
  }
  if (url.origin !== base) return;
  if (source === 'egydead') {
    const route = requestPage({path: url.pathname});
    return route && !['channel','search'].includes(route.kind) ? base + route.path : null;
  }
  if (source === 'sahid4u' && /^\/(series\/|مشاهدة-|فيلم-|مسلسل-|انمي-|حلقة-)[\p{L}\p{N}\p{M}_.+ -]{1,420}\/?$/u.test(path)) return base + url.pathname;
  if (source === 'faselhd' && /^\/(مسلسل|فيلم|انمي|أنمي|برنامج|حلقة)-[\p{L}\p{N}\p{M}_.+ -]{1,420}\/?$/u.test(path)) return base + url.pathname;
}

export function destination(request) {
  if (request.method !== 'GET' || request.headers.has('Range') || request.url.length > 4800) return;
  if (['cross-site', 'same-site'].includes(request.headers.get('Sec-Fetch-Site'))) return;
  const url = new URL(request.url);
  const match = /^\/catalogue\/([a-z0-9]+)\/([a-z]+)$/.exec(url.pathname);
  if (!match || !Object.hasOwn(sites, match[1])) return;
  const [, source, action] = match;
  const params = url.searchParams;
  if ([...params.keys()].some(k => params.getAll(k).length !== 1)) return;
  const base = sites[source];
  if (Object.hasOwn(listings[source], action) && !url.search) {
    return {source, url: base + listings[source][action], ttl: 900};
  }
  if (action === 'search' && [...params.keys()].every(k => k === 'q' || (k === 'type' && source === 'akwam'))) {
    const term = params.get('q')?.trim();
    const type = params.get('type') ?? 'movie';
    if (!term || term.length > 140 || !['movie', 'series'].includes(type) ||
        /[\\\u0000-\u001f\u007f]/.test(term) || term === '.' || term === '..' || /^https?:/i.test(term)) return;
    const target = base + searches[source](encodeURIComponent(term), type);
    return {source, url:target, ttl:0, ...(source === 'royaldrama' ? {form:new URLSearchParams({queryString:term})} : {})};
  }
  if (['title', 'watch', 'edition', 'downloads'].includes(action) && params.size === 1 && params.has('url')) {
    let target;
    try { target = titlePage(source, params.get('url'), action); } catch { return; }
    if (target) return {source, url:target, ttl:0, action};
  }
}

const no = status => new Response(null, {status, headers:{'Cache-Control':'no-store'}});
const headers = {
  'X-Content-Type-Options': 'nosniff',
  'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; sandbox",
  'Cross-Origin-Resource-Policy': 'same-origin',
  'Referrer-Policy': 'no-referrer',
};

export default {
  async fetch(request, env, ctx) {
    const target = destination(request);
    if (!target) return no(404);
    const cache = target.ttl && globalThis.caches?.default;
    try {
      if (cache) {
        const hit = await cache.match(request.url).catch(() => undefined);
        if (hit) return hit;
      }
      const options = {
        redirect: 'manual', signal: AbortSignal.timeout(target.action === 'edition' ? 12000 : 9000),
        headers: { Accept:'text/html', 'User-Agent':'Lazyus-Catalogue/1.0',
          ...(target.form ? {'X-Requested-With':'XMLHttpRequest'} : {}) },
        ...(target.form ? {method:'POST', body:target.form} : {}),
      };
      let pageUrl = target.url;
      let upstream = await fetch(pageUrl, options);
      if (target.source === 'faselhd' && [301,302,307,308].includes(upstream.status)) {
        const next = catalogueRedirect(pageUrl, upstream.headers.get('Location'));
        await upstream.body?.cancel();
        if (!next) return no(503);
        pageUrl = next;
        upstream = await fetch(pageUrl, options);
      }
      if ([404,410].includes(upstream.status)) return no(410);
      if (upstream.status !== 200 || upstream.headers.get('cf-mitigated') === 'challenge' ||
          !/^text\/html(?:;|$)/i.test(upstream.headers.get('Content-Type') || '') ||
          Number(upstream.headers.get('Content-Length')) > maxPage || upstream.headers.has('Content-Disposition')) {
        await upstream.body?.cancel();
        return no(503);
      }
      const html = await readPage(upstream, target.action === 'edition' ? 1024 * 1024 : maxPage);
      if (/<title[^>]*>\s*(Just a moment|Attention Required)|id=["']cf-error-details/i.test(html)) return no(503);
      let page;
      if (target.action === 'edition') {
        page = target.source === 'egydead' ? egyBestFiles(html) : await editions(html, pageUrl);
      } else if (target.source === 'egydead') {
        const route = requestPage({path:new URL(target.url).pathname});
        page = catalogueData(html, route);
      } else {
        page = await inertListing(html, target, pageUrl, upstream.headers);
      }
      const result = Response.json({page, updated:Math.floor(Date.now()/1000)}, {headers:{
        ...headers, 'Cache-Control':target.ttl ? 'public, max-age=120, s-maxage=' + target.ttl : 'private, no-store'
      }});
      if (cache) ctx.waitUntil(cache.put(request.url, result.clone()).catch(() => {}));
      return result;
    } catch {
      return no(503);
    }
  },
};
