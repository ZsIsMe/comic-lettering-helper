"""Deployment checks use the configured isolated runtime and propagate failures."""
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest


@pytest.fixture
def verifier(monkeypatch):
    path = Path(__file__).resolve().parents[2] / 'deploy' / 'verify.py'
    spec = importlib.util.spec_from_file_location('prelayout_deployment_verifier', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ('COMIC_PRELAYOUT_PYTHON', 'COMIC_PRELAYOUT_MODEL_ROOT', 'COMIC_PRELAYOUT_DEVICE',
                 'COMIC_PRELAYOUT_OCR_ENGINE', 'COMIC_PRELAYOUT_CHARSPOT_DEVICE'):
        monkeypatch.delenv(name, raising=False)
    return module


def test_verify_uses_configured_interpreter_and_explicit_non_cuda_ocr(verifier, tmp_path, monkeypatch):
    monkeypatch.setenv('COMIC_PRELAYOUT_PYTHON', '/isolated/python')
    monkeypatch.setenv('COMIC_PRELAYOUT_MODEL_ROOT', '/persistent/models')
    monkeypatch.setenv('COMIC_PRELAYOUT_DEVICE', 'mps')
    report = {'ok': True, 'dependencies_only': True, 'inference_verified': False}
    calls = []

    def run(command, **options):
        calls.append((command, options))
        return subprocess.CompletedProcess(command, 0, json.dumps(report), '')

    monkeypatch.setattr(verifier.subprocess, 'run', run)
    assert verifier.verify_prelayout(tmp_path) == report
    command, options = calls[0]
    assert command == ['/isolated/python', '-m', 'prelayout_core.check', '--dependencies-only',
                       '--model-root', '/persistent/models', '--device', 'mps', '--ocr-engine', 'charspot',
                       '--ocr-device', 'cpu']
    assert options['cwd'] == tmp_path and options['timeout'] == 120
    assert options['env']['PYTHONPATH'] == str(tmp_path / 'backend')
    assert options['env']['PYTHONUTF8'] == '1'


def test_missing_interpreter_reports_configuration_error(verifier, tmp_path, monkeypatch):
    monkeypatch.setattr(verifier.subprocess, 'run', lambda *_args, **_kwargs: pytest.fail('Missing configuration must stop first'))
    report = verifier.verify_prelayout(tmp_path)
    assert report['ok'] is False and 'COMIC_PRELAYOUT_PYTHON' in report['errors'][0]


@pytest.mark.parametrize('failure', ['timeout', 'oserror', 'invalid_json', 'incompatible_report', 'false_success'])
def test_dependency_check_process_errors_fail_the_image_check(verifier, tmp_path, monkeypatch, failure):
    monkeypatch.setenv('COMIC_PRELAYOUT_PYTHON', '/isolated/python')

    def run(command, **options):
        if failure == 'timeout':
            raise subprocess.TimeoutExpired(command, options['timeout'])
        if failure == 'oserror':
            raise OSError('runtime cannot launch')
        if failure == 'invalid_json':
            return subprocess.CompletedProcess(command, 1, '', 'missing inference package')
        if failure == 'incompatible_report':
            return subprocess.CompletedProcess(command, 0, '{"ok":true}', '')
        report = {'ok': True, 'dependencies_only': True, 'inference_verified': False}
        return subprocess.CompletedProcess(command, 2, json.dumps(report), '')

    monkeypatch.setattr(verifier.subprocess, 'run', run)
    report = verifier.verify_prelayout(tmp_path)
    assert report['ok'] is False and report['errors']
    assert report['inference_verified'] is False


def test_preflight_dependency_errors_are_preserved(verifier, tmp_path, monkeypatch):
    monkeypatch.setenv('COMIC_PRELAYOUT_PYTHON', '/isolated/python')
    report = {'ok': False, 'dependencies_only': True, 'inference_verified': False,
              'errors': ['Missing model asset']}
    monkeypatch.setattr(verifier.subprocess, 'run',
                        lambda command, **_: subprocess.CompletedProcess(command, 1, json.dumps(report), ''))
    assert verifier.verify_prelayout(tmp_path) == report


def test_prelayout_only_works_without_comfy_or_repair_configuration(verifier, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(verifier, 'parse_args', lambda: SimpleNamespace(
        app_root=tmp_path, comfy_root=tmp_path / 'missing-comfy', prelayout_only=True,
        with_prelayout=False, bundled_only=False))
    monkeypatch.setattr(verifier, 'verify_prelayout', lambda _: {
        'ok': True, 'dependencies_only': True, 'inference_verified': False})
    assert verifier.main() == 0
    assert json.loads(capsys.readouterr().out)['inference_verified'] is False


@pytest.mark.parametrize('errors', [['Missing OCR model'], []])
def test_full_verifier_rejects_missing_prelayout_dependencies(verifier, tmp_path, monkeypatch, capsys, errors):
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/components.json').write_text(json.dumps({'custom_nodes': [], 'workflow_sha256': {}}))
    (tmp_path / 'config/models.json').write_text('{"models": []}')
    (tmp_path / 'main.py').touch()
    (tmp_path / 'frontend/dist').mkdir(parents=True)
    (tmp_path / 'frontend/dist/index.html').touch()
    monkeypatch.setattr(verifier, 'parse_args', lambda: SimpleNamespace(
        app_root=tmp_path, comfy_root=tmp_path, prelayout_only=False,
        with_prelayout=True, bundled_only=False))
    monkeypatch.setattr(verifier, 'verify_prelayout', lambda _: {
        'ok': False, 'dependencies_only': True, 'inference_verified': False, 'errors': errors})
    assert verifier.main() == 1
    captured = capsys.readouterr()
    summary = json.loads(captured.out.splitlines()[-1])
    assert summary['failure_count'] == 1 and summary['prelayout']['ok'] is False
    assert ('Missing OCR model' if errors else 'Dependency check failed') in captured.err
