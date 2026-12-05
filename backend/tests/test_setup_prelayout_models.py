import hashlib
import runpy
from pathlib import Path

import pytest


SETUP = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'deploy' / 'setup-prelayout-models.py'))
Asset = SETUP['Asset']
prepare = SETUP['prepare']
model_assets = SETUP['model_assets']


def test_prepare_checks_without_writing_and_installs_only_once(tmp_path):
    source = tmp_path / 'source.pt'
    source.write_bytes(b'developer asset')
    target = tmp_path / 'models' / 'target.pt'
    asset = Asset(target, hashlib.sha256(source.read_bytes()).hexdigest(), source)

    with pytest.raises(FileNotFoundError, match='Missing asset'):
        prepare(asset, apply=False)
    assert not target.parent.exists()
    assert prepare(asset, apply=True) == 'INSTALLED'
    assert target.read_bytes() == source.read_bytes()
    source.unlink()
    assert prepare(asset, apply=True) == 'OK'
    assert list(target.parent.iterdir()) == [target]


def test_prepare_rejects_bad_download_and_keeps_existing_file(tmp_path):
    source = tmp_path / 'source.pt'
    source.write_bytes(b'not the expected file')
    target = tmp_path / 'target.pt'
    asset = Asset(target, hashlib.sha256(b'expected').hexdigest(), source)

    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        prepare(asset, apply=True)
    assert list(tmp_path.iterdir()) == [source]

    target.write_bytes(b'previous installation')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        prepare(asset, apply=True)
    assert target.read_bytes() == b'previous installation'


def test_setup_selects_only_the_configured_ocr_backend_and_can_use_offline_sources(tmp_path):
    root = tmp_path / 'models'
    offline = tmp_path / 'offline'
    cuda = {asset.target.name: asset for asset in model_assets(root, 'cuda', offline)}
    cpu = {asset.target.name: asset for asset in model_assets(root, 'cpu', offline)}

    assert 'model.safetensors' in cuda and 'model.onnx' not in cuda
    assert 'model.onnx' in cpu and 'model.safetensors' not in cpu
    assert cuda['comictextdetector.pt'].source == offline / 'comictextdetector.pt'
    assert cuda['LICENSE_MODEL'].source == offline / 'manga-ocr-charspot-small' / 'LICENSE_MODEL'
    assert cuda['NotoSansCJKjp-Medium.ink-metrics.json'].source.is_file()
