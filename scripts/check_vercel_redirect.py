"""Check the redirect-only Vercel package, optionally probing the public URLs."""
import argparse
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit


ROOT = Path(__file__).resolve().parents[1]
OLD = 'https://lazyus.vercel.app'
SITE = 'https://lazyus.pages.dev/'


def check_package():
    def files(*flags):
        output = subprocess.check_output(['git', 'ls-files', '-z', *flags], cwd=ROOT)
        return set(output.decode().split('\0')) - {''}

    # Apply the upload rules to tracked files and local files, including files
    # normally hidden by .gitignore. A new api/ file must never become a function.
    exclude = '--exclude-from=.vercelignore'
    included = files('--cached') - files('--cached', '--ignored', exclude)
    included.update(files('--others', exclude))
    expected = {'vercel.json', 'vercel-static/index.html'}
    if included != expected:
        raise SystemExit(f'Check .vercelignore. Changed paths: {sorted(included ^ expected)[:5]}')
    for path in expected:
        file = ROOT / path
        if not file.is_file() or file.resolve() != file:
            raise SystemExit(f'Expected a regular deployment file at {path}.')

    config = json.loads((ROOT / 'vercel.json').read_text(encoding='utf-8'))
    if (config['git']['deploymentEnabled'] is not False or config['framework'] is not None
            or config['installCommand'] or config['buildCommand']
            or config['outputDirectory'] != 'vercel-static'
            or config.keys() & {'builds', 'functions', 'rewrites', 'routes', 'crons'}):
        raise SystemExit('Vercel must stay static with Git deployments disabled.')
    redirects = [{'source': path, 'destination': SITE, 'permanent': False} for path in ('/', '/index.html')]
    if config['redirects'] != redirects:
        raise SystemExit('Check both homepage redirects and their Cloudflare destination.')
    print('Vercel package OK. Only the redirect configuration and static fallback are included.')


def check_live():
    import httpx

    # Never follow a redirect with an API payload or make a media request.
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        for method, path, params in [
            ('GET', '/', {}),
            ('GET', '/', {'q': 'اختبار A&B', 'source': 'all'}),
            ('HEAD', '/index.html', {'view': 'egypt'}),
            ('GET', '/index.html', {'item': 'sample+/='}),
            ('GET', '/', {'favs': 'sample+/='}),
        ]:
            suffix = '?' + urlencode(params) if params else ''
            result = client.request(method, OLD + path + suffix)
            # Vercel normalizes spaces from + to %20. Literal + must survive.
            target = urlsplit(result.headers.get('location', ''))
            # Older Vercel routing rules may still pass through the project's
            # original Worker. Follow at most that single, query-preserving hop.
            if result.status_code == 307 and re.fullmatch(
                    r'https://lazyus\.[a-z0-9-]+\.workers\.dev/', target._replace(query='').geturl()):
                if sorted(parse_qsl(target.query, keep_blank_values=True)) != sorted(params.items()):
                    raise SystemExit(f'{method} {path} lost the query at Vercel.')
                result = client.request(method, target.geturl())
                target = urlsplit(result.headers.get('location', ''))
            if (result.status_code != 307 or target._replace(query='').geturl() != SITE
                    or sorted(parse_qsl(target.query, keep_blank_values=True)) != sorted(params.items())):
                raise SystemExit(f'{method} {path} failed to preserve the destination and query ({result.status_code}).')
        for method, path in [
            ('GET', '/api/health'), ('GET', '/api/akwam-stream'), ('GET', '/api/download/retired'),
            ('POST', '/api/resolve'), ('POST', '/'), ('GET', '/app.js'),
        ]:
            with client.stream(method, OLD + path) as result:
                if result.status_code != 403 or 'location' in result.headers:
                    raise SystemExit(f'{method} {path} returned {result.status_code}. Check the Vercel firewall.')
        page = client.get(SITE)
        if page.status_code != 200 or '/directory.js' not in page.text or '/player.js' not in page.text:
            raise SystemExit(f'Check the Cloudflare site ({page.status_code}).')
    print('Live checks OK. Links keep their queries, old requests are denied and Cloudflare serves the site.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Also check Vercel and Cloudflare over HTTPS.')
    args = parser.parse_args()
    check_package()
    if args.live:
        check_live()
