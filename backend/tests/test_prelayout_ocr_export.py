import copy
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.prelayout.api import router
from app.prelayout.store import PrelayoutStore, atomic_json
from prelayout_core.data import identifier, parse_translation, validate_items
from prelayout_core.ocr_export import ocr_labelplus, ocr_translation, validate_ocr_output


@pytest.fixture
def source(tmp_path):
    image = io.BytesIO()
    Image.new('RGB', (300, 400), 'white').save(image, 'PNG')
    store = PrelayoutStore(tmp_path / 'prelayout')
    project = store.create('OCR 測試', [('10.png', image.getvalue()), ('2.png', image.getvalue())])
    pid, did = project['id'], identifier('d')
    first, second = project['pages']
    blocks = [{'source_block_index': index, 'xyxy_pixel': [10, 20, 80, 150],
               'center_normalized': [.2 + index / 10, .4], 'font_size': 24 + index,
               'orientation': 'horizontal' if index == 1 else 'vertical',
               'text_color': 'white' if index == 1 else 'black', 'text_has_stroke': index == 1}
              for index in (2, 0, 1)]
    measure = {'pages': {first['name']: blocks, second['name']: []}}
    texts = {0: '今日', 1: '一行\n二行', 2: ''}
    raw = {'ocr_engine': 'charspot_small', 'device': 'cuda', 'pages': {
        first['name']: [{**copy.deepcopy(block), 'center_normalized': [.9, .9],
                         'font_size': 90, 'measure_item_index': position,
                         'ocr_text': texts[block['source_block_index']], 'ocr_characters': []}
                        for position, block in reversed(list(enumerate(blocks)))], second['name']: []}}
    folder = store.directory(pid) / 'detections' / did
    output = folder / 'output'
    task = {'id': did, 'project_id': pid, 'state': 'completed', 'options': {'method': 'ocr_aligned'},
            'pages': [{key: page[key] for key in ('id', 'name', 'width', 'height', 'sha256')}
                      for page in project['pages']]}
    atomic_json(folder / 'task.json', task)
    atomic_json(output / 'complete.json', {'pages': [page['name'] for page in project['pages']]})
    atomic_json(output / 'measure.json', measure)
    atomic_json(output / 'measure_ocr.json', raw)
    for page in project['pages']:
        atomic_json(output / 'page-measures' / f'{page["id"]}.json', measure['pages'][page['name']])
        atomic_json(output / 'page-characters' / f'{page["id"]}.json', [])
    project['detection_id'] = did
    store.write(project)
    app = FastAPI()
    app.include_router(router(store, None, 10_000_000))
    return store, project, output, raw, measure, TestClient(app)


def test_ocr_exports_round_trip_all_blocks_and_pages_without_mutating_source(source):
    store, project, output, raw, measure, client = source
    root = store.directory(project['id'])
    before = {path.relative_to(root): path.read_bytes() for path in root.rglob('*') if path.is_file()}
    base = f'/api/prelayout/projects/{project["id"]}/export/'
    response = client.get(base + 'ocr-meo')
    assert response.status_code == 200
    assert response.headers['Content-Disposition'] == 'attachment; filename="OCR_Meo.json"'
    assert response.headers['Cache-Control'] == 'no-store'
    meo = parse_translation(response.content, 'bt')
    assert list(meo['transMap']) == ['2.png', '10.png']
    assert meo['transMap']['10.png'] == []
    items = meo['transMap']['2.png']
    assert [item['index'] for item in items] == [1, 2, 3]
    assert [item['source_block_index'] for item in items] == [0, 1, 2]
    assert [item['text'] for item in items] == ['今日', '一行\n二行', '']
    assert all(item['text'] == item['ocr_text'] and '_id' not in item for item in items)
    assert [item['font-size'] for item in items] == [24, 25, 26]
    assert items[0]['x'] == .2 and items[0]['y'] == .4
    assert items[1]['orientation'] == 'horizontal'
    assert items[1]['color'] == '#FFFFFF' and items[1]['stroke-color'] == '#000000'
    assert items[1]['stroke-weight'] == 4
    assert len(validate_items(items, 300, 400)) == 3
    lp = client.get(base + 'ocr-lp')
    assert lp.status_code == 200 and lp.headers['Content-Type'].startswith('text/plain')
    parsed = parse_translation(lp.content, 'labelplus')
    assert list(parsed['transMap']) == ['2.png', '10.png']
    assert parsed['transMap']['10.png'] == []
    assert [(item['text'], item['x'], item['y'], item['groupId']) for item in parsed['transMap']['2.png']] == [
        (item['text'], item['x'], item['y'], 0) for item in items]
    assert not any(item['text'].endswith('\n') for item in items)
    assert before == {path.relative_to(root): path.read_bytes() for path in root.rglob('*') if path.is_file()}


def test_old_detection_missing_ocr_has_explicit_rerun_message(source):
    store, project, output, _, _, client = source
    (output / 'measure_ocr.json').unlink()
    for endpoint in ('ocr-lp', 'ocr-meo'):
        response = client.get(f'/api/prelayout/projects/{project["id"]}/export/{endpoint}')
        assert response.status_code == 400
        assert '重新執行' in response.json()['detail']


def test_reliable_ctd_lines_export_the_same_internal_breaks_in_both_formats(source):
    _, project, output, raw, _, client = source
    block = next(item for item in raw['pages']['2.png'] if item['source_block_index'] == 0)
    block.update(ocr_line_method='ctd_character_boxes', ocr_lines=[
        {'line_index': 4, 'ocr_text': '今'}, {'line_index': 2, 'ocr_text': '日'}])
    atomic_json(output / 'measure_ocr.json', raw)
    base = f'/api/prelayout/projects/{project["id"]}/export/'
    meo = client.get(base + 'ocr-meo').json()['transMap']['2.png'][0]
    lp = parse_translation(client.get(base + 'ocr-lp').content, 'labelplus')['transMap']['2.png'][0]
    assert meo['text'] == meo['ocr_text'] == lp['text'] == '今\n日'
    assert json.loads((output / 'measure_ocr.json').read_bytes())['pages']['2.png'] == raw['pages']['2.png']
    assert block['ocr_text'] == '今日'


@pytest.mark.parametrize('lines', [
    [], [{'line_index': 0, 'ocr_text': '違う文字'}],
    [{'line_index': 0, 'ocr_text': '今'}, {'line_index': 0, 'ocr_text': '日'}],
    [{'line_index': 0, 'ocr_text': '今\n日'}],
])
def test_corrupted_ctd_lines_are_rejected_before_export(source, lines):
    _, project, output, raw, _, client = source
    block = next(item for item in raw['pages']['2.png'] if item['source_block_index'] == 0)
    block.update(ocr_line_method='ctd_character_boxes', ocr_lines=lines)
    atomic_json(output / 'measure_ocr.json', raw)
    response = client.get(f'/api/prelayout/projects/{project["id"]}/export/ocr-meo')
    assert response.status_code == 400 and 'OCR' in response.json()['detail']


def test_legacy_line_records_keep_the_original_text_without_a_new_method_marker(source):
    _, project, _, raw, measure, _ = source
    block = next(item for item in raw['pages']['2.png'] if item['source_block_index'] == 0)
    block['ocr_lines'] = [{'line_index': 0, 'ocr_text': '旧データ'}]
    assert ocr_translation(raw, measure, project['pages'])['transMap']['2.png'][0]['text'] == '今日'


def missed_lines(source, boxes, text='甲乙丙丁', source_line_count=1, persist=True):
    _, _, output, raw, measure, _ = source
    recognized = next(item for item in raw['pages']['2.png'] if item['source_block_index'] == 0)
    measured = next(item for item in measure['pages']['2.png'] if item['source_block_index'] == 0)
    measured.update(source_line_count=source_line_count, orientation='horizontal')
    if source_line_count is None:
        measured.pop('source_line_count')
    recognized.update(ocr_text=text, source_line_count=source_line_count,
                      ocr_line_method='ctd_character_boxes',
                      ocr_lines=[{'line_index': 0, 'ocr_text': text}],
                      ocr_characters=[{'ocr_text': char, 'model_bbox': box, 'status': 'accepted'}
                                      for char, box in zip(text, boxes)])
    if persist:
        atomic_json(output / 'measure.json', measure)
        atomic_json(output / 'measure_ocr.json', raw)
    return recognized, measured


MERGED_COLUMNS = [[84, 88, 109, 112], [84, 117, 108, 139],
                  [41, 86, 68, 114], [43, 114, 66, 142]]


@pytest.mark.parametrize('boxes, orientation', [
    (MERGED_COLUMNS, 'vertical'),
    ([[10, 10, 30, 30], [34, 10, 54, 30], [10, 50, 30, 70], [34, 50, 54, 70]], 'horizontal'),
])
def test_export_recovers_uniform_lines_merged_by_ctd_without_rewriting_ocr(source, boxes, orientation):
    store, project, output, _, _, client = source
    recognized, measured = missed_lines(source, boxes)
    before = (output / 'measure_ocr.json').read_bytes()
    base = f'/api/prelayout/projects/{project["id"]}/export/'
    response = client.get(base + 'ocr-meo')
    assert response.status_code == 200
    item = response.json()['transMap']['2.png'][0]
    lp = parse_translation(client.get(base + 'ocr-lp').content, 'labelplus')['transMap']['2.png'][0]
    assert item['text'] == item['ocr_text'] == lp['text'] == '甲乙\n丙丁'
    assert item['orientation'] == orientation
    assert measured['orientation'] == 'horizontal' and recognized['ocr_text'] == '甲乙丙丁'
    assert (output / 'measure_ocr.json').read_bytes() == before
    assert store.translation(project['id'])['transMap']['2.png'] == []


@pytest.mark.parametrize('boxes', [
    [[10, 10, 30, 30], [34, 10, 54, 30], [58, 10, 78, 30], [82, 10, 102, 30]],
    [MERGED_COLUMNS[0], MERGED_COLUMNS[2], MERGED_COLUMNS[1], MERGED_COLUMNS[3]],
    [[10, 10, 30, 30], [35, 35, 55, 55], [60, 60, 80, 80], [85, 85, 105, 105]],
    [[10, 10, 30, 30], [10, 34, 30, 54], [10, 58, 30, 78], [50, 10, 70, 30]],
    [[84, 88, 109, 112], [84, 117, 108, 139], [41, 86, 46, 91], [43, 114, 48, 119]],
    [[float('nan'), 88, 109, 112], *MERGED_COLUMNS[1:]],
    [[384, 88, 409, 112], [384, 117, 408, 139], [341, 86, 368, 114], [343, 114, 366, 142]],
])
def test_uncertain_merged_line_geometry_keeps_whole_ocr(source, boxes):
    _, project, _, raw, measure, _ = source
    missed_lines(source, boxes, persist=False)
    item = ocr_translation(raw, measure, project['pages'])['transMap']['2.png'][0]
    assert item['text'] == '甲乙丙丁' and item['orientation'] == 'horizontal'


@pytest.mark.parametrize('count', [None, 0, 2])
def test_glyph_band_fallback_only_changes_orientation_for_single_ctd_line(source, count):
    _, project, _, raw, measure, _ = source
    missed_lines(source, MERGED_COLUMNS, source_line_count=count)
    item = ocr_translation(raw, measure, project['pages'])['transMap']['2.png'][0]
    assert item['text'] == '甲乙丙丁' and item['orientation'] == 'horizontal'


def test_export_recovers_break_with_multiple_ctd_lines(source):
    _, project, _, raw, measure, _ = source
    _, measured = missed_lines(source, MERGED_COLUMNS, source_line_count=2, persist=False)
    measured['orientation'] = 'vertical'
    item = ocr_translation(raw, measure, project['pages'])['transMap']['2.png'][0]
    assert item['text'] == '甲乙\n丙丁' and item['orientation'] == 'vertical'


def test_export_preserves_confirmed_boundary_when_glyph_geometry_disagrees(source):
    _, project, _, raw, measure, _ = source
    recognized, measured = missed_lines(source, MERGED_COLUMNS, source_line_count=2, persist=False)
    measured['orientation'] = 'vertical'
    recognized['ocr_confirmed_breaks'] = [1]
    item = ocr_translation(raw, measure, project['pages'])['transMap']['2.png'][0]
    assert item['text'] == '甲\n乙丙丁'


def test_existing_confirmed_ctd_line_breaks_take_precedence_over_glyph_bands(source):
    _, project, _, raw, measure, _ = source
    recognized, _ = missed_lines(source, MERGED_COLUMNS)
    recognized['ocr_lines'] = [{'line_index': 0, 'ocr_text': '甲'}, {'line_index': 1, 'ocr_text': '乙丙丁'}]
    item = ocr_translation(raw, measure, project['pages'])['transMap']['2.png'][0]
    assert item['text'] == '甲\n乙丙丁' and item['orientation'] == 'horizontal'


@pytest.mark.parametrize('damage', ['page', 'duplicate', 'missing', 'text', 'index', 'chars'])
def test_ocr_export_rejects_incomplete_or_mismatched_results(source, damage):
    _, project, output, raw, measure, client = source
    name = project['pages'][0]['name']
    if damage == 'page':
        raw['pages'].pop(name)
    elif damage == 'duplicate':
        raw['pages'][name][1]['source_block_index'] = raw['pages'][name][0]['source_block_index']
    elif damage == 'missing':
        raw['pages'][name].pop()
    elif damage == 'text':
        raw['pages'][name][0]['ocr_text'] = None
    elif damage == 'index':
        raw['pages'][name][0]['measure_item_index'] = 0
    else:
        raw['pages'][name][0]['ocr_characters'] = None
    atomic_json(output / 'measure_ocr.json', raw)
    response = client.get(f'/api/prelayout/projects/{project["id"]}/export/ocr-meo')
    assert response.status_code == 400 and 'OCR' in response.json()['detail']


@pytest.mark.parametrize('damage', ['task', 'project', 'source', 'complete'])
def test_export_checks_published_task_identity(source, damage):
    _, project, output, _, _, client = source
    task_path = output.parent / 'task.json'
    task = json.loads(task_path.read_bytes())
    if damage == 'task':
        task['state'] = 'calibrating'
    elif damage == 'project':
        task['project_id'] = identifier('pl')
    elif damage == 'source':
        task['pages'][0]['sha256'] = 'wrong'
    else:
        atomic_json(output / 'complete.json', {'pages': []})
    atomic_json(task_path, task)
    response = client.get(f'/api/prelayout/projects/{project["id"]}/export/ocr-lp')
    assert response.status_code == 400


def test_retained_ocr_survives_project_archive_and_import(source):
    store, project, _, raw, _, _ = source
    archive = store.export_archive(project['id'])
    imported = store.import_archive(archive.read_bytes(), 10_000_000)
    assert store.ocr_translation(imported['id']) == store.ocr_translation(project['id'])
    imported_raw = store.directory(imported['id']) / 'detections' / imported['detection_id'] / 'output/measure_ocr.json'
    assert json.loads(imported_raw.read_bytes()) == raw


def test_labelplus_rejects_reserved_markers_without_changing_meo(source):
    _, project, _, raw, measure, _ = source
    raw['pages'][project['pages'][0]['name']][0]['ocr_text'] = '----------------[偽標記]'
    data = ocr_translation(raw, measure, project['pages'])
    with pytest.raises(ValueError, match='分隔標記'):
        ocr_labelplus(data)


def test_ocr_validation_happens_before_worker_cleanup(tmp_path):
    from prelayout_core.worker import finalize_output

    pages = [{'id': 'p1', 'name': '1.png', 'width': 10, 'height': 10}]
    atomic_json(tmp_path / 'measure.json', {'pages': {'1.png': [
        {'source_block_index': 0, 'xyxy_pixel': [0, 0, 5, 5]}]}})
    atomic_json(tmp_path / 'measure.debug.json', {'font_size': {'1.png': []}})
    atomic_json(tmp_path / 'measure_ocr.json', {'pages': {'1.png': []}})
    progressing = tmp_path / 'progressing'
    progressing.mkdir()
    with pytest.raises(ValueError, match='文字框不一致'):
        finalize_output(tmp_path, {'pages': pages, 'options': {'method': 'ocr_aligned'}})
    assert progressing.is_dir()
    assert (tmp_path / 'measure.debug.json').is_file()
    assert (tmp_path / 'measure_ocr.json').is_file()
