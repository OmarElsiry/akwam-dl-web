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


def _driver_library():
    # The Node runtime bundled with Playwright needs libatomic on Amazon
    # Linux. Pin the library and copyright from Debian bookworm (amd64).
    packages = [
        ('libatomic1', 'fbd4e154a6b444229ea002cc209df099209c0adc09102e5fd21239a3d2b55e2d',
         './usr/lib/x86_64-linux-gnu/libatomic.so.1.2.0', 'libatomic.so.1'),
        ('gcc-12-base', '1896a2aacf4ad681ff5eacc24a5b0ca4d5d9c9b9c9e4b6de5197bc1e116ea619',
         './usr/share/doc/gcc-12-base/copyright', 'libatomic.COPYRIGHT'),
    ]
    for name, digest, member, target in packages:
        url = f'https://deb.debian.org/debian/pool/main/g/gcc-12/{name}_12.2.0-14+deb12u1_amd64.deb'
        with urlopen(url, timeout=30) as response:
            data = response.read(1024 * 1024)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Unexpected {name} package integrity')
        # The pinned debs use ar's fixed 60-byte member headers.
        start = data.index(b'data.tar.xz ') + 60
        with tarfile.open(fileobj=io.BytesIO(data[start:]), mode='r:xz') as archive:
            (BUNDLE / target).write_bytes(archive.extractfile(member).read())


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
    _driver_library()
    print('Bundled the FaselHD browser and driver library')


if __name__ == '__main__':
    build()
