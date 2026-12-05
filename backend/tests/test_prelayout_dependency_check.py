"""Release preparation verifies backend builds without requiring an attached GPU."""
import hashlib
import sys
from types import ModuleType, SimpleNamespace

import pytest

from prelayout_core import check as preflight


@pytest.fixture
def installation(tmp_path, monkeypatch):
    content = b'fixed model fixture'
    (tmp_path / 'comictextdetector.pt').write_bytes(content)
    monkeypatch.setattr(preflight, 'ASSETS', {'comictextdetector.pt': hashlib.sha256(content).hexdigest()})
    torch = ModuleType('torch')
    torch.version = SimpleNamespace(cuda='12.6')
    torch.cuda = SimpleNamespace(is_available=lambda: False)
    torch.backends = SimpleNamespace(mps=SimpleNamespace(is_available=lambda: False, is_built=lambda: False))
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setattr(preflight.importlib, 'import_module', lambda name: SimpleNamespace(__version__='fixture'))
    core = ModuleType('prelayout_core.vendor.new_detect_folder')
    core._detect_pages = lambda: None
    monkeypatch.setitem(sys.modules, core.__name__, core)
    from prelayout_core import vendor
    monkeypatch.setattr(vendor, 'new_detect_folder', core, raising=False)
    return tmp_path, torch


def test_cuda_dependencies_can_be_verified_without_probing_hardware(installation):
    root, torch = installation

    def unexpected_probe():
        pytest.fail('Dependency verification must not query physical GPU availability')

    torch.cuda.is_available = unexpected_probe
    torch.backends.mps.is_available = unexpected_probe
    report = preflight.check(root, method='single_char', device='cuda', dependencies_only=True)
    assert report['ok'] is True
    assert report['cuda_available'] is None and report['mps_available'] is None
    assert report['torch_cuda'] == '12.6' and report['dependencies_only'] is True
    assert report['inference_verified'] is False


def test_normal_worker_preflight_still_requires_available_gpu(installation):
    root, _ = installation
    report = preflight.check(root, method='single_char', device='cuda')
    assert report['ok'] is False and report['cuda_available'] is False
    assert any('CUDA 不可用' in error for error in report['errors'])
    assert report['dependencies_only'] is False and report['inference_verified'] is False


def test_cuda_dependency_check_rejects_cpu_only_torch(installation):
    root, torch = installation
    torch.version.cuda = None
    report = preflight.check(root, method='single_char', device='cuda', dependencies_only=True)
    assert report['ok'] is False
    assert any('PyTorch 缺少 CUDA' in error for error in report['errors'])


def test_mps_dependency_check_requires_the_build_but_accepts_absent_hardware(installation):
    root, torch = installation
    torch.backends.mps.is_built = lambda: True
    assert preflight.check(root, method='single_char', device='mps', dependencies_only=True)['ok'] is True
    torch.backends.mps.is_built = lambda: False
    report = preflight.check(root, method='single_char', device='mps', dependencies_only=True)
    assert report['ok'] is False
    assert any('PyTorch 缺少 MPS' in error for error in report['errors'])


def test_dependency_check_still_rejects_corrupt_assets_and_missing_packages(installation, monkeypatch):
    root, _ = installation
    (root / 'comictextdetector.pt').write_bytes(b'wrong weights')

    def import_package(name):
        if name == 'torchvision':
            raise ImportError('missing torchvision')
        return SimpleNamespace(__version__='fixture')

    monkeypatch.setattr(preflight.importlib, 'import_module', import_package)
    report = preflight.check(root, method='single_char', device='cuda', dependencies_only=True)
    assert report['ok'] is False
    assert any('資產雜湊不符' in error for error in report['errors'])
    assert any('missing torchvision' in error for error in report['errors'])


def test_dependency_check_cannot_claim_required_cuda_validation(installation):
    root, _ = installation
    report = preflight.check(root, method='single_char', require_cuda=True, dependencies_only=True)
    assert report['ok'] is False
    assert any('--dependencies-only' in error for error in report['errors'])
