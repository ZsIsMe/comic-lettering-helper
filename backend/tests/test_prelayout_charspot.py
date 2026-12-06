"""CharSpot geometry and calibration contracts without model dependencies."""
from pathlib import Path
import importlib.util
import json

import numpy as np
import pytest
from PIL import Image


@pytest.fixture
def adapter():
    from prelayout_core import charspot
    return charspot


@pytest.mark.parametrize('orientation', ['vertical', 'horizontal'])
def test_original_ctd_crop_preserves_geometry_and_detection_score(adapter, tmp_path, monkeypatch, orientation):
    images = tmp_path / 'images'
    masks = images / 'ctd/progressing/mask'
    masks.mkdir(parents=True)
    image = np.full((80, 100, 3), 255, dtype=np.uint8)
    image[18:29, 20:27] = 0
    Image.fromarray(image).save(images / '1.png')
    mask = np.zeros((80, 100), dtype=np.uint8)
    mask[18:29, 20:27] = 255
    Image.fromarray(mask).save(masks / '1.png')
    (masks.parent / 'block_map.json').write_text(json.dumps({'blockMap': {'1.png': [
        {'source_block_index': 7, 'xyxy_pixel': [10, 10, 35, 40]},
    ]}}))
    calls = []

    class Model:
        def read(self, crop):
            # Padding places the original crop origin at (2,2). The enlarged
            # placement rectangle in measure must not be used as OCR input.
            assert crop.shape == (46, 41, 3)
            assert crop[16:27, 18:25].max() == 0
            calls.append(crop.shape)
            return {'text': '大', 'chars': [
                {'char': '大', 'box': [16, 14, 28, 30], 'score': .1},
                {'char': '空', 'box': [0, 0, 2, 2], 'score': .99},
                {'char': '外', 'box': [200, 0, 210, 10], 'score': .99},
            ]}

    monkeypatch.setattr(adapter, 'load_model', lambda models, device: Model())
    measure = {'pages': {'1.png': [{'source_block_index': 7, 'xyxy_pixel': [0, 0, 100, 80],
                                  'orientation': orientation, 'font_size': 24}]}}
    progress = []
    output = adapter.run_charspot(images, measure, tmp_path, 'cpu', lambda *args: progress.append(args))

    assert calls == [(46, 41, 3)]
    assert progress == [(1, 1)]
    assert output['device'] == 'cpu'
    item = output['pages']['1.png'][0]
    assert item['measure_item_index'] == 0
    assert item['source_block_index'] == 7
    assert item['orientation'] == orientation
    char = item['ocr_characters'][0]
    assert char['bbox'] == [20, 18, 27, 29]
    assert char['width'] == 7 and char['height'] == 11
    assert char['detection_score'] == .1 and char['status'] == 'accepted'
    assert 'ocr_probability' not in char
    assert item['ocr_characters'][1]['status'] == 'no_ink'
    assert item['ocr_characters'][2]['status'] == 'invalid_model_box'
    assert measure['pages']['1.png'][0].get('ocr_characters') is None


def test_missing_original_ctd_boxes_fail_before_using_placement_rectangle(adapter, tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, 'load_model', lambda *args: pytest.fail('loaded model'))
    with pytest.raises(FileNotFoundError, match='block_map'):
        adapter.run_charspot(tmp_path, {'pages': {}}, tmp_path, 'cpu')


def test_charspot_device_is_explicit(adapter, tmp_path):
    with pytest.raises(ValueError, match='cpu'):
        adapter.load_model(tmp_path, 'mps')


def test_charspot_calibration_retains_geometry_and_distinct_provenance(monkeypatch, tmp_path):
    monkeypatch.setenv('COMIC_PRELAYOUT_MODEL_ROOT', str(tmp_path))
    path = Path(__file__).parents[1] / 'prelayout_core/vendor/font_size_calibration.py'
    spec = importlib.util.spec_from_file_location('charspot_calibration_test', path)
    calibration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(calibration)
    font = tmp_path / 'fixture.otf'
    font.write_bytes(b'cached ratios only')
    metrics = tmp_path / 'metrics.json'
    metrics.write_text(json.dumps({'schema_version': 1, 'metrics': {'units': 'reference_pixel_ratio'},
                                   'glyphs': {'大': [.8, .8]}}))
    sample = {'line_index': 0, 'character_index': 0, 'ocr_text': '大', 'bbox': [10, 20, 34, 44],
              'width': 24, 'height': 24, 'detection_score': .1, 'status': 'accepted'}
    output = {'ocr_engine': 'charspot_small', 'pages': {'1.png': [
        {'orientation': 'vertical', 'font_size': 24, 'measure_item_index': 0, 'ocr_characters': [sample]},
    ]}}

    assert calibration.calibrate_ocr_output(output, font, metrics) == 1
    assert output['font_calibration']['method'] == 'charspot_small_cached_font_ink_candidate_grid'
    fit = output['pages']['1.png'][0]['font_fit']
    assert fit['suggested_font_size'] == 30
    assert fit['character_results'][0]['detection_score'] == .1
    assert 'ocr_probability' not in fit['character_results'][0]


def polygon(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


@pytest.mark.parametrize('orientation,lines,boxes', [
    ('vertical', [polygon(60, 0, 80, 90), polygon(20, 0, 40, 90)],
     [[62, 10, 78, 26], [62, 35, 78, 51], [22, 10, 38, 26], [22, 35, 38, 51]]),
    ('horizontal', [polygon(0, 10, 90, 30), polygon(0, 60, 90, 80)],
     [[10, 12, 26, 28], [35, 12, 51, 28], [10, 62, 26, 78], [35, 62, 51, 78]]),
])
def test_charspot_keeps_ctd_line_breaks_without_changing_calibration_records(
        adapter, tmp_path, monkeypatch, orientation, lines, boxes):
    images = tmp_path / 'images'
    masks = images / 'ctd/progressing/mask'
    masks.mkdir(parents=True)
    Image.new('RGB', (100, 100), 'black').save(images / '1.png')
    Image.new('L', (100, 100), 255).save(masks / '1.png')
    (masks.parent / 'block_map.json').write_text(json.dumps({'blockMap': {'1.png': [
        {'source_block_index': 3, 'xyxy_pixel': [0, 0, 100, 100], 'lines': lines},
    ]}}))
    calls = []

    class Model:
        def read(self, crop):
            calls.append(crop.shape)
            return {'text': '今日は雨', 'chars': [
                {'char': char, 'box': box, 'score': .9} for char, box in zip('今日は雨', boxes)]}

    monkeypatch.setattr(adapter, 'load_model', lambda *args: Model())
    result = adapter.run_charspot(images, {'pages': {'1.png': [
        {'source_block_index': 3, 'xyxy_pixel': [0, 0, 100, 100], 'orientation': orientation}]}},
        tmp_path, 'cpu')['pages']['1.png'][0]
    assert calls == [(100, 100, 3)]
    assert result['ocr_text'] == '今日は雨'
    assert result['ocr_line_method'] == 'ctd_character_boxes'
    assert result['ocr_lines'] == [{'line_index': 0, 'ocr_text': '今日'}, {'line_index': 1, 'ocr_text': 'は雨'}]
    assert all(character['line_index'] == 0 for character in result['ocr_characters'])
    assert [character['character_index'] for character in result['ocr_characters']] == [0, 1, 2, 3]


@pytest.mark.parametrize('lines,boxes', [
    ([polygon(0, 0, 20, 40), polygon(5, 0, 25, 40)], [[10, 5, 15, 15], [10, 20, 15, 30]]),
    ([polygon(0, 0, 20, 40)], [[1, 1, 10, 10], [50, 50, 60, 60]]),
    ([polygon(0, 0, 20, 40), polygon(30, 0, 50, 40)],
     [[1, 1, 10, 10], [31, 1, 40, 10], [1, 20, 10, 30]]),
])
def test_uncertain_or_interleaved_characters_do_not_invent_breaks(adapter, lines, boxes):
    characters = [{'ocr_text': str(index), 'model_bbox': box} for index, box in enumerate(boxes)]
    assert adapter._ocr_line_data(''.join(character['ocr_text'] for character in characters), characters, lines) == {}


def test_unassigned_character_keeps_confirmed_ctd_boundary(adapter):
    lines = [polygon(30, 20, 50, 70), polygon(0, 20, 20, 70)]
    characters = [
        {'ocr_text': '…', 'model_bbox': [55, 1, 62, 9]},
        {'ocr_text': '甲', 'model_bbox': [32, 21, 49, 39]},
        {'ocr_text': '乙', 'model_bbox': [1, 21, 19, 39]},
    ]
    assert adapter._ocr_line_data('…甲乙', characters, lines) == {'ocr_confirmed_breaks': [2]}


def test_line_assignment_uses_clear_intersection_and_keeps_combined_tokens(adapter):
    lines = [polygon(7, 0, 15, 15), polygon(20, 0, 40, 40)]
    characters = [{'ocr_text': '!?', 'model_bbox': [1, 1, 11, 11]},
                  {'ocr_text': '雨', 'model_bbox': [22, 2, 35, 15]}]
    assert adapter._ocr_line_data('!?雨', characters, lines)['ocr_lines'] == [
        {'line_index': 0, 'ocr_text': '!?'}, {'line_index': 1, 'ocr_text': '雨'}]
    # Two containing polygons can still have a clearly dominant intersection.
    assert adapter._ocr_line_data('雨', [{'ocr_text': '雨', 'model_bbox': [0, 0, 10, 10]}],
                                  [polygon(0, 0, 10, 10), polygon(4, 4, 7, 7)])['ocr_lines'] == [
        {'line_index': 0, 'ocr_text': '雨'}]
    assert adapter._ocr_line_data('別の文字', characters, lines) == {}
    assert adapter._ocr_line_data('!?雨', characters, None) == {}
