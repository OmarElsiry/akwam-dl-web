// The previous hostname remains a bookmark and a way to recover local saves.
// Already open tabs can finish requests using the same catalogue allowlist.
import catalogue from './index.mjs';

const home = 'https://lazyus.pages.dev/';
const headers = {
  'Cache-Control': 'private, no-store',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
};

// This page runs only at the old origin, where the browser saved the library.
// No library data is sent to this Worker or included in the HTTP redirect.
function transfer(method) {
  const nonce = crypto.randomUUID();
  const html = `<!doctype html>
<html lang="ar" dir="rtl">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lazyus · نقل المكتبة</title>
<style nonce="${nonce}">
  * { box-sizing:border-box }
  body { background:#090b10; color:#fafafa; display:grid; min-height:100svh; margin:0; padding:24px; place-items:center; font:17px/1.65 system-ui,sans-serif }
  main { max-width:28rem }
  strong { color:#ffb140; font-size:1.5rem }
  h1 { font-size:1.7rem; margin:12px 0 }
  p { color:#d8dbe3 }
  a,button { display:inline-block; color:#fff; font:inherit; padding:12px 16px; margin:5px 0; text-underline-offset:4px }
  button { background:#ffb140; color:#090b10; font-weight:700; border-radius:10px; border:0; cursor:pointer }
  [hidden] { display:none }
</style>
<main>
  <strong>Lazyus</strong>
  <h1>انقل مكتبتك للعنوان الجديد</h1>
  <p role="status">افتح الصفحة من المتصفح اللي حفظت عليه أفلامك وفعّل JavaScript.</p>
  <button hidden>نقل المكتبة</button>
  <a href="${home}">فتح الموقع الجديد</a>
</main>
<script nonce="${nonce}">
  const ar = /^ar\\b/i.test(navigator.language);
  const t = (en, arabic) => ar ? arabic : en;
  const status = document.querySelector('p');
  const button = document.querySelector('button');
  if (!ar) {
    document.documentElement.lang = 'en';
    document.documentElement.dir = 'ltr';
    document.title = 'Lazyus · Move your library';
    document.querySelector('h1').textContent = 'Move your library to the new address';
    document.querySelector('a').textContent = 'Open the new site';
    button.textContent = 'Move library';
  }
  try {
    const saved = JSON.parse(localStorage.getItem('lazyusFavorites') || '[]');
    const valid = saved.filter(f => f && f.name && f.url && f.type && f.source);
    if (!valid.length) {
      status.textContent = t('No saved titles in this browser. Try the device you used to save them.',
          'مفيش أعمال محفوظة في المتصفح ده. جرّب الجهاز اللي حفظت عليه الأفلام.');
    } else {
      status.textContent = t('Saved titles on this device · ', 'العناوين المحفوظة على الجهاز · ') + valid.length +
        t('. Confirm the import on the next screen. Your original library will stay here.',
          '. أكّد الاستيراد على الصفحة التالية. هنحتفظ بالنسخة الأصلية هنا.');
      button.hidden = false;
      button.onclick = () => {
        const list = valid.map(f => ({s:f.source, t:f.type, n:f.name, u:f.url, id:f.post_id,
          slug:f.slug, y:f.year, listing:f.catalogue_only || undefined, announcement:f.announcement_url,
          th:f.poster || f.thumbnail}));
        const bytes = new TextEncoder().encode(JSON.stringify(list));
        let text = '';
        for (const byte of bytes) text += String.fromCharCode(byte);
        const code = btoa(text).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
        location.replace('${home}#import=' + code);
      };
    }
  } catch {
    status.textContent = t('Allow local storage in this browser to access your library.',
        'اسمح للمتصفح بالوصول للتخزين المحلي لاسترجاع مكتبتك.');
  }
</script>
</html>`;
  return new Response(method === 'HEAD' ? null : html, {headers:{
    ...headers,
    'Content-Type':'text/html; charset=utf-8',
    'Content-Security-Policy':`default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'`,
  }});
}

export default {
  fetch(request, env, ctx) {
    const {pathname, search, searchParams} = new URL(request.url);
    if (pathname.startsWith('/catalogue/')) return catalogue.fetch(request, env, ctx);
    if (!['GET','HEAD'].includes(request.method)) return new Response(null, {status:405, headers});
    if (pathname === '/' || pathname === '/index.html') {
      if (searchParams.get('transfer') === '1') return transfer(request.method);
      return new Response(null, {status:307, headers:{...headers, Location:home + search}});
    }
    if (/^\/(?:static\/[^/]+|releases\.json|favicon\.svg)$/.test(pathname)) {
      const destination = new URL(home);
      destination.pathname = pathname;
      return new Response(null, {status:307, headers:{...headers, Location:destination.href}});
    }
    return new Response(null, {status:404, headers});
  },
};
