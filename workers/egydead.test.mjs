import assert from 'node:assert/strict';
import test from 'node:test';
import worker from './egydead.mjs';

const env = {CATALOGUE_TOKEN:'fixture'};
const endpoint = 'https://catalogue.example/v1/catalogue';
const series = {name:'Example', id:42, model_type:'title', is_series:true};
const episode = {id:7, title_id:42, season_number:1, episode_number:3};
const video = {title_id:42, episode_id:7, approved:true, category:'full', src:'https://player.example/7'};

function get(path, authorization = 'Bearer fixture', extra = {}) {
    const request = new Request(endpoint, {
        method:'POST', headers:{authorization, 'Content-Type':'application/json', cookie:'private'},
        body:JSON.stringify({path, ...extra}),
    });
    return worker.fetch(request, env, {waitUntil() {}});
}

function listing(loaders) {
    const json = JSON.stringify({loaders, session:{name:'private'}});
    return new Response('<script>window.bootstrapData = ' + json + ';</script>', {
        headers:{'content-type':'text/html', 'set-cookie':'private'},
    });
}

test('requires authorization and only reads catalogue routes', async t => {
    const fetch = t.mock.method(globalThis, 'fetch', () => { throw Error('Unexpected upstream call'); });
    assert.equal((await get('/search/Example', '')).status, 404);
    assert.equal((await get('/search/Example', 'Bearer invalid')).status, 404);
    for (const path of [
        'https://other.example/', '/search/%2e%2e', '/login', '/titles/42/../example', '%2F', '/?q=anything',
        '/titles/42/%2Fother', '/titles/42/example?token=1', '/titles/42/example/episode/7',
        '/titles/42/example/season/1/episode/2/other', '/search/%00', '/search/%ZZ',
    ]) assert.equal((await get(path)).status, 400, path);
    assert.equal((await get('/search/Test', undefined, {url:'https://other.example'})).status, 400);
    assert.equal(fetch.mock.callCount(), 0);
});

test('the homepage exposes only title metadata for the three discovery sections', async t => {
    const title = {...series, runtime:60, backdrop:'https://image.tmdb.org/t/p/w1280/test.jpg'};
    const record = {...title, primary_video:video, user:'private', videos:[video],
        quality:'HDTS', badges:[{label:'CAM', private:'secret'}]};
    const section = slug => ({slug, private:true, content:{data:[record, {model_type:'person'}]}});
    const fetch = t.mock.method(globalThis, 'fetch', url => {
        assert.equal(url, 'https://egydead.ca/');
        return listing({channelPage:{channel:{content:{data:[
            section('trending'), section('Movies'), section('series'), section('other'),
        ]}}}});
    });
    assert.equal((await get('/', '')).status, 404);
    const result = await get('/');
    assert.equal(result.status, 200);
    assert.deepEqual((await result.json()).channel.content.data, ['trending','Movies','series']
        .map(slug => ({slug, content:{data:[{...title, badges:['HDTS','CAM']}]}})));
    assert.equal(fetch.mock.callCount(), 1);
    fetch.mock.mockImplementation(() => listing({channelPage:{channel:{content:{data:[]}}}}));
    assert.equal((await get('/')).status, 502);
});

test('projects only public search metadata and authenticates even on cache hits', async t => {
    const data = new Map();
    const original = globalThis.caches;
    t.after(() => {
        if (original === undefined) delete globalThis.caches;
        else globalThis.caches = original;
    });
    globalThis.caches = {default:{
        async match(key) { return data.get(key.url)?.clone(); },
        async put(key, response) { data.set(key.url, response); },
    }};
    const fetch = t.mock.method(globalThis, 'fetch', (url, init) => {
        assert.equal(url, 'https://egydead.ca/search/' + encodeURIComponent('فيلم & Film'));
        assert.equal(init.redirect, 'manual');
        assert.equal(new Headers(init.headers).has('authorization'), false);
        assert.equal(new Headers(init.headers).has('cookie'), false);
        return listing({searchPage:{results:[{...series, user:'private'}, {model_type:'person'}]}});
    });
    const path = '/search/' + encodeURIComponent('فيلم & Film');
    for (let i = 0; i < 2; i++) {
        const res = await get(path);
        assert.equal(res.status, 200);
        assert.equal(res.headers.has('set-cookie'), false);
        assert.equal(res.headers.get('cache-control'), 'private, no-store');
        assert.deepEqual(await res.json(), {results:[series]});
    }
    assert.equal((await get(path, 'Bearer invalid')).status, 404);
    assert.equal(fetch.mock.callCount(), 1);
});

test('checks title, season, episode and media identity', async t => {
    const videos = [
        video, {...video, approved:false}, {...video, category:'trailer'},
        {...video, episode_id:55}, {...video, title_id:33}, {...video, src:'javascript:fake()'},
    ];
    t.mock.method(globalThis, 'fetch', () => listing({
        titlePage:{title:{...series, videos}, seasons:{data:[{number:1}], total:9, next_page:2}},
        seasonPage:{title:series, season:{title_id:42, number:1, episodes_count:34},
            episodes:{next_page:2, data:[{...episode, extra:'private'}]}},
        episodePage:{title:series, episode:{...episode, videos}},
    }));
    const title = '/titles/42/example';
    const season = title + '/season/1';
    const result = await (await get(title)).json();
    assert.deepEqual(result.title.videos, []);
    assert.deepEqual(result.seasons, {data:[{number:1}], total:9, next_page:2});
    const page = await (await get(season)).json();
    assert.deepEqual(page.episodes, {data:[episode], next_page:2});
    assert.equal(page.season.episodes_count, 34);
    const watch = await (await get(season + '/episode/3')).json();
    assert.deepEqual(watch.episode.videos, [video]);
    for (const url of ['/titles/41/example', title + '/season/2', season + '/episode/4']) {
        assert.equal((await get(url)).status, 502);
    }
});

test('reports challenges, missing pages and malformed replies without returning upstream content', async t => {
    const fetch = t.mock.method(globalThis, 'fetch');
    for (const [reply, expected] of [
        [new Response('private', {status:403, headers:{'cf-mitigated':'challenge'}}), 503],
        [new Response('private', {status:429}), 503],
        [new Response('private', {status:404}), 410],
        [Response.redirect('https://other.example/'), 502],
        [listing({searchPage:{}}), 502],
        [new Response('<script>window.bootstrapData = broken;</script>', {headers:{'content-type':'text/html'}}), 502],
    ]) {
        fetch.mock.mockImplementationOnce(() => reply);
        const res = await get('/search/Example');
        assert.equal(res.status, expected);
        assert.equal(await res.text(), '');
    }
    assert.equal(fetch.mock.callCount(), 6);
});
