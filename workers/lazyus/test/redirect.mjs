import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import legacy from '../src/legacy.mjs';

const old = 'https://previous.test';
const home = 'https://lazyus.pages.dev/';
const request = (path, method='GET') => legacy.fetch(new Request(old + path, {method}));

test('previous bookmarks preserve the complete query on the one fixed home address', async () => {
  for (const method of ['GET', 'HEAD']) {
    for (const path of ['/', '/index.html']) {
      for (const suffix of ['', '?q=أفلام%20%2B%20A%26B', '?view=today', '?item=abc-_', '?favs=one%2Btwo%3D', '?url=https://other.test/']) {
        const r = await request(path + suffix, method);
        assert.equal(r.status, 307);
        assert.equal(r.headers.get('Location'), new URL(home + suffix).href);
        assert.equal(r.headers.get('Referrer-Policy'), 'no-referrer');
        assert.match(r.headers.get('Cache-Control'), /no-store/);
      }
    }
  }
  for (const [path, method] of [['/', 'POST'], ['/api/download', 'GET'], ['//other.test/', 'GET']]) {
    const r = await request(path, method);
    assert.ok(r.status >= 400);
    assert.equal(r.headers.get('Location'), null);
  }
});

test('old libraries are read only on the opt-in transfer page', async () => {
  const a = await request('/?transfer=1');
  const b = await request('/?transfer=1');
  assert.equal(a.status, 200);
  const csp = a.headers.get('Content-Security-Policy');
  assert.notEqual(csp, b.headers.get('Content-Security-Policy'));
  assert.match(csp, /default-src 'none'/);
  const html = await a.text();
  assert.ok(html.includes('https://lazyus.pages.dev/#import='));
  assert.ok(html.includes('lazyusFavorites'));
  assert.equal(await (await request('/?transfer=1','HEAD')).text(), '');
});

test('only catalogue paths run the Pages Worker and the build excludes private files', () => {
  const root = new URL('../dist/', import.meta.url);
  assert.deepEqual(JSON.parse(fs.readFileSync(new URL('_routes.json', root))),
    {version:1, include:['/catalogue/*'], exclude:[]});
  const files = fs.readdirSync(root, {recursive:true});
  assert.ok(files.includes('_worker.js') && files.includes('_headers') && files.includes('404.html'));
  assert.ok(files.includes('artwork/tt15239678-background.jpg'));
  assert.equal(files.filter(name => /(^|\/)\.|\.py$|\.map$|\.env|^src\/|package.*json/.test(name)).length, 0);
  const entry = fs.readFileSync(new URL('index.html', root), 'utf8');
  assert.match(entry, /<title id="pageTitle">Lazyus/);
  assert.doesNotMatch(entry, /\.workers\.dev|\.vercel\.app/);
  for (const [,path] of entry.matchAll(/(?:src|href)="\/([^"?]+\.(?:js|css))\?v=[a-f0-9]{12}"/g)) {
    assert.ok(files.includes(path), path);
  }
});
