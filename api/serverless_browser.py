"""Unpack the browser built by scripts/build_browser.py once per serverless worker."""
import io
import logging
import os
import shutil
import tarfile
import tempfile
import threading
from pathlib import Path


_BUNDLE = Path(__file__).with_name('_chromium')
_lock = threading.Lock()
_runtime = None


def _unpack(root):
    import brotli

    binary = root / 'chromium'
    decoder = brotli.Decompressor()
    with (_BUNDLE / 'chromium.br').open('rb') as src, binary.open('wb') as out:
        while block := src.read(128 * 1024):
            out.write(decoder.process(block))
    if not decoder.is_finished():
        raise ValueError('Incomplete Chromium binary')
    binary.chmod(0o700)
    for name in ('al2023', 'swiftshader', 'fonts'):
        data = brotli.decompress((_BUNDLE / (name + '.tar.br')).read_bytes())
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(root, filter='data')
    config = root / 'fonts.conf'
    config.write_text(config.read_text().replace('/tmp/fonts', str(root / 'fonts')))


def launch_options():
    """Use Playwright's installed browser locally, or the pinned build on Vercel."""
    global _runtime
    if not (_BUNDLE / 'chromium.br').is_file():
        return {}
    with _lock:
        if _runtime is None:
            runtime = tempfile.TemporaryDirectory(prefix='fasel-player-')
            free = shutil.disk_usage(runtime.name).free
            try:
                _unpack(Path(runtime.name))
            except Exception:
                # A partial browser must not consume space on subsequent requests.
                runtime.cleanup()
                logging.getLogger(__name__).warning(
                    'FaselHD browser extraction failed (available %d MiB)', free // 1024**2)
                raise
            # Playwright starts its Node driver before it launches Chromium.
            # Only the driver's missing system library belongs on this path.
            if (_BUNDLE / 'libatomic.so.1').is_file():
                paths = [os.environ.get('LD_LIBRARY_PATH'), str(_BUNDLE)]
                os.environ['LD_LIBRARY_PATH'] = os.pathsep.join(filter(None, paths))
            _runtime = runtime
        root = Path(_runtime.name)
    return {
        'executable_path': str(root / 'chromium'),
        'env': {
            'HOME': str(root), 'PATH': os.defpath,
            'LD_LIBRARY_PATH': os.pathsep.join(filter(None, [str(root / 'lib'), os.environ.get('LD_LIBRARY_PATH')])),
            'FONTCONFIG_PATH': str(root),
        },
        'args': ['--disable-dev-shm-usage', '--disable-gpu', '--no-zygote'],
    }
