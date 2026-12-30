"""Package the bundled catalogue Worker and public assets for Cloudflare Pages."""
import argparse
import base64
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import shutil
import tempfile
import time

import prepare

HERE = Path(__file__).resolve().parent
PROJECT = 'lazyus'
DIST = HERE / 'dist'
BUNDLE = HERE / '.cloudflare/output/v1/workers/default/bundle/index.js'
SPECIAL = {'_worker.js': 'application/javascript+module', '_routes.json': 'application/json',
           '_headers': 'text/plain'}
ROUTES = {'version': 1, 'include': ['/catalogue/*'], 'exclude': []}


def stage():
    if not BUNDLE.is_file() or b' as default' not in BUNDLE.read_bytes():
        raise SystemExit('Missing catalogue module. Run npm run build first.')
    # Regenerate only the allowlisted files. Neither leftovers in public/ nor
    # the build cache (source maps, credentials, etc.) belong in a release.
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        root = Path(temp) / 'dist'
        old = prepare.PUBLIC
        try:
            prepare.PUBLIC = root
            prepare.prepare(HERE.parents[1])
        finally:
            prepare.PUBLIC = old
        shutil.copyfile(BUNDLE, root / '_worker.js')
        shutil.copyfile(HERE / 'web/404.html', root / '404.html')
        (root / '_routes.json').write_text(json.dumps(ROUTES), encoding='utf8')
        if DIST.exists():
            if not (DIST / '_routes.json').is_file() or DIST.is_symlink():
                raise SystemExit('Unexpected dist directory. Check its contents before rebuilding.')
            DIST.rename(Path(temp) / 'previous')
        root.rename(DIST)


def assets():
    for file in sorted(DIST.rglob('*')):
        if not file.is_file() or file.name in SPECIAL:
            continue
        path = '/' + file.relative_to(DIST).as_posix()
        content = base64.b64encode(file.read_bytes()).decode('ascii')
        digest = hashlib.sha256((content + file.suffix[1:]).encode('ascii')).hexdigest()[:32]
        mime = mimetypes.guess_type(path)[0] or 'text/plain'
        yield path, {'key': digest, 'base64': True, 'value': content, 'metadata': {'contentType': mime}}


def deploy(files, branch):
    import httpx
    token = os.getenv('CLOUDFLARE_API_TOKEN')
    account = os.getenv('CLOUDFLARE_ACCOUNT_ID')
    if not token or not account:
        raise SystemExit('Set CLOUDFLARE_ACCOUNT_ID and a Cloudflare Pages API token in CLOUDFLARE_API_TOKEN.')
    project = f'/accounts/{account}/pages/projects/{PROJECT}'
    with httpx.Client(base_url='https://api.cloudflare.com/client/v4', timeout=90) as client:
        def request(method, path, auth=token, **kwargs):
            response = client.request(method, path, headers={'Authorization': 'Bearer ' + auth}, **kwargs)
            response.raise_for_status()
            data = response.json()
            if not data['success']:
                raise SystemExit(f'Cloudflare rejected {path}. Check the project and permissions.')
            return data['result']

        jwt = request('GET', project + '/upload-token')['jwt']
        manifest = {path: asset['key'] for path, asset in files.items()}
        hashes = list(set(manifest.values()))
        missing = set(request('POST', '/pages/assets/check-missing', jwt, json={'hashes': hashes}))
        for asset in files.values():
            if asset['key'] in missing:
                request('POST', '/pages/assets/upload', jwt, json=[asset])
                missing.remove(asset['key'])
        request('POST', '/pages/assets/upsert-hashes', jwt, json={'hashes': hashes})
        form = {key: (key, (DIST / key).read_bytes(), mime) for key, mime in SPECIAL.items()}
        result = request('POST', project + '/deployments', data={'manifest': json.dumps(manifest), 'branch': branch}, files=form)
        path = project + '/deployments/' + result['id']
        for _ in range(60):
            deployment = request('GET', path)
            status = deployment['latest_stage']
            if status['status'] in ('failure', 'canceled', 'skipped'):
                raise SystemExit(f"Deployment {deployment['id']} stopped at {status['name']}.")
            if status['name'] == 'deploy' and status['status'] == 'success':
                print('Published', deployment['url'])
                return
            time.sleep(2)
        raise SystemExit(f"Check deployment {result['id']} in Pages.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--deploy', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--branch', default='main')
    options = parser.parse_args()
    stage()
    release = dict(assets())
    print(f'{len(release)} static files and catalogue module ready for {PROJECT}.pages.dev ({options.branch})')
    if options.deploy and not options.dry_run:
        deploy(release, options.branch)
