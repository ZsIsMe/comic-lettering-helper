#!/usr/bin/env python3
"""Prepare pinned prelayout assets as a developer before installation or release."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request, urlopen

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT / 'backend'))
from imaging.models import load_config
from prelayout_core.check import ASSETS
from prelayout_core.ocr_engine import CHARSPOT_DIRECTORY, CHARSPOT_REVISION, charspot_assets, configured_ocr_device


BASE_SOURCES = {
    'comictextdetector.pt': 'https://github.com/zyddnys/manga-image-translator/releases/download/beta-0.2.1/comictextdetector.pt',
    'NotoSansCJKjp-Medium.otf': 'https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/OTF/Japanese/NotoSansCJKjp-Medium.otf',
}
CHARSPOT_NOTICES = {
    'LICENSE': 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30',
    'LICENSE_MODEL': 'e66c269d4819aaab34b49ef5220c4ddab6756f21bb5180761a4eb8561f2b7bbd',
    'NOTICE.md': '6f81dc2287f230c2d1329dd819552313d2e920e64d820c36f2a514073a449d35',
}


@dataclass(frozen=True)
class Asset:
    target: Path
    digest: str
    source: Path | str


def model_assets(root, ocr_device, source_dir=None, with_mangalens=False):
    for name, digest in ASSETS.items():
        source = BASE_SOURCES.get(name, APP_ROOT / 'assets' / 'prelayout' / name)
        if source_dir is not None and name in BASE_SOURCES:
            source = source_dir / name
        yield Asset(root / name, digest, source)

    url = f'https://huggingface.co/muscgab/manga-ocr-charspot-small/resolve/{CHARSPOT_REVISION}/'
    charspot = charspot_assets(ocr_device)
    charspot.update({f'{CHARSPOT_DIRECTORY}/{name}': digest for name, digest in CHARSPOT_NOTICES.items()})
    for name, digest in charspot.items():
        inner = name.removeprefix(f'{CHARSPOT_DIRECTORY}/')
        yield Asset(root / name, digest, source_dir / name if source_dir is not None else url + inner)

    if with_mangalens:
        detection = load_config(os.getenv('COMIC_DETECTION_CONFIG') or APP_ROOT / 'config' / 'detection-models.json')
        model = detection['mangalens']
        source = source_dir / 'mangalens.pt' if source_dir is not None else model['source']
        yield Asset(Path(model['path']).expanduser(), model['sha256'], source)


def verify_hash(path, expected):
    with path.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected:
        raise ValueError(f'SHA-256 mismatch: expected {expected}, got {actual}')


@contextmanager
def open_source(source):
    if isinstance(source, Path):
        with source.open('rb') as stream:
            yield stream
        return
    if not source.startswith('https://'):
        raise ValueError('Model source must use HTTPS')
    request = Request(source, headers={'User-Agent': 'comic-lettering-helper-model-setup/1.0'})
    with urlopen(request, timeout=30) as stream:
        if not stream.geturl().startswith('https://'):
            raise ValueError('Model source redirected away from HTTPS')
        yield stream


def prepare(asset, apply):
    target = asset.target
    if target.is_file():
        verify_hash(target, asset.digest)
        return 'OK'
    if target.exists() or target.is_symlink():
        raise ValueError('Target is not a readable model file')
    if not apply:
        raise FileNotFoundError('Missing asset')

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.setup-', dir=target.parent)
    staged = Path(temporary)
    try:
        with os.fdopen(fd, 'wb') as out, open_source(asset.source) as source:
            shutil.copyfileobj(source, out, length=1024 * 1024)
        verify_hash(staged, asset.digest)
        try:
            # The staging file is on the same filesystem; linking cannot replace another install.
            os.link(staged, target)
        except FileExistsError:
            verify_hash(target, asset.digest)
            return 'OK'
        return 'INSTALLED'
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-root', type=Path, default=Path(os.getenv('COMIC_PRELAYOUT_MODEL_ROOT') or '/root/models/comic-prelayout'))
    parser.add_argument('--ocr-device', choices=('cpu', 'cuda'), help='Use the same backend as the installed service')
    parser.add_argument('--source-dir', type=Path, help='Use pre-fetched files from this directory without network access')
    parser.add_argument('--with-mangalens', action='store_true', help='Include the optional balloon model from the detection configuration')
    parser.add_argument('--apply', action='store_true', help='Install missing verified assets; the default only checks')
    args = parser.parse_args()

    try:
        device = args.ocr_device or configured_ocr_device('charspot', os.getenv('COMIC_PRELAYOUT_DEVICE', 'cuda').strip().lower())
        assets = list(model_assets(args.model_root.expanduser().resolve(), device, args.source_dir, args.with_mangalens))
    except (KeyError, OSError, ValueError) as exc:
        parser.error(str(exc))

    failed = False
    for asset in assets:
        try:
            print(f'{prepare(asset, args.apply):9} {asset.target}')
        except (OSError, ValueError) as exc:
            failed = True
            print(f'ERROR     {asset.target}: {exc}', file=sys.stderr)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
