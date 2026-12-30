import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {Miniflare, convertV4MiniflareOptions, Response as WorkerResponse} from 'miniflare';
import {destination} from '../src/index.mjs';

const host = 'https://catalogue.test';
const path = (source, url) => '/catalogue/' + source + '/title?' + new URLSearchParams({url});
const make = (p, options) => new Request(host + p, options);

test('every browse entry resolves to a fixed HTTPS catalogue origin', () => {
  const snapshot = JSON.parse(fs.readFileSync(new URL('../snapshot.json', import.meta.url)));
  assert.equal(Object.keys(snapshot).length, 6);
  for (const [source, sections] of Object.entries(snapshot)) {
    for (const item of Object.values(sections).flat()) {
      const target = destination(make(path(source, item.url)));
      assert.ok(target, item.url);
      const expected = new URL(item.url);
      if (expected.hostname === 'mywecima1.homes') expected.hostname = 'mywecima1.boats';
      assert.equal(new URL(target.url).href, expected.href);
      assert.equal(target.ttl, 0);
    }
  }
});

test('Wecima migrates only the published video ID to the current catalogue', () => {
  const groups = JSON.parse(fs.readFileSync(new URL('../../../api/wecima_hosts.json', import.meta.url)));
  for (const [current, ...aliases] of groups) for (const old of [current, ...aliases]) {
    const url = 'https://' + old + '/watch.php?vid=0f54d6fe1';
    for (const [action, page] of [['title','watch'], ['watch','play'], ['downloads','downloads']]) {
      const target = destination(make('/catalogue/wecima/' + action + '?' + new URLSearchParams({url})));
      assert.equal(target.url, 'https://' + current + '/' + page + '.php?vid=0f54d6fe1');
    }
    for (const bad of [url + '&vid=1', url + '#redirect', url.replace(old, old + '.example'), url.replace('watch.php','play.php')]) {
      assert.equal(destination(make(path('wecima', bad))), undefined);
    }
  }
});

test('only public listings and title documents are accepted', () => {
  for (const p of ['/api/health', '/api/proxy-stream', '/catalogue/akwam/search?q=', '/catalogue/__proto__/home',
    '/catalogue/akwam/movies?x=1','/catalogue/akwam/search?q=one&q=two',
    '/catalogue/akwam/search?q=abc&type=bad', '/catalogue/akwam/search?q=https%3A%2F%2Fother.example',
    '/catalogue/akwam/title?other=x', ...[
      'https://other.example/movie/12', 'https://akwam.ss.other.example/movie/12',
      'https://akwam.ss@other.example/movie/12', 'http://akwam.ss/movie/12',
      'https://akwam.ss/download/12', 'https://akwam.ss/watch/12', 'https://akwam.ss/movie/12?media=1',
      'https://akwam.ss/movie/12/%2F%2Fother.example', 'https://akwam.ss/movie/12/file.mp4',
    ].map(u => path('akwam', u)), path('royaldrama','https://w13.royal-drama.com/watch.php?vid=a&b=2'),
    path('egydead', 'https://egydead.ca/titles/12/a%2Fb'), path('sahid4u','https://shahid4u.fans/admin')
  ]) assert.equal(destination(make(p)), undefined, p);
  for (const options of [{method:'POST'}, {headers:{Range:'bytes=0-4'}}, {headers:{'Sec-Fetch-Site':'cross-site'}}]) {
    assert.equal(destination(make('/catalogue/akwam/movies',options)), undefined);
  }
});

test('Worker never forwards credentials, redirects, media or challenge data', async t => {
  let count = 0, kind = 'html';
  const seen = [];
  const mf = new Miniflare(convertV4MiniflareOptions({cf:false,
    modules:true,
    script:fs.readFileSync('.cloudflare/output/v1/workers/default/bundle/index.js', 'utf8'),
    compatibilityDate:'2026-03-01',
    outboundService: async request => {
      count++;
      seen.push({url:request.url, cookie:request.headers.get('Cookie'), auth:request.headers.get('Authorization')});
      const opts = {headers:{'Content-Type':'text/html; charset=utf-8','Set-Cookie':'fixture=x'}};
      if (kind === 'media') opts.headers['Content-Type'] = 'video/mp4';
      if (kind === 'challenge') opts.headers['cf-mitigated'] = 'challenge';
      if (kind === 'redirect') {
        opts.status = 302;
        opts.headers.Location = 'https://example.org/elsewhere';
      }
      if (kind === 'removed') opts.status = 410;
      if (kind === 'large') return new WorkerResponse('X'.repeat(4*1024*1024+1), opts);
      if (kind === 'egydead') {
        const title = {id:44,name:'Fixture',model_type:'title',privateField:'no',videos:[]};
        return new WorkerResponse('<script>window.bootstrapData = ' +
          JSON.stringify({loaders:{titlePage:{title}},other:'private'}) + ';</script>',opts);
      }
      return new WorkerResponse('<h1>Public title</h1><script>secret()</script><input name="token"><base href="https://other.example/">',opts);
    }
  }));
  t.after(() => mf.dispose());
  const endpoint = host + path('akwam','https://akwam.ss/movie/42/sample');
  const ok = await mf.dispatchFetch(endpoint, {headers:{Cookie:'private',Authorization:'private'}});
  assert.equal(ok.status, 200);
  assert.equal(ok.headers.get('Set-Cookie'),null);
  assert.equal(ok.headers.get('Cache-Control'),'private, no-store');
  assert.equal((await ok.json()).page.html, '<h1>Public title</h1>');
  assert.deepEqual(seen[0], {url:'https://akwam.ss/movie/42/sample',cookie:null,auth:null});
  for (const [key, expected] of [['media',503], ['redirect',503], ['challenge',503], ['removed',410], ['large',503]]) {
    kind = key;
    const response = await mf.dispatchFetch(endpoint);
    assert.equal(response.status, expected, key);
    assert.equal((await response.text()).length, 0);
  }
  assert.equal(count,6);
  assert.equal((await mf.dispatchFetch(host + '/api/proxy-stream')).status,404);
  assert.equal(count,6);
  kind = 'egydead';
  const feed = await mf.dispatchFetch(host + path('egydead','https://egydead.ca/titles/44/fixture'));
  assert.equal(feed.status,200);
  const data = (await feed.json()).page;
  assert.equal(data.title.name,'Fixture');
  assert.ok(!JSON.stringify(data).includes('private'));
  assert.equal((await mf.dispatchFetch(host + path('egydead','https://egydead.ca/titles/45/fixture'))).status,503);
});

test('only an identical public title can follow the publisher redirect', async t => {
  const {catalogueRedirect} = await import('../src/listing.mjs');
  const source = 'https://faselhd.online/فيلم-fixture/';
  const mirror = 'https://vd2734.fasel4hdx.space';
  const target = mirror + new URL(source).pathname;
  assert.equal(catalogueRedirect(source, target), target);
  for (const bad of ['https://other.example', mirror + '/unrelated', target + '?token=x',
    mirror.replace('vd2734','other') + new URL(source).pathname, target.replace('https','http'),
    target.replace('vd2734', 'other@vd2734'), target.replace('.space/', '.space.example/')]) {
    assert.equal(catalogueRedirect(source, bad), null);
  }
  const episode = 'https://akwam.ss/episode/234/example/الحلقة-2';
  assert.ok(destination(make(path('akwam', episode))));
  const visits = [];
  let locked = true;
  const worker = new Miniflare(convertV4MiniflareOptions({cf:false,
    modules:true, script:fs.readFileSync('.cloudflare/output/v1/workers/default/bundle/index.js','utf8'),
    compatibilityDate:'2026-03-01',
    outboundService: async request => {
      visits.push(request.url);
      const fixture = text => new WorkerResponse(text, {headers:{'Content-Type':'text/html', 'Set-Cookie':'mock=active; Path=/'}});
      if (request.url === new URL(source).href) return new WorkerResponse('', {status:302,headers:{Location:target}});
      if (request.url === target) return fixture('<meta name="csrf-token" content="session-only">' +
          '<div data-watch-player data-player-locked="' + locked + '">' +
          '<button class="cinema-server" data-embed="2"></button>' +
          '<button disabled class="cinema-server" data-embed="3"></button></div>');
      if (request.url === mirror + '/ajax/embed' && request.method === 'POST' &&
          request.headers.get('X-CSRF-Token') === 'session-only' &&
          request.headers.get('Cookie') === 'mock=active' && (await request.text()) === 'id=2') {
        return fixture('<iframe src="https://player.example/movie"></iframe>');
      }
      return new WorkerResponse('unexpected', {status:403});
    },
  }));
  t.after(() => worker.dispose());
  const endpoint = host + path('faselhd', source);
  const first = await worker.dispatchFetch(endpoint);
  assert.equal(first.status,200);
  assert.deepEqual((await first.json()).page.players, []);
  assert.equal(visits.length,2);
  locked = false;
  const second = await worker.dispatchFetch(endpoint);
  assert.equal(second.status,200);
  const {page} = await second.json();
  assert.ok(!page.html.includes('session-only'));
  assert.deepEqual(page.players,['https://player.example/movie']);
  assert.equal(visits.length,5);
});

test('quality selection returns only HTTPS publisher URLs and never fetches a video', async t => {
  const visits = [];
  const mf = new Miniflare(convertV4MiniflareOptions({cf:false, modules:true,
    script:fs.readFileSync('.cloudflare/output/v1/workers/default/bundle/index.js','utf8'),
    compatibilityDate:'2026-03-01',
    outboundService: async request => {
      visits.push(request.url);
      return new WorkerResponse('<video>' +
        '<source size="720" src="https://s1.downet.net/a.mp4?part=one&amp;quality=std">' +
        '<source src="https://s2.dl365s.com/b-1080p.mp4">' +
        '<source src="http://s1.downet.net/b.mp4">' +
        '<source src="https://downet.net.example.org/a.mp4">' +
        '<source src="https://other.example.org/a.mp4">' +
        '<source src="https://guest@s1.downet.net/a.mp4">' +
        '</video><a href="https://s1.downet.net/noplay.mp4">Not a source</a>', {headers:{'Content-Type':'text/html'}});
    }
  }));
  t.after(() => mf.dispose());
  const watch = 'https://akwam.ss/watch/12/8888/fixture';
  const endpoint = (url) => host + '/catalogue/akwam/edition?' + new URLSearchParams({url});
  for (const bad of ['https://other.example/watch/12/8888/fixture','https://s1.downet.net/a.mp4',
    'https://akwam.ss/watch/12/8888/movie.mp4', 'https://akwam.ss/watch/12/8888/?id=1']) {
    assert.equal((await mf.dispatchFetch(endpoint(bad))).status,404);
  }
  const response = await mf.dispatchFetch(endpoint(watch));
  assert.equal(response.status,200);
  assert.equal(response.headers.get('Cache-Control'),'private, no-store');
  assert.deepEqual((await response.json()).page.files,[
    {url:'https://s1.downet.net/a.mp4?part=one&quality=std',quality:'720p'},
    {url:'https://s2.dl365s.com/b-1080p.mp4',quality:'1080p'},
  ]);
  assert.deepEqual(visits,[watch]);
  const second = watch.replace('/watch/', '/download/');
  const file = await mf.dispatchFetch(endpoint(second));
  assert.equal(file.status,200);
  assert.equal((await file.json()).page.files.length,2);
  assert.deepEqual(visits,[watch,second]);
});

test('public playback metadata is restricted to the exact player and title routes', async t => {
  const calls = [];
  const mf = new Miniflare(convertV4MiniflareOptions({cf:false, modules:true,
    script:fs.readFileSync('.cloudflare/output/v1/workers/default/bundle/index.js', 'utf8'),
    compatibilityDate:'2026-03-01',
    outboundService: async request => {
      calls.push(request.url);
      assert.equal(request.method, 'GET');
      assert.equal(request.headers.get('Range'), null);
      assert.equal(request.headers.get('Cookie'), null);
      assert.equal(request.headers.get('Authorization'), null);
      const html = request.url.includes('downloads.php') ?
        '<ul class="downloadlist"><li><a href="https://mirror.example/public">Host</a></li></ul><script>private()</script>' :
        '<script>const ad="https://s1.egybestvid.com/ignored.m3u8";</script>' +
        '<script>p.setup({sources:[{file:"https://s1.egybestvid.com.evil.example/file.m3u8"}]})</script>' +
        '<script>p.setup({sources: [{file: "https://s1.egybestvid.com/public/master.m3u8?a=1&b=two"}]});</script>';
      return new WorkerResponse(html, {headers:{'Content-Type':'text/html; charset=utf-8'}});
    }
  }));
  t.after(() => mf.dispose());
  const route = (source, action, url) => host + '/catalogue/' + source + '/' + action + '?' + new URLSearchParams({url});
  const player = 'https://egybestvid.com/embed-abc_12.html';
  const edition = url => route('egydead','edition',url);
  for (const bad of [player + '?url=bogus', player.replace('https:', 'http:'), player + '#fixture',
    player.replace('.com/', '.com.example/'), player.replace('embed-', 'embed-a/'), player.replace('embed-', 'embed-%2F'),
    'https://s1.egybestvid.com/a.m3u8', 'https://user@egybestvid.com/embed-1.html', 'https://akwam.ss/watch/12/88']) {
    assert.equal((await mf.dispatchFetch(edition(bad))).status, 404);
  }
  assert.equal((await mf.dispatchFetch(edition(player), {headers:{Range:'bytes=0-1'}})).status, 404);
  assert.equal((await mf.dispatchFetch(route('sahid4u','downloads','https://shahid4u.fans/فيلم-اختبار/'))).status,404);
  assert.equal((await mf.dispatchFetch(route('wecima','downloads','https://mywecima1.homes/downloads.php?vid=a'))).status,404);
  assert.equal(calls.length,0);
  const result = await mf.dispatchFetch(edition(player));
  assert.equal(result.status,200);
  assert.equal(result.headers.get('Cache-Control'),'private, no-store');
  assert.deepEqual((await result.json()).page.files,[{url:'https://s1.egybestvid.com/public/master.m3u8?a=1&b=two',quality:''}]);
  for (const [provider, name] of [['wecima','mywecima1.homes'],['royaldrama','w13.royal-drama.com']]) {
    const title = 'https://' + name + '/watch.php?vid=abc';
    const files = await mf.dispatchFetch(route(provider,'downloads',title));
    assert.equal(files.status,200);
    const data = (await files.json()).page;
    assert.ok(data.html.includes('https://mirror.example/public'));
    assert.ok(!data.html.includes('private()'));
  }
  assert.deepEqual(calls,[player, 'https://mywecima1.boats/downloads.php?vid=abc',
    'https://w13.royal-drama.com/downloads.php?vid=abc']);
});

test('FaselHD probes exact public embeds, skips hard failures and retains unconfirmed choices', async t => {
  const players = [
    'https://vidara.to/e/aaaaaaaaaaaa', 'https://uqload.is/e/bbbbbbbbbbbb',
    'https://lulustream.com/e/cccccccccccc', 'https://mxdrop.sx/e/dddddddddddd',
    'https://dood.yt/e/eeeeeeeeeeee', 'https://vidara.to.example.org/e/ffffffffffff'
  ];
  const visits = [], resolved = [];
  const html = (body, status=200, headers={}) => new WorkerResponse(body, {
    status, headers:{'Content-Type':'text/html', ...headers}
  });
  const mf = new Miniflare(convertV4MiniflareOptions({cf:false, modules:true,
    script:fs.readFileSync('.cloudflare/output/v1/workers/default/bundle/index.js','utf8'),
    compatibilityDate:'2026-03-01',
    outboundService:async request => {
      const u = new URL(request.url);
      if (u.hostname === 'faselhd.online' && u.pathname === '/ajax/embed') {
        const id = Number(new URLSearchParams(await request.text()).get('id'));
        resolved.push(id);
        return html('<iframe src="' + players[id] + '"></iframe>');
      }
      if (u.hostname === 'faselhd.online') {
        if (u.pathname.includes('inline')) return html('<div data-watch-player data-player-locked="false">' +
          '<iframe src="' + players[0] + '"></iframe><button class="cinema-server" data-embed="0"></button>' +
          '<button data-embed="' + players[1] + '"></button><button disabled data-embed="' + players[2] + '"></button></div>');
        return html('<div data-watch-player data-player-locked="false">' +
          players.map((_,i) => '<button class="cinema-server" data-embed="' + i + '"></button>').join('') +
          '<button class="cinema-server" data-embed="6"></button></div>', 200, {'Set-Cookie':'session=private'});
      }
      visits.push({url:request.url,method:request.method,cookie:request.headers.get('Cookie'),
        auth:request.headers.get('Authorization'),range:request.headers.get('Range'),referer:request.headers.get('Referer')});
      switch (players.indexOf(request.url)) {
        case 0: return html('',404);
        case 1: return html('<h1>File not found</h1>');
        case 2: return html('',302,{Location:'https://unrelated.example/file.mp4'});
        case 3: return html('',410);
        case 4: return html('Temporary challenge',404,{'cf-mitigated':'challenge'});
        default: return html('unexpected',500);
      }
    }
  }));
  t.after(() => mf.dispose());
  const response = await mf.dispatchFetch(host + path('faselhd','https://faselhd.online/مسلسل-test-1/'));
  assert.equal(response.status,200);
  const {page} = await response.json();
  assert.deepEqual(page.players,[players[2],players[4],players[5]]);
  assert.deepEqual(page.removedPlayers.sort(),[players[0],players[1],players[3]].sort());
  assert.deepEqual(resolved.sort(), [0,1,2,3,4,5]);
  assert.deepEqual(visits.map(v => v.url).sort(),players.slice(0,5).sort());
  for (const {url, ...headers} of visits) {
    assert.deepEqual(headers,{method:'GET',cookie:null,auth:null,range:null,referer:null});
  }
  visits.length = 0;
  const inline = await mf.dispatchFetch(host + path('faselhd','https://faselhd.online/مسلسل-inline/'));
  assert.deepEqual((await inline.json()).page.removedPlayers.sort(),players.slice(0,2).sort());
  assert.deepEqual(visits.map(v => v.url).sort(),players.slice(0,2).sort());
});

test('Wecima checks public players on its title and watch pages', async t => {
  const missing = [
    ['https://vidaraa.cc/e/aaaaaaaaaaaa', 404, ''],
    ['https://uqload.is/embed-bbbbbbbbbbbb.html', 200, '<h1>File was deleted</h1>'],
    ['https://dhtpre.com/e/cccccccccccc', 200, '<title>404 Not Found</title>'],
  ];
  const uncertain = [
    ['https://rubyvidhub.com/e/dddddddddddd', 200, '<title>Player</title>'],
    ['https://dsvplay.com/e/eeeeeeeeeeee', 302, '', {Location:'https://other.example/elsewhere'}],
    ['https://hglink.to/e/ffffffffffff', 404, '', {'cf-mitigated':'challenge'}],
  ];
  const checked = [...missing, ...uncertain];
  const other = ['https://vidaraa.cc.example/e/aaaaaaaaaaaa',
    'https://rubyvidhub.com/e/dddddddddddd?secret=fixture', 'https://rubyvidhub.com/e/stream.mp4',
    'https://luluvid.com/e/disabled1234'];
  const visits = [];
  const mf = new Miniflare(convertV4MiniflareOptions({cf:false, modules:true,
    script:fs.readFileSync('.cloudflare/output/v1/workers/default/bundle/index.js','utf8'),
    compatibilityDate:'2026-03-01',
    outboundService: request => {
      const url = new URL(request.url);
      const headers = {'Content-Type':'text/html'};
      if (url.hostname === 'mywecima1.boats') {
        const embeds = [...other.slice(0,-1), missing[0][0], ...checked.map(([href]) => href)]
          .map(href => '<button data-embed="' + href.replace(/^https:/,'') + '"></button>').join('');
        return new WorkerResponse('<div class="list_servers"><button disabled data-embed="' +
          other.at(-1) + '"></button>' + embeds + '</div>',
        {headers:{...headers, 'Set-Cookie':'fixture=private'}});
      }
      visits.push(request.url);
      const entry = checked.find(([href]) => href === request.url);
      if (!entry) return new WorkerResponse(null, {status:500});
      assert.equal(request.method, 'GET');
      for (const name of ['Cookie','Authorization','Range','Referer']) assert.equal(request.headers.get(name),null);
      return new WorkerResponse(entry[2], {status:entry[1], headers:{...headers, ...entry[3]}});
    }
  }));
  t.after(() => mf.dispose());
  for (const action of ['title', 'watch']) {
    visits.length = 0;
    const response = await mf.dispatchFetch(host + '/catalogue/wecima/' + action + '?' +
      new URLSearchParams({url:'https://mywecima1.boats/watch.php?vid=fixture'}), {headers:{Cookie:'viewer=private'}});
    assert.equal(response.status,200);
    const {page} = await response.json();
    assert.deepEqual(page.removedPlayers.sort(),missing.map(([href]) => href).sort());
    assert.deepEqual(visits.sort(),checked.map(([href]) => href).sort());
  }
});
