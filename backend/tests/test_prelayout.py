import asyncio
import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.resources import ResourceGate
from app.prelayout.store import PrelayoutStore, Conflict, atomic_json
from app.prelayout.detection import PrelayoutDetection
from app.prelayout.api import router
from prelayout_core.data import identifier
from prelayout_core.preview import save_overlay


def picture(size=(300, 400), fill='white'):
    out = io.BytesIO(); Image.new('RGB', size, fill).save(out, 'PNG'); return out.getvalue()


def test_inpainted_overlay_preserves_transparent_pixels_and_checks_size(tmp_path):
    from prelayout_core.preview import composite_inpainted
    source, overlay, output = (tmp_path / name for name in ('source.png', 'overlay.npz', 'preview.png'))
    source.write_bytes(picture((30, 40)))
    patch = Image.new('RGBA', (30, 40), (0, 0, 0, 0))
    patch.putpixel((5, 5), (20, 40, 60, 255))
    patch.putpixel((6, 5), (0, 0, 0, 128))
    save_overlay(patch, overlay)
    original = source.read_bytes()
    composite_inpainted(source, overlay, output)
    with Image.open(output) as image:
        assert image.mode == 'RGB' and image.size == (30, 40)
        assert image.getpixel((0, 0)) == (255, 255, 255)
        assert image.getpixel((5, 5)) == (20, 40, 60)
        assert image.getpixel((6, 5)) == (127, 127, 127)
    assert source.read_bytes() == original
    save_overlay(Image.new('RGBA', (31, 40)), overlay)
    with pytest.raises(ValueError, match='同尺寸'):
        composite_inpainted(source, overlay, tmp_path / 'bad.png')
    assert not (tmp_path / 'bad.png').exists()


def test_fixed_font_measurement_skips_character_analysis():
    from prelayout_core.fixed_font import fixed_font_measurement

    char_boxes, font_size, method, debug = fixed_font_measurement(37, 'vertical')
    assert char_boxes == []
    assert font_size == 37
    assert method == 'fixed'
    assert debug == {
        'method': 'fixed',
        'accepted': True,
        'orientation': 'vertical',
        'font_size': 37,
        'skipped_font_measurement': True,
    }


@pytest.fixture
def store(tmp_path):
    return PrelayoutStore(tmp_path / 'prelayout')


@pytest.fixture
def project(store):
    return store.create('預排版', [('10.png', picture()), ('2.png', picture()), ('._2.png', b'ignored')])


def item(**extra):
    return dict(_id=identifier(), text='測試\n文字', x=.5, y=.5, **{'font-size': 30, 'rotation': -15, 'orientation': 'vertical', 'color': '#000000', 'stroke-color': '#ffffff', 'stroke-weight': 2}, **extra)


def test_natural_sort_duplicate_and_isolation(store, project):
    assert [p['name'] for p in project['pages']] == ['2.png', '10.png']
    repair = store.root.parent / 'projects' / 'repair'; repair.mkdir(parents=True)
    (repair / 'sentinel').write_text('unchanged')
    with pytest.raises(ValueError, match='重複'):
        store.create('duplicate', [('2.png', picture()), ('2.jpg', picture())])
    assert (repair / 'sentinel').read_text() == 'unchanged'
    assert len(store.list()) == 1
    with pytest.raises(KeyError): store.directory('../projects/repair')


def test_revision_idempotency_and_precision(store, project):
    pid = project['id']; page = project['pages'][0]; values = [item()]
    result = store.save_page(pid, page['id'], 0, values, 'operation-1')
    assert result['revision'] == 1
    assert store.save_page(pid, page['id'], 0, values, 'operation-1')['revision'] == 1
    with pytest.raises(Conflict): store.save_page(pid, page['id'], 0, values, 'operation-2')
    for _ in range(3):
        value = store.translation(pid)
        record = store.read(pid)
        store.import_translation(pid, json.dumps(value).encode(), 'bt', record['revision'], True)
    exported = store.translation(pid)['transMap']['2.png'][0]
    assert '_id' not in exported
    assert exported['rotation'] == -15
    assert exported['x'] == .5
    assert exported['text'] == '測試\n文字'


def test_page_review_api_requires_current_revision_and_strict_types(store, project):
    pid, page = project['id'], project['pages'][0]
    app = FastAPI()
    app.include_router(router(store, PrelayoutDetection(Settings(), store, ResourceGate()), 10_000_000))
    url = f'/api/prelayout/projects/{pid}/pages/{page["id"]}'
    with TestClient(app) as client:
        saved = client.patch(f'{url}/text', json={'items': [item()], 'expected_revision': 0, 'operation_id': 'save-review-test'})
        assert saved.status_code == 200 and saved.json()['revision'] == 1
        reviewed = client.put(f'{url}/review', json={'expected_revision': 1, 'reviewed': True})
        assert reviewed.status_code == 200
        assert reviewed.json()['reviewed_revision'] == 1
        assert reviewed.json()['items'] == saved.json()['items']
        assert store.read(pid)['pages'][0]['reviewed_revision'] == 1
        for revision in (0, 2):
            assert client.put(f'{url}/review', json={'expected_revision': revision, 'reviewed': False}).status_code == 409
        for revision in (True, 1.0, '1', None):
            assert client.put(f'{url}/review', json={'expected_revision': revision, 'reviewed': False}).status_code == 400
        for reviewed_value in (1, 'true', None):
            assert client.put(f'{url}/review', json={'expected_revision': 1, 'reviewed': reviewed_value}).status_code == 400
        assert client.patch(f'{url}/text', json={'items': [item()], 'expected_revision': 1, 'operation_id': 'after-review'}).status_code == 200
        assert 'reviewed_revision' not in client.get(url).json()
        assert client.put(f'{url}/review', json={'expected_revision': 1, 'reviewed': True}).status_code == 409
        assert client.put(f'{url}/review', json={'expected_revision': 2, 'reviewed': True}).status_code == 200
        cancelled = client.put(f'{url}/review', json={'expected_revision': 2, 'reviewed': False})
        assert cancelled.status_code == 200 and 'reviewed_revision' not in cancelled.json()


def test_review_metadata_survives_archive_and_old_page_without_field(store, project):
    pid, page = project['id'], project['pages'][0]
    assert 'reviewed_revision' not in store.page(pid, page['id'])
    store.save_page(pid, page['id'], 0, [item()], 'archived-review')
    store.review_page(pid, page['id'], 1, True)
    archive = store.export_archive(pid)
    imported = store.import_archive(archive.read_bytes(), 10_000_000)
    archive.unlink()
    assert imported['pages'][0]['reviewed_revision'] == 1
    assert store.page(imported['id'], page['id'])['reviewed_revision'] == 1
    assert 'reviewed_revision' not in store.page(imported['id'], project['pages'][1]['id'])


def test_reimport_and_clean_image_invalidate_review_only_for_affected_page(store, project):
    pid, first, second = project['id'], *project['pages']
    store.review_page(pid, first['id'], 0, True)
    store.review_page(pid, second['id'], 0, True)
    store.clean_images(pid, [('2.png', picture(fill='black'))])
    assert 'reviewed_revision' not in store.page(pid, first['id'])
    assert store.page(pid, second['id'])['reviewed_revision'] == 0
    store.review_page(pid, first['id'], 0, True)
    draft = {'version': [1, 0], 'transMap': {'2.png': [item()]}}
    store.import_translation(pid, json.dumps(draft).encode(), 'bt', store.read(pid)['revision'], True)
    assert 'reviewed_revision' not in store.page(pid, first['id'])
    assert store.page(pid, second['id'])['reviewed_revision'] == 0


def test_invalid_page_save_does_not_change_revision(store, project):
    page = project['pages'][0]
    bad = item(); bad['rotation'] = float('nan')
    with pytest.raises(ValueError): store.save_page(project['id'], page['id'], 0, [bad], 'bad')
    assert store.page(project['id'], page['id'])['revision'] == 0


def test_import_preview_unknown_fields_and_atomic_rejection(store, project):
    raw = {'version': [1, 0], 'custom': {'retained': True}, 'groupList': [{'name': '框外'}], 'transMap': {'2.png': [item(extra_field=123)]}}
    payload = json.dumps(raw).encode()
    summary = store.import_translation(project['id'], payload, 'bt', 0)
    assert summary['items'] == 1
    assert not store.page(project['id'], project['pages'][0]['id'])['items']
    store.import_translation(project['id'], payload, 'bt', 0, True)
    exported = store.translation(project['id'])
    assert exported['custom'] == {'retained': True}
    assert exported['transMap']['2.png'][0]['extra_field'] == 123
    raw['transMap']['missing.png'] = [item()]
    with pytest.raises(ValueError, match='原圖'):
        store.import_translation(project['id'], json.dumps(raw).encode(), 'bt', 1, True)
    assert store.read(project['id'])['revision'] == 1


def test_labelplus_groups_are_preserved(store, project):
    raw = '1, 0\n-\n對話\n框外\n-\n備註\n>>>>>>>>[2.png]<<<<<<<<\n----------------[1]----------------[0.5,0.5,1]\n對話\n----------------[2]----------------[0.7,0.2,2]\n音效\n'
    store.import_translation(project['id'], raw.encode(), 'labelplus', 0, True)
    data = store.translation(project['id'])
    assert [i['groupId'] for i in data['transMap']['2.png']] == [0, 1]
    assert all(i['match_status'] == 'unmatched' for i in data['transMap']['2.png'])


def test_group_names_can_be_added_and_are_exported(store, project):
    project['template']['groupList'] = [{'name': '框內', 'legacy': 'kept'}]
    store.write(project)
    updated = store.update_groups(project['id'], 0, ['框內', '框外'])
    assert updated['template']['groupList'] == [{'name': '框內', 'legacy': 'kept'}, {'name': '框外'}]
    assert store.translation(project['id'])['groupList'] == [{'name': '框內', 'legacy': 'kept'}, {'name': '框外'}]
    renamed = store.update_groups(project['id'], 1, ['對話框', '框外'])
    assert renamed['template']['groupList'] == [{'name': '對話框', 'legacy': 'kept'}, {'name': '框外'}]
    with pytest.raises(ValueError, match='不能刪除'):
        store.update_groups(project['id'], 2, ['對話框'])
    with pytest.raises(Conflict):
        store.update_groups(project['id'], 0, ['旁白'])
    with pytest.raises(ValueError, match='重複'):
        store.update_groups(project['id'], 2, ['框內', '框內'])


def test_group_template_reorders_references_and_preserves_page_content_and_review(store, project):
    pid, first, second = project['id'], *project['pages']
    project['template']['groupList'] = [{'name': '毛筆'}, {'name': '黑體'}, {'name': '未使用'}]
    store.write(project)
    values = [item(groupId=0, font='IndividualFont'), item(groupId=1), item(), item(groupId=-1)]
    store.save_page(pid, first['id'], 0, values, 'group-template-save')
    store.review_page(pid, first['id'], 1, True)
    previous = store.read(pid)
    root = store.directory(pid)
    original_path = root / previous['pages'][0]['state']
    original = original_path.read_bytes()
    old_state = json.loads(original)
    groups = [{'name': '黑體-W5', 'font': 'Hei', 'color': '#1e88e5', 'font_file': '黑體.ttf'},
              {'name': '毛筆宋', 'font': 'Brush', 'color': '8E24AA'}]
    updated = store.replace_group_template(pid, previous['revision'], groups, {'0': 1, '1': 0})
    state = json.loads((root / updated['pages'][0]['state']).read_bytes())
    assert [i.get('groupId') for i in state['items']] == [1, 0, None, -1]
    assert [{k: v for k, v in i.items() if k != 'groupId'} for i in state['items']] == [
        {k: v for k, v in i.items() if k != 'groupId'} for i in old_state['items']]
    assert {k: v for k, v in state.items() if k not in {'revision', 'items'}} == {
        k: v for k, v in old_state.items() if k not in {'revision', 'items'}}
    assert original_path.read_bytes() == original
    assert updated['pages'][0]['revision'] == updated['pages'][0]['reviewed_revision'] == 2
    assert updated['pages'][1] == previous['pages'][1] and updated['pages'][1]['id'] == second['id']
    assert updated['template']['groupList'][0] == {**groups[0], 'color': '1E88E5'}
    assert store.translation(pid)['groupList'] == updated['template']['groupList']
    with pytest.raises(Conflict):
        store.replace_group_template(pid, previous['revision'], groups, {'0': 1, '1': 0})


@pytest.mark.parametrize('groups,mapping', [
    ([{'name': ''}], {'0': 0}), ([{'name': 'A'}, {'name': ' a '}], {'0': 0}),
    ([{'name': 'A', 'color': 'red'}], {'0': 0}), ([{'name': 'A', 'font': ''}], {'0': 0}),
    ([{'name': 'A', 'font': 'bad\nfont'}], {'0': 0}),
    ([{'name': 'A', 'font_file': '../font.ttf'}], {'0': 0}),
    ([{'name': 'A', 'font_file': '..'}], {'0': 0}),
    ([{'name': 'A', 'font_file': 'C:\\font.ttf'}], {'0': 0}),
    ([{'name': 'A', 'unexpected': 1}], {'0': 0}),
    ([{'name': 'A'}], {}), ([{'name': 'A'}], {'0': True}),
    ([{'name': 'A'}], {'0': 1}), ([{'name': 'A'}], {'01': 0}),
    ([{'name': 'A'}], {'1': 0}),
])
def test_group_template_rejects_invalid_request_before_writing(store, project, groups, mapping):
    pid = project['id']
    project['template']['groupList'] = [{'name': 'used'}]
    store.write(project)
    store.save_page(pid, project['pages'][0]['id'], 0, [item(groupId=0)], 'used-group')
    previous = store.read(pid)
    root = store.directory(pid)
    files = {str(path): path.read_bytes() for path in root.rglob('*.json')}
    with pytest.raises(ValueError):
        store.replace_group_template(pid, previous['revision'], groups, mapping)
    assert {str(path): path.read_bytes() for path in root.rglob('*.json')} == files


def test_group_template_api_checks_busy_and_revision(store, project, monkeypatch):
    pid = project['id']
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    app = FastAPI()
    app.include_router(router(store, detector, 10_000_000))
    request = {'expected_revision': 0, 'groupList': [{'name': '新組'}], 'mapping': {}}
    with TestClient(app) as client:
        url = f'/api/prelayout/projects/{pid}/group-template'
        monkeypatch.setattr(detector, 'busy', lambda _pid: True)
        assert client.put(url, json=request).status_code == 409
        assert store.read(pid)['revision'] == 0
        monkeypatch.setattr(detector, 'busy', lambda _pid: False)
        assert client.put(url, json={**request, 'expected_revision': True}).status_code == 400
        result = client.put(url, json=request)
        assert result.status_code == 200 and result.json()['revision'] == 1
        assert client.put(url, json=request).status_code == 409


def test_group_template_manifest_failure_keeps_original_references(store, project, monkeypatch):
    pid = project['id']
    project['template']['groupList'] = [{'name': 'old'}]
    store.write(project)
    store.save_page(pid, project['pages'][0]['id'], 0, [item(groupId=0)], 'group-template-failure')
    before = store.read(pid)
    state_path = store.directory(pid) / before['pages'][0]['state']
    original = state_path.read_bytes()
    def fail(_project):
        raise OSError('manifest unavailable')
    monkeypatch.setattr(store, 'write', fail)
    with pytest.raises(OSError, match='manifest unavailable'):
        store.replace_group_template(pid, before['revision'], [{'name': 'A'}, {'name': 'B'}], {'0': 1})
    assert store.read(pid) == before
    assert state_path.read_bytes() == original


def test_preview_originals_and_clean_pairing(store, project):
    page = project['pages'][0]
    root = store.directory(project['id'])
    original = (root / 'originals' / '2.png').read_bytes()
    data, key = store.preview(project['id'], page['id'], 384)
    assert Image.open(io.BytesIO(data)).size == (288, 384)
    assert (root / 'originals' / '2.png').read_bytes() == original
    with pytest.raises(ValueError): store.clean_images(project['id'], [('2.png', picture((200, 200)))])
    assert store.read(project['id'])['pages'][0]['clean'] is None
    store.clean_images(project['id'], [('2.jpg', picture(fill='black'))])
    clean, clean_key = store.preview(project['id'], page['id'], 384, True)
    assert clean_key != key
    assert Image.open(io.BytesIO(clean)).getpixel((1, 1)) == (0, 0, 0)
    tile, _ = store.preview(project['id'], page['id'], 384, False, (0, 0, 100, 100))
    assert Image.open(io.BytesIO(tile)).size == (100, 100)


def test_archive_roundtrip_and_path_rejection(store, project):
    page = project['pages'][0]
    store.save_page(project['id'], page['id'], 0, [item(custom='kept')], 'a')
    store.preview(project['id'], page['id'])
    path = store.export_archive(project['id'])
    with zipfile.ZipFile(path) as archive:
        assert all('previews/' not in n for n in archive.namelist())
    imported = store.import_archive(path.read_bytes(), 10_000_000)
    path.unlink()
    assert imported['id'] != project['id']
    assert store.translation(imported['id']) == store.translation(project['id'])
    attack = io.BytesIO()
    with zipfile.ZipFile(attack, 'w') as archive: archive.writestr('prelayout/../../escape.txt', 'attack')
    with pytest.raises(ValueError): store.import_archive(attack.getvalue(), 10000)
    assert not (store.root / 'escape.txt').exists()


def test_measure_read_only_and_upstream_matching(store, project):
    page = project['pages'][0]; pid = project['id']; did = identifier('d')
    measure = {'pages': {'2.png': [{'xyxy_pixel': [120, 100, 180, 300], 'center_normalized': [.5, .5], 'font_size': 28.5, 'orientation': 'vertical', 'text_color': '#000000'}]}}
    path = store.directory(pid) / 'detections' / did / 'output' / 'measure.json'
    atomic_json(path, measure)
    project['detection_id'] = did; store.write(project)
    for p in project['pages']:
        atomic_json(path.parent / 'page-characters' / f'{p["id"]}.json', [])
    store.save_page(pid, page['id'], 0, [item()], 'a')
    assert store.page(pid, page['id'])['measure'] == measure['pages']['2.png']
    candidate = store.matches(pid)['data']['transMap']['2.png'][0]
    assert candidate['match_status'] == 'auto'
    assert candidate['font-size'] == 29
    assert json.loads(path.read_text()) == measure


def test_missing_models_and_gpu_gate(store, project, tmp_path, monkeypatch):
    monkeypatch.setenv('COMIC_PRELAYOUT_MODEL_ROOT', str(tmp_path / 'models'))
    monkeypatch.setenv('COMIC_PRELAYOUT_PYTHON', '')
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    assert not detector.availability()['methods']['ocr_aligned']
    assert not detector.availability()['methods']['fixed']
    with pytest.raises(ValueError, match='尚未安裝'):
        asyncio.run(detector.submit(project['id'], {}))
    assert detector.gate.owner is None
    app = FastAPI(); app.include_router(router(store, detector, 10_000_000))
    with TestClient(app) as client:
        prefix = f'/api/prelayout/projects/{project["id"]}'
        assert client.get(prefix).status_code == 200
        assert client.get(f'{prefix}/pages/{project["pages"][0]["id"]}').status_code == 200
        assert client.put(f'{prefix}/measure', json={}).status_code == 404
        assert client.patch(f'{prefix}/pages/{project["pages"][0]["id"]}/text', json={'items': [item()], 'expected_revision': 0, 'operation_id': 'a'}).status_code == 200
        assert client.get('/api/projects').status_code == 404
        exported = client.get(f'{prefix}/export/bt')
        assert exported.status_code == 200
        assert exported.headers['content-disposition'] == 'attachment; filename="Meo.json"'
        assert exported.json() == store.translation(project['id'])
        assert client.get(f'{prefix}/export/archive').status_code == 404


def install_measure(store, project):
    did = identifier('d'); pid = project['id']
    folder = store.directory(pid) / 'detections' / did
    measure = {'pages': {p['name']: [{'xyxy_pixel': [100, 100, 200, 300], 'center_normalized': [.5, .5], 'font_size': 32, 'orientation': 'vertical', 'text_color': 'white', 'text_has_stroke': True}] for p in project['pages']}}
    atomic_json(folder / 'output' / 'measure.json', measure)
    for p in project['pages']:
        atomic_json(folder / 'output' / 'page-measures' / f'{p["id"]}.json', measure['pages'][p['name']])
        atomic_json(folder / 'output' / 'page-characters' / f'{p["id"]}.json', [])
    atomic_json(folder / 'output' / 'complete.json', {'pages': [p['name'] for p in project['pages']]})
    atomic_json(folder / 'task.json', {'id': did, 'project_id': pid, 'state': 'completed', 'created_at': '2026-09-12T00:00:00Z', 'pid': None})
    record = store.read(pid); record['detection_id'] = did; store.write(record)
    return did, folder, measure


def test_matching_transaction_preserves_manual_and_rejects_stale(store, project):
    pid = project['id']; page = project['pages'][0]
    auto, manual = item(), item(match_status='manual')
    store.save_page(pid, page['id'], 0, [auto, manual], 'a')
    store.review_page(pid, page['id'], 1, True)
    did, folder, original_measure = install_measure(store, project)
    candidate = store.matches(pid)
    assert candidate['summary'] == {'manual': 1, 'automatic': 1}
    store.apply_matches(pid, candidate['project_revision'], {})
    assert 'reviewed_revision' not in store.page(pid, page['id'])
    saved = store.page(pid, page['id'])['items']
    assert saved[1]['rotation'] == manual['rotation']
    assert saved[1]['match_status'] == 'manual'
    assert saved[0]['_id'] == auto['_id']
    with pytest.raises(Conflict): store.apply_matches(pid, candidate['project_revision'], {})
    candidate = store.matches(pid)
    store.apply_matches(pid, candidate['project_revision'], {page['id']: [manual['_id']]})
    assert store.page(pid, page['id'])['items'][1]['match_status'] != 'manual'
    assert json.loads((folder / 'output' / 'measure.json').read_text()) == original_measure
    assert store.read(pid)['detection_id'] == did


def test_inpainted_publication_requires_all_pages_and_keeps_text(store, project):
    pid = project['id']; page = project['pages'][0]
    store.save_page(pid, page['id'], 0, [item(match_status='manual')], 'existing-edit')
    store.review_page(pid, page['id'], 1, True)
    did, folder, _ = install_measure(store, project)
    record = store.read(pid); record['detection_id'] = None; store.write(record)
    before = store.read(pid); text = store.translation(pid)
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    atomic_json(folder / 'output' / 'complete.json', {'pages': [p['name'] for p in project['pages']], 'inpainted': True})
    overlays = folder / 'output' / 'inpainted'; overlays.mkdir()
    save_overlay(Image.new('RGBA', (300, 400), '#506070'), overlays / '2.npz')
    with pytest.raises(ValueError, match='NPZ'): detector.publish(pid, did)
    assert store.read(pid) == before
    save_overlay(Image.new('RGBA', (300, 400), '#506070'), overlays / '10.npz')
    detector.publish(pid, did)
    result = store.read(pid)
    assert result['detection_id'] == did
    assert all(p['clean_kind'] == 'inpainted' and p['clean'] == f'detections/{did}/output/inpainted/{Path(p["name"]).stem}.npz' for p in result['pages'])
    assert not (store.directory(pid) / 'clean').exists()
    assert 'reviewed_revision' not in result['pages'][0]
    assert store.translation(pid) == text
    clean, clean_key = store.preview(pid, page['id'], 384, True)
    _, source_key = store.preview(pid, page['id'], 384, False)
    assert clean_key != source_key
    with Image.open(io.BytesIO(clean)) as image:
        assert max(abs(a - b) for a, b in zip(image.getpixel((0, 0)), (80, 96, 112))) <= 2


def test_reader_allows_save_but_prevents_deletion_and_excludes_unpublished(store, project):
    pid = project['id']; page = project['pages'][0]
    with store.reader(pid) as (snapshot, _):
        store.save_page(pid, page['id'], 0, [item()], 'a')
        assert snapshot['pages'][0]['revision'] == 0
        with pytest.raises(Conflict): store.delete(pid)
    did, folder, _ = install_measure(store, project)
    unfinished = store.directory(pid) / 'detections' / identifier('d')
    atomic_json(unfinished / 'task.json', {'state': 'detecting'})
    (folder / 'worker.log').write_text('local process paths')
    path = store.export_archive(pid)
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert f'prelayout/detections/{did}/output/measure.json' in names
        assert not any('worker.log' in name or unfinished.name in name for name in names)
        saved = json.loads(archive.read('prelayout/project.json'))
        assert saved['pages'][0]['revision'] == 1
    imported = store.import_archive(path.read_bytes(), 10_000_000)
    assert store.page(imported['id'], imported['pages'][0]['id'])['measure']
    path.unlink(); store.delete(pid)
    assert all(value['id'] != pid for value in store.list())


def test_invalid_roots_numeric_and_ids(tmp_path, store, project):
    from prelayout_core.data import read_json, validate_items
    for root in (tmp_path, tmp_path / 'projects', tmp_path / 'projects' / 'child'):
        with pytest.raises(ValueError): PrelayoutStore(root, forbidden=[tmp_path / 'projects'])
    for raw in ('{"x":NaN}', '{"x":1e999}', '{"x":-Infinity}'):
        with pytest.raises(ValueError): read_json(raw)
    values = validate_items([item(index=2), item(index=2), item()], 300, 400)
    assert len({value['index'] for value in values}) == 3
    assert values[0]['index'] == 2


def test_gpu_recovery_reservations():
    gate = ResourceGate(); assert gate.claim('repair')
    gate.retain('detector-a'); gate.retain('detector-b')
    assert not gate.claim('another')
    gate.release('repair'); assert gate.owner in {'detector-a', 'detector-b'}
    gate.release('detector-a'); assert gate.owner == 'detector-b'
    assert not gate.claim('another')
    gate.release('detector-b'); assert gate.claim('another')


def test_cancel_before_run_never_starts_process(store, project, monkeypatch):
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    monkeypatch.setattr(detector, 'availability', lambda: {'methods': {'ocr_aligned': True}})
    def forbidden(): raise AssertionError('ComfyUI should not be called for a queued cancellation')
    monkeypatch.setattr(detector, 'free_comfy', forbidden)
    async def scenario():
        record = await detector.submit(project['id'], {})
        assert detector.gate.owner == record['id']
        await detector.cancel(project['id'])
        await detector.tasks[project['id']]
        assert detector.status(project['id'])['state'] == 'cancelled'
        assert detector.gate.owner is None
    asyncio.run(scenario())


def test_completed_worker_recovered_and_invalid_publication_preserves_old(store, project, monkeypatch):
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    did, folder, _ = install_measure(store, project)
    detector.update(project['id'], did, state='publishing')
    monkeypatch.setattr(detector, 'process_alive', lambda record: False)
    asyncio.run(detector.start())
    assert detector.status(project['id'])['state'] == 'completed'
    other = identifier('d'); root = store.directory(project['id']) / 'detections' / other
    atomic_json(root / 'task.json', {'id': other, 'project_id': project['id'], 'created_at': '2026-09-13', 'state': 'detecting'})
    atomic_json(root / 'output' / 'complete.json', {'pages': [p['name'] for p in project['pages']]})
    atomic_json(root / 'output' / 'measure.json', {'pages': {}})
    asyncio.run(detector.start())
    assert detector.status(project['id'])['state'] == 'failed'
    assert store.read(project['id'])['detection_id'] == did
    assert json.loads((folder / 'task.json').read_text())['state'] == 'completed'


def test_source_hash_is_checked_before_worker_copy(store, project):
    from prelayout_core.worker import verify_sources
    root = store.directory(project['id']) / 'originals'
    verify_sources(project, root)
    (root / project['pages'][0]['name']).write_bytes(picture(fill='black'))
    with pytest.raises(ValueError, match='原圖已改變'): verify_sources(project, root)


def test_archive_reader_released_on_disconnect(store, project):
    from app.prelayout.api import ArchiveResponse
    lease = store.reader(project['id']); lease.__enter__()
    path = store.export_archive(project['id'])
    response = ArchiveResponse(path, lease)
    with pytest.raises(Conflict): store.delete(project['id'])
    async def receive(): return {'type': 'http.disconnect'}
    async def send(message):
        if message['type'] == 'http.response.body': raise RuntimeError('client disconnected')
    with pytest.raises(RuntimeError, match='disconnected'):
        asyncio.run(response({'type': 'http', 'method': 'GET', 'headers': [], 'extensions': {}}, receive, send))
    assert not path.exists()
    store.delete(project['id'])


def test_import_archive_rejects_duplicate_alias_and_foreign_binary(store, project):
    for name in ('prelayout//project.json', 'prelayout/detections/model.pt'):
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive: archive.writestr(name, b'invalid')
        with pytest.raises(ValueError): store.import_archive(output.getvalue(), 10000)
    with pytest.raises(ValueError): store.import_archive(b'not a zip', 10000)


def test_archive_validates_compact_measures_and_log_download_retains_source(store, project):
    did, folder, measure = install_measure(store, project)
    page = project['pages'][0]
    atomic_json(folder / 'output' / 'page-measures' / f'{page["id"]}.json', [])
    archive = store.export_archive(project['id'])
    with pytest.raises(ValueError, match='逐頁量測'):
        store.import_archive(archive.read_bytes(), 10_000_000)
    archive.unlink()
    atomic_json(folder / 'output' / 'page-measures' / f'{page["id"]}.json', measure['pages'][page['name']])
    archive = store.export_archive(project['id'])
    imported = store.import_archive(archive.read_bytes(), 10_000_000)
    archive.unlink()
    assert imported['detection_id'] != did
    assert store.page(imported['id'], page['id'])['measure'] == measure['pages'][page['name']]
    (folder / 'worker.log').write_text('synthetic log')
    app = FastAPI(); app.include_router(router(store, PrelayoutDetection(Settings(), store, ResourceGate()), 10_000_000))
    with TestClient(app) as client:
        response = client.get(f'/api/prelayout/projects/{project["id"]}/detections/{did}/log')
        assert response.status_code == 200 and response.content == b'synthetic log'
        assert (folder / 'worker.log').read_text() == 'synthetic log'
    store.delete(project['id'])


def test_per_page_measure_is_used_without_loading_whole_chapter(store, project, monkeypatch):
    did, folder, measure = install_measure(store, project)
    page = project['pages'][0]
    atomic_json(folder / 'output' / 'page-measures' / f'{page["id"]}.json', measure['pages'][page['name']])
    # A cached page remains self-contained; corrupting the aggregate proves it is not read here.
    (folder / 'output' / 'measure.json').write_bytes(b'not JSON')
    assert store.page(project['id'], page['id'])['measure'] == measure['pages'][page['name']]


def test_character_overlay_uses_accepted_ocr_and_matching_font_fit():
    from prelayout_core.characters import character_boxes
    chars = [{'bbox': [10, 20, 22, 32], 'width': 12, 'height': 12, 'line_index': 0,
              'character_index': i, 'status': 'accepted' if i != 1 else 'rejected', 'ocr_text': '測試'} for i in range(4)]
    ocr = {'pages': {'2.png': [{'source_block_index': 7, 'ocr_characters': chars, 'font_fit': {
        'character_results': [{'line_index': 0, 'character_index': i, 'accepted': i != 2,
                               'pixel_size': 22, 'estimated_pixel_size': 21.8} for i in range(3)]}}]}}
    result = character_boxes({}, ocr, '2.png', 'ocr_aligned')
    assert len(result) == 1 and result[0]['source_block_index'] == 7
    assert result[0]['estimated_font_size'] == 21.8 and result[0]['calculated_font_size'] == 22
    assert result[0]['bbox'] == [10, 20, 22, 32] and result[0]['width'] == 12
    assert 'ocr_text' not in result[0]
    assert character_boxes({}, {}, '2.png', 'ocr_aligned') == []


def test_character_overlay_legacy_order_invalid_boxes_and_method_selection():
    from prelayout_core.characters import character_boxes
    chars = [{'bbox': [30, 20, 42, 32], 'calculated_font_size': 22}, {'bbox': [10, 20, 22, 32], 'estimated_font_size': 23.25},
             {'bbox': [0, 0, 0, 10]}, {'bbox': [False, 0, 10, 10]}, {'bbox': ['x', 0, 10, 10]}]
    debug = {'font_size': {'2.png': [{'font_size_debug': {'orientation': 'horizontal'}, 'char_boxes': chars}]}}
    boxes = character_boxes(debug, {'pages': {'2.png': []}}, '2.png', 'single_char')
    assert [b['bbox'][0] for b in boxes] == [10, 30]
    assert [b['character_index'] for b in boxes] == [0, 1]
    assert boxes[0]['width'] == 12 and boxes[0]['height'] == 12
    assert boxes[0]['estimated_font_size'] == 23.25
    assert character_boxes(debug, {}, '2.png', 'ocr_aligned') == []


def test_character_overlay_cache_is_read_only_and_per_page(store, project):
    _, folder, measure = install_measure(store, project)
    output = folder / 'output'; page = project['pages'][0]
    debug = {'font_size': {p['name']: [{'char_boxes': [{'bbox': [10, 20, 22, 32], 'calculated_font_size': 22}]}] for p in project['pages']}}
    atomic_json(output / 'measure.debug.json', debug)
    for p in project['pages']:
        atomic_json(output / 'page-measures' / f'{p["id"]}.json', measure['pages'][p['name']])
    from prelayout_core.characters import character_pages
    for cid, values in character_pages(output, project['pages']).items():
        atomic_json(output / 'page-characters' / f'{cid}.json', values)
    before = store.read(project['id'])
    result = store.page(project['id'], page['id'])
    assert len(result['character_boxes']) == 1
    assert store.read(project['id']) == before and result['items'] == []
    assert json.loads((output / 'measure.debug.json').read_text()) == debug
    assert json.loads((output / 'measure.json').read_text()) == measure
    assert len(list((output / 'page-characters').glob('*.json'))) == len(project['pages'])
    (output / 'measure.debug.json').write_bytes(b'not JSON')
    (output / 'measure.json').write_bytes(b'not JSON')
    assert store.page(project['id'], page['id']) == result


def test_archive_validates_formal_characters_without_raw_debug(store, project):
    _, folder, _ = install_measure(store, project)
    page = project['pages'][0]
    path = folder / 'output' / 'page-characters' / f'{page["id"]}.json'
    atomic_json(path, [{'invalid': True}])
    archive = store.export_archive(project['id'])
    with pytest.raises(ValueError, match='單字框'):
        store.import_archive(archive.read_bytes(), 10_000_000)
    archive.unlink()
    chars = [{'bbox': [10, 20, 22, 32], 'width': 12, 'height': 12,
              'source_block_index': 0, 'line_index': 0, 'character_index': 0}]
    atomic_json(path, chars)
    archive = store.export_archive(project['id'])
    imported = store.import_archive(archive.read_bytes(), 10_000_000)
    archive.unlink()
    assert store.page(imported['id'], imported['pages'][0]['id'])['character_boxes'] == chars


@pytest.mark.skipif(os.name == 'nt', reason='POSIX signals; Windows Job Object equivalent below')
def test_live_recovery_process_group_keeps_gpu_until_children_exit(store, project):
    """An actual child ignoring TERM must not leave the gate free while still running."""
    import os
    import signal
    import subprocess
    import sys
    did = identifier('d')
    child_code = "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); print('ready',flush=True); time.sleep(60)"
    parent_code = "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c',sys.argv[1],'prelayout_core.worker',sys.argv[2]],stdout=subprocess.PIPE); p.stdout.readline(); print('ready',flush=True); time.sleep(60)"
    process = subprocess.Popen([sys.executable, '-c', parent_code, child_code, did, 'prelayout_core.worker'], start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    try:
        assert process.stdout.readline().strip() == 'ready'
        folder = store.directory(project['id']) / 'detections' / did
        record = {'id': did, 'project_id': project['id'], 'created_at': '2026-09-12', 'state': 'detecting'}
        atomic_json(folder / 'task.json', record)
        # Recover even if the web process died between spawning and persisting the PID.
        record = detector.status(project['id'], recover=True)
        assert record['pid'] == process.pid
        assert detector.process_alive(record, verify=True)
        async def scenario():
            await detector.start()
            assert detector.gate.owner == did
            cancelling = asyncio.create_task(detector.cancel(project['id']))
            await asyncio.sleep(.3)
            assert detector.gate.owner == did
            assert not detector.gate.claim('repair')
            await asyncio.wait_for(cancelling, 15)
            await asyncio.wait_for(detector.tasks[project['id']], 3)
            assert detector.gate.owner is None
            assert detector.status(project['id'])['state'] == 'cancelled'
            assert not detector.process_alive(record)
        asyncio.run(scenario())
    finally:
        if detector.process_alive({'id': did, 'pid': process.pid}, verify=True):
            try: os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        process.wait(timeout=5)


def test_preview_decode_does_not_hold_edit_lock(store, project, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    decoding, finish = threading.Event(), threading.Event()
    original = Image.Image.thumbnail
    def thumbnail(image, *args, **kwargs):
        decoding.set()
        assert finish.wait(5)
        return original(image, *args, **kwargs)
    monkeypatch.setattr(Image.Image, 'thumbnail', thumbnail)
    pid, page_id = project['id'], project['pages'][0]['id']
    with ThreadPoolExecutor(2) as pool:
        preview = pool.submit(store.preview, pid, page_id, 768)
        assert decoding.wait(2)
        try:
            save = pool.submit(store.save_page, pid, page_id, 0, [item()], 'during-decode')
            assert save.result(timeout=2)['revision'] == 1
        finally:
            finish.set()
        assert preview.result(timeout=2)[0]


@pytest.mark.parametrize('device', ['cuda', 'mps'])
@pytest.mark.parametrize('comfy_mode', ['managed', 'standalone'])
def test_real_worker_missing_models_fails_without_publishing(store, project, tmp_path, monkeypatch, device, comfy_mode):
    import sys
    monkeypatch.setenv('COMIC_PRELAYOUT_MODEL_ROOT', str(tmp_path / 'missing-models'))
    monkeypatch.setenv('COMIC_PRELAYOUT_PYTHON', sys.executable)
    monkeypatch.setenv('COMIC_PRELAYOUT_DEVICE', device)
    monkeypatch.setenv('COMIC_PRELAYOUT_COMFY_MODE', comfy_mode)
    detector = PrelayoutDetection(Settings(app_root=Path(__file__).resolve().parents[2]), store, ResourceGate())
    # Simulate assets disappearing between the lightweight availability check and worker startup.
    monkeypatch.setattr(detector, 'availability', lambda: {'methods': {'single_char': True}})
    comfy_calls = []
    monkeypatch.setattr(detector, 'free_comfy', lambda: comfy_calls.append(True))
    async def scenario():
        record = await detector.submit(project['id'], {'method': 'single_char', 'device': 'cpu'})
        assert record['device'] == device  # Requests cannot override the server GPU configuration.
        assert record['comfy_mode'] == comfy_mode
        await asyncio.wait_for(detector.tasks[project['id']], 15)
        state = detector.status(project['id'])
        assert state['state'] == 'failed'
        assert isinstance(state['pid'], int)
        assert not detector.process_alive(state)
        assert detector.gate.owner is None
        assert store.read(project['id'])['detection_id'] is None
        assert '缺少資產' in (detector.task_path(project['id'], record['id']).parent / 'worker.log').read_text(encoding='utf-8')
        assert bool(comfy_calls) == (device == 'cuda' and comfy_mode == 'managed')
    asyncio.run(scenario())



def test_device_defaults_to_cuda_and_rejects_cpu(store, project, monkeypatch):
    monkeypatch.delenv('COMIC_PRELAYOUT_DEVICE', raising=False)
    assert PrelayoutDetection(Settings(), store, ResourceGate()).device == 'cuda'
    monkeypatch.setenv('COMIC_PRELAYOUT_DEVICE', 'cpu')
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    assert not any(detector.availability()['methods'].values())
    with pytest.raises(ValueError, match='不自動降級 CPU'):
        asyncio.run(detector.submit(project['id'], {}))
    assert detector.gate.owner is None
    assert detector.status(project['id']) is None


def test_publish_cleanup_lists_only_prelayout_data_and_preserves_external_assets(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    data, models = tmp_path / 'data', tmp_path / 'models'
    models.mkdir(); (models / 'asset.pt').write_bytes(b'synthetic model sentinel')
    prelayout = tmp_path / 'independent-prelayout'
    (prelayout / 'projects').mkdir(parents=True); (prelayout / 'preferences').mkdir()
    (prelayout / 'prelayout-test.zip').write_bytes(b'synthetic archive')
    env = {**os.environ, 'COMIC_PRELAYOUT_DATA_ROOT': str(prelayout), 'COMIC_PRELAYOUT_MODEL_ROOT': str(models)}
    command = [sys.executable, str(Path(__file__).resolve().parents[2] / 'deploy' / 'prepublish_clean.py'), '--data-root', str(data), '--comfy-root', str(tmp_path / 'comfy')]
    result = subprocess.run(command, env=env, text=True, capture_output=True, check=True)
    assert 'DRY-RUN' in result.stdout and str(prelayout / 'projects') in result.stdout
    assert (prelayout / 'projects').exists() and str(models) not in result.stdout
    subprocess.run(command + ['--apply'], env=env, text=True, capture_output=True, check=True)
    assert not (prelayout / 'projects').exists()
    assert (models / 'asset.pt').read_bytes() == b'synthetic model sentinel'


def test_labelplus_import_auto_matches_completed_detection_only_imported_pages(store, project):
    pid = project['id']; page, untouched = project['pages']; did = identifier('d')
    store.save_page(pid, untouched['id'], 0, [item(match_status='manual')], 'manual')
    project = store.read(pid)
    measure = {'pages': {page['name']: [{'xyxy_pixel': [120, 100, 180, 300],
               'center_normalized': [.5, .5], 'font_size': 28.5, 'orientation': 'vertical'}]}}
    path = store.directory(pid) / 'detections' / did / 'output' / 'measure.json'
    atomic_json(path, measure)
    project['detection_id'] = did; store.write(project)
    for p in project['pages']:
        atomic_json(path.parent / 'page-characters' / f'{p["id"]}.json', [])
    before = store.page(pid, untouched['id'])
    raw = '1, 0\n-\n對話\n-\n備註\n>>>>>>>>[2.jpg]<<<<<<<<\n----------------[1]----------------[0.5,0.5,1]\n譯文\n'.encode()
    store.import_translation(pid, raw, 'labelplus', project['revision'])
    assert not store.page(pid, page['id'])['items']
    result = store.import_translation(pid, raw, 'labelplus', project['revision'], True)
    imported = store.page(pid, page['id'])['items'][0]
    assert imported['match_status'] == 'auto'
    assert imported['font-size'] == 29
    assert imported['text'] == '譯文'
    assert result['revision'] == project['revision'] + 1
    assert store.page(pid, untouched['id']) == before
    assert json.loads(path.read_text()) == measure


def test_selected_font_preserved_through_save_reload_and_json_export(store, project):
    pid = project['id']
    for page, name in zip(project['pages'], ['NotoSansCJKjp-Medium', 'Helvetica-Bold']):
        store.save_page(pid, page['id'], 0, [item(font=name)], 'font-' + page['id'])
        assert store.page(pid, page['id'])['items'][0]['font'] == name
    exported = store.translation(pid)
    for page, name in zip(project['pages'], ['NotoSansCJKjp-Medium', 'Helvetica-Bold']):
        assert exported['transMap'][page['name']][0]['font'] == name
    store.import_translation(pid, json.dumps(exported).encode(), 'bt', store.read(pid)['revision'], True)
    assert store.translation(pid)['transMap'] == exported['transMap']


def test_comfy_mode_defaults_managed_and_rejects_invalid(store, monkeypatch):
    monkeypatch.delenv('COMIC_PRELAYOUT_COMFY_MODE', raising=False)
    assert PrelayoutDetection(Settings(), store, ResourceGate()).comfy_mode == 'managed'
    for value in ('', 'automatic', 'false', 'standalon'):
        monkeypatch.setenv('COMIC_PRELAYOUT_COMFY_MODE', value)
        with pytest.raises(ValueError, match='managed 或 standalone'):
            PrelayoutDetection(Settings(), store, ResourceGate())



@pytest.mark.skipif(os.name != 'nt', reason='Windows kernel Job Object integration')
@pytest.mark.parametrize('parent_exits', [False, True])
@pytest.mark.parametrize('persisted_pid', [False, True])
def test_windows_job_recovery_and_cancel_waits_for_whole_tree(store, project, parent_exits, persisted_pid):
    """A generic child stays in the UUID job after its worker and Web handles exit."""
    import subprocess
    import sys
    import psutil
    from prelayout_core.windows_job import WindowsJob
    did = identifier('d')
    job = WindowsJob.create(did)
    code = '''import subprocess,sys,time
from prelayout_core.windows_job import WindowsJob, start_guard
with WindowsJob.open(sys.argv[1]) as job:
    job.assign_current()
    start_guard(sys.argv[1])
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(child.pid, flush=True)
    if sys.argv[2] == 'False': time.sleep(60)
'''
    env = os.environ.copy()
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])
    # The exact module and task arguments simulate only the pre-model bootstrap.
    # Windows venv redirectors add their own kill-on-close job. Use the real
    # interpreter here so parent exit actually leaves live orphans to recover.
    process = subprocess.Popen([sys._base_executable, '-c', code, did, str(parent_exits), 'prelayout_core.worker', '--task-id', did],
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    child_pid = None
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    try:
        line = process.stdout.readline().strip()
        assert line, process.stderr.read() if process.poll() is not None else 'worker did not start'
        child_pid = int(line)
        created = psutil.Process(process.pid).create_time() if not parent_exits else None
        if parent_exits:
            assert process.wait(timeout=5) == 0
        folder = store.directory(project['id']) / 'detections' / did
        record = {'id': did, 'project_id': project['id'], 'created_at': '2026-10-15', 'state': 'detecting'}
        if persisted_pid:
            record.update(pid=process.pid, process_created_at=created)
        atomic_json(folder / 'task.json', record)
        job.close()  # Simulate Web crashing: named job survives through its members.
        assert detector.process_alive(record, verify=True)
        async def scenario():
            await detector.start()
            assert detector.gate.owner == did
            assert not detector.gate.claim('repair')
            assert detector.status(project['id'])['state'] == 'recovery_required'
            await detector.cancel(project['id'])
            await asyncio.wait_for(detector.tasks[project['id']], 5)
            assert not detector.process_alive(record)
            assert detector.gate.owner is None
            assert detector.status(project['id'])['state'] == 'cancelled'
        asyncio.run(scenario())
        assert not psutil.pid_exists(child_pid)
    finally:
        remaining = WindowsJob.open(did)
        if remaining:
            with remaining:
                remaining.terminate()
        job.close()
        process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()



@pytest.mark.skipif(os.name != 'nt', reason='Windows process identity and conservative recovery')
def test_windows_inspection_failure_keeps_gpu_and_never_kills_pid(store, project, monkeypatch):
    from prelayout_core.windows_job import WindowsJob
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    did = identifier('d')
    record = {'id': did, 'project_id': project['id'], 'pid': os.getpid(), 'created_at': '2026-10-15', 'state': 'detecting'}
    atomic_json(detector.task_path(project['id'], did), record)
    def denied(*args): raise PermissionError('synthetic job access denial')
    with monkeypatch.context() as patch:
        patch.setattr(WindowsJob, 'open', denied)
        assert detector.process_alive(record)
        assert not detector.process_alive(record, verify=True)
        async def scenario():
            await detector.start()
            assert detector.gate.owner == did
            with pytest.raises(Conflict, match='保留 GPU'):
                await detector.cancel(project['id'])
            assert detector.gate.owner == did
            detector.tasks[project['id']].cancel()
            await asyncio.gather(detector.tasks[project['id']], return_exceptions=True)
            assert detector.gate.owner == did
        asyncio.run(scenario())
    # A stale PID belonging to this unrelated pytest process is never terminated.
    assert not detector.process_alive(record)
    asyncio.run(detector.cancel(project['id']))



@pytest.mark.skipif(os.name != 'nt', reason='Windows venv redirector and guard exit integration')
@pytest.mark.parametrize('root_environment', ['venv', 'base'])
def test_windows_venv_worker_guard_exits_after_last_real_member(root_environment):
    import subprocess
    import sys
    import time
    from prelayout_core.windows_job import WindowsJob
    did = identifier('d')
    job = WindowsJob.create(did)
    env = os.environ.copy()
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])
    code = '''import sys,time
from prelayout_core.windows_job import WindowsJob,start_guard
sys.executable = sys.argv[2]
with WindowsJob.open(sys.argv[1]) as job:
    job.assign_current()
    guard = start_guard(sys.argv[1])
    print(guard.pid, flush=True)
    time.sleep(.3)
'''
    # Also isolate a surviving venv guard from the outer venv redirector's own
    # kill-on-close behavior: with the base root, the old launcher pair hangs.
    executable = sys.executable if root_environment == 'venv' else sys._base_executable
    process = subprocess.Popen([executable, '-c', code, did, sys.executable], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip().isdigit()
        job.close()  # Web handle gone; worker and guard must finish independently.
        assert process.wait(timeout=5) == 0, process.stderr.read()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            remaining = WindowsJob.open(did)
            if remaining is None:
                break
            remaining.close()
            time.sleep(.05)
        else:
            pytest.fail('Guard kept the named job alive after the worker exited')
    finally:
        remaining = WindowsJob.open(did)
        if remaining:
            with remaining:
                remaining.terminate()
        job.close()
        process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()



@pytest.mark.skipif(os.name != 'nt', reason='Windows PID reuse check')
def test_windows_handoff_rejects_reused_pid(store, monkeypatch):
    import psutil
    detector = PrelayoutDetection(Settings(), store, ResourceGate())
    did = identifier('d')
    class Reused:
        pid = 12345
        info = {'name': 'python.exe'}
        def cmdline(self): return ['python.exe', '-m', 'prelayout_core.worker', '--task-id', did]
        def create_time(self): return 200.0
    monkeypatch.setattr(psutil, 'process_iter', lambda *args: [Reused()])
    assert detector.windows_workers({'id': did, 'pid': 12345, 'process_created_at': 100.0}) == []
    assert len(detector.windows_workers({'id': did, 'pid': 12345, 'process_created_at': 200.0})) == 1


def test_nested_annotations_roundtrip_replacement_and_removal(store):
    path = Path(__file__).resolve().parents[2] / 'frontend/tests/fixtures/annotations-Meo.json'
    raw = json.loads(path.read_text())
    source = raw['transMap']['1.png']
    source[0]['customStyles']['future'] = {'keep': True}
    project = store.create('標註', [('1.png', picture((1000, 1000)))])
    pid, page = project['id'], project['pages'][0]['id']
    store.import_translation(pid, json.dumps(raw).encode(), 'bt', 0, True)
    def exported():
        return store.translation(pid)['transMap']['1.png']
    assert [(x['text'], x.get('customStyles')) for x in exported()] == [
        (x['text'], x.get('customStyles')) for x in source]
    key = {'page_id': page, 'item_id': store.page(pid, page)['items'][0]['_id']}
    store.apply_text_replacements(pid, '這就是', '😀', store.read(pid)['revision'], [key], 'apply-marks')
    assert exported()[0]['customStyles']['annotations'][1]['start'] == 2
    store.undo_text_replacement(pid, 'apply-marks', store.read(pid)['revision'], 'undo-marks')
    assert exported()[0]['customStyles'] == source[0]['customStyles']
    del source[0]['customStyles']
    store.import_translation(pid, json.dumps(raw).encode(), 'bt', store.read(pid)['revision'], True)
    assert 'customStyles' not in exported()[0]


def test_replacement_undo_guards_new_marks(store, project):
    pid, page = project['id'], project['pages'][0]['id']
    original = item()
    store.save_page(pid, page, 0, [original], 'save-original')
    store.apply_text_replacements(pid, '測試', '測', store.read(pid)['revision'],
                                  [{'page_id': page, 'item_id': original['_id']}], 'apply-1')
    state = store.page(pid, page)
    state['items'][0]['customStyles'] = {'annotations': [{'type': 'emphasis', 'start': 0, 'end': 1}]}
    store.save_page(pid, page, state['revision'], state['items'], 'save-mark')
    assert not store.latest_text_replacement(pid)['can_undo']
    with pytest.raises(Conflict, match='標註已變更'):
        store.undo_text_replacement(pid, 'apply-1', store.read(pid)['revision'], 'undo-1')
