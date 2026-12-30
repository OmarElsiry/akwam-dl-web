import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

const source = readFileSync(new URL('../../../search-titles.js', import.meta.url), 'utf8');
const titles = runInNewContext(source + '\nSearchTitles', {URL});
const hit = (name, type, year = '', source = 'akwam') =>
    ({name, type, year, source, url:'https://akwam.ss/' + type + '/1/' + encodeURIComponent(name)});
const group = (...items) => [...titles.group(items, 'Cat').values()];

test('one film across year labels, punctuation and languages keeps distinct source choices', () => {
    const hits = [hit('The Cat in the Hat','movie',2026),
        hit('مشاهدة فيلم The Cat in the Hat ٢٠٢٦ مترجم','movie','','sahid4u'),
        hit('فيلم The Cat in the Hat 2026 مترجم HD','movie','','wecima'),
        hit('فيلم قطقوط أبو زعبوط The Cat in the Hat 2026 مدبلج','movie','','wecima')];
    for (const order of [hits,[...hits].reverse()]) {
        const rows = group(...order);
        assert.equal(rows.length,1);
        assert.equal(rows[0].title,'The Cat in the Hat');
        assert.equal(rows[0].providers.size,3);
        assert.equal(rows[0].group.length,4);
        assert.equal(titles.parsed(hits[3]).lang, 'dubbed');
    }
    assert.equal(group(hit('Cat: The Return','movie'),hit('Cat – The Return','movie',2025)).length,1);
});

test('remakes, numbered sequels and series with the same name stay separate', () => {
    const rows = group(hit('Cat','movie',1984),hit('Cat','movie',2024),hit('Cat','movie'),
        hit('Cat 2','movie',2024),hit('Cat','series',2024),hit('Cat','series',1984));
    assert.equal(rows.length,6);
    assert.equal(group(hit('Cat','movie',2024),hit('Cat','movie',2024,'wecima')).length,1);
    assert.equal(titles.parsed(hit('Blade Runner 2049','movie',2017)).name,'Blade Runner 2049');
    assert.equal(titles.parsed(hit('The 100 الموسم الأول','series')).name,'The 100');
    assert.equal(titles.parsed(hit('24 الحلقة 2','episode')).name,'24');
});

test('Arabic seasons, bilingual episode labels and later broadcast years share a series', () => {
    const results = group(hit('مسلسل Cat','series',2019,'egydead'),
        hit('مشاهدة مسلسل Cat الموسم الأول الحلقة ۱ مترجمة','episode',2019,'sahid4u'),
        hit('Cat S02E07','episode',2021),hit('Cat Season 2 Episode 7','episode',2021,'wecima'),
        hit('مسلسل Cat الجزء الثاني عشر الحلقة ٠٣','episode',2026,'royaldrama'));
    assert.equal(results.length,1);
    assert.deepEqual([...results[0].seasons],[1,2,12]);
    assert.equal(results[0].year,'2019');
    assert.equal(titles.parsed(results[0].group.at(-1)).episode,3);
    assert.equal(titles.numbers('Example S00E01').season,0);
    assert.equal(titles.titleQuery('Cat S02E07'),'Cat');
    assert.equal(titles.titleQuery('The Godfather Part 2'),'The Godfather Part 2');
});

test('numeric season shorthand must have corroborating catalogue data', () => {
    const base = hit('House of the Dragon','series',2022,'egydead');
    const ep = hit('مسلسل House of the Dragon 2 مترجمة الحلقة 8 الثامنة HD','episode','','royaldrama');
    assert.equal(group(base,ep).length,2);
    const actual = group(base,ep,hit('مسلسل House of the Dragon الموسم الثاني','series',2024));
    assert.equal(actual.length,1);
    assert.equal(actual[0].seasonByItem.get(ep),2);
    const repeated = group(hit('مسلسل My Show 3 الموسم الثالث','series','','wecima'),
        hit('مسلسل My Show 5 الموسم الثالث الحلقة 5','episode','','wecima'));
    assert.equal(repeated.length,1);
    assert.equal(repeated[0].title,'My Show');
});

test('a shortened Shahid4u index title and a live episode refer to the same chapter', () => {
    const url = 'https://shahid4u.fans/مشاهدة-مسلسل-dexter-resurrection-الموسم-الثاني-الحلقة-8/';
    const cached = {type:'series', name:'Dexter: Resurrection', year:2026, source:'sahid4u', url};
    const live = {...cached, type:'episode', url:encodeURI(url), name:'مسلسل Dexter: Resurrection الموسم الثاني الحلقة ٨ مترجمة'};
    const sibling = {...live, url:url.replace('-8/','-7/'), name:'مسلسل Dexter: Resurrection الموسم الثاني الحلقة ٧ مترجمة'};
    assert.equal(titles.address(cached),titles.address(live));
    assert.equal(titles.parsed(cached).season,2);
    assert.equal(titles.parsed(cached).episode,8);
    assert.ok(titles.moreSpecific(cached,live));
    assert.ok(!titles.moreSpecific(live,cached));
    const actual = group(cached,sibling,hit(cached.name,'series',2025,'egydead'));
    assert.equal(actual.length,1);
    assert.equal(actual[0].year,'2025');
    assert.equal(actual[0].seasonByItem.get(cached),2);
    assert.equal(titles.parsed({...cached, url:'https://shahid4u.fans/bad-%E0%A4'}).season,null);
});

test('a first-season slug matches the bare show without confusing sequels or episode numbers', () => {
    const series = {...hit('Dexter: Resurrection','series',2025), url:'https://akwam.ss/series/4994/dexter-resurrection-1'};
    const both = group(series, hit('Dexter: Resurrection الموسم الثاني','series',2026));
    assert.equal(both.length, 1);
    assert.deepEqual([...both[0].seasons], [1,2]);
    assert.equal(both[0].year, '2025');
    assert.equal(titles.parsed({...series, name:'Dexter: Resurrection 1'}).season, null);
    assert.equal(titles.parsed({...series, url:'https://akwam.ss/series/10/something-else-1'}).season, null);
    assert.equal(titles.parsed({...series, type:'episode'}).season, null);
    assert.equal(titles.parsed({...series, name:'Dexter: Resurrection S03'}).season, 3);
});
