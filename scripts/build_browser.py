"""Bundle the compressed Linux browser for the serverless FaselHD player."""
import base64
import hashlib
import io
import tarfile
from pathlib import Path
from urllib.request import urlopen


ARCHIVE = 'https://registry.npmjs.org/@sparticuz/chromium/-/chromium-158.0.1.tgz'
# npm distribution integrity for @sparticuz/chromium 158.0.1 (x86-64).
INTEGRITY = 'Dke+49EVhHZTFiaNV65V7+U0WCQMvQp1cDSs14zy5lSPu5hQgkv0Z13L9JOCfTKMGImHEhN9R/BlOugLE+G5Vw=='
BUNDLE = Path(__file__).resolve().parents[1] / 'api' / '_chromium'


def build():
    with urlopen(ARCHIVE, timeout=90) as response:
        data = response.read(80 * 1024 * 1024)
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != INTEGRITY:
        raise ValueError('Unexpected Chromium package integrity')
    BUNDLE.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as package:
        for name in ('LICENSE', 'bin/chromium.br', 'bin/fonts.tar.br', 'bin/al2023.tar.br',
                     'bin/swiftshader.tar.br'):
            member = package.getmember('package/' + name)
            if not member.isfile():
                raise ValueError('Unexpected Chromium package entry')
            (BUNDLE / Path(name).name).write_bytes(package.extractfile(member).read())
    print('Bundled the FaselHD browser')


if __name__ == '__main__':
    build()
