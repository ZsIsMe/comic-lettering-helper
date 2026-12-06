"""Exercise real alignment/measurement/OCR-crop code using a deterministic detector stub.

The synthetic detector substitutes neural predictions only; this is not a GPU test.
Run with the external inference Python and PYTHONPATH=backend.
"""
import argparse
import copy
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
import cv2
import numpy as np
from PIL import Image, ImageDraw
from prelayout_core.worker import finalize_output, run_ctd, load
from prelayout_core.preview import load_overlay
from prelayout_core.vendor import new_detect_folder as core, measure_ocr
from prelayout_core.data import validate_measure


class FixtureDetector:
    def __init__(self, **_): pass
    def __call__(self, image, **_):
        mask = np.zeros(image.shape[:2], dtype=np.uint8)
        if int(image[100, 100, 0]) == 255:
            return mask, mask, []
        mask[90:280, 95:165] = 255
        line = np.array([[95, 90], [165, 90], [165, 280], [95, 280]], dtype=np.int32)
        return mask, mask, [SimpleNamespace(xyxy=[75, 70, 185, 305], lines=[line])]


def check_mixed_char_box_calibration():
    def ctd_box(x, y, w, h):
        return {'bbox': [x, y, x + w, y + h], 'width': w, 'height': h}

    def check(mode, retained_side=30, orientation='vertical'):
        chars = []
        for x in [50, 10]:
            for y in [10, 45, 80]:
                box = [x, y, x + 28, y + 28]
                chars.append({'ocr_text': '字', 'model_bbox': box, 'bbox': box, 'status': 'accepted'})
        fit = {'status': 'ready', 'suggested_font_size': 32, 'accepted_character_count': len(chars),
               'default_font_size': 24, 'font_size_step': 2}
        item = {'measure_item_index': 0, 'source_block_index': 4, 'ocr_text': '字' * len(chars),
                'orientation': orientation, 'ocr_characters': chars, 'font_fit': fit}
        if mode == 'one_column':
            for i, char in enumerate(chars):
                box = [50, 10 + 35 * i, 78, 38 + 35 * i]
                char.update(model_bbox=box, bbox=box)
        elif mode == 'text_mismatch':
            item['ocr_text'] = '別'
        elif mode == 'few_fits':
            fit['accepted_character_count'] = 2
        elif mode == 'inherited':
            fit['status'] = 'ready_overlap_inherited'
        elif mode == 'no_ocr':
            fit['status'] = 'no_reliable_characters'
        kept = [ctd_box(50, y, retained_side, retained_side) for y in [10, 45, 80]]
        merged = [ctd_box(10, y, 68, 28) for y in [10, 45, 80]]
        if mode == 'too_few_retained':
            kept = kept[:2]
        if mode == 'sound':
            merged = [ctd_box(50, y, 68, 28) for y in [10, 45, 80]]
        if orientation == 'horizontal':
            # Rotate the right-to-left columns into top-to-bottom rows.
            def rotate(box):
                x1, y1, x2, y2 = box
                return [y1, 150 - x2, y2, 150 - x1]
            for char in chars:
                char.update(bbox=rotate(char['bbox']), model_bbox=rotate(char['model_bbox']))
            for box in kept + merged:
                box.update(bbox=rotate(box['bbox']), width=box['height'], height=box['width'])
        debug = {'font_size': {'page': [{'source_block_index': 4, 'char_boxes': kept + merged}]}}
        measure_item = {'source_block_index': 4, 'font_size_char_box': 68, 'font_size': 68,
                        'font_size_detected': 67, 'font_size_char_box_method': 'char_box_dual_signal'}
        measure = {'pages': {'page': [measure_item]}}
        output = {'pages': {'page': [item]}, 'ocr_engine': 'charspot_small'}
        measure_ocr.apply_calibrated_font_sizes(measure, output, measure_debug=debug)
        if mode == 'mixed':
            assert measure_item['font_size'] == max(retained_side, 32)
            assert measure_item['font_size_char_box_raw'] == 68
            assert measure_item['font_size_char_box_raw_method'] == 'char_box_dual_signal'
            assert measure_item['font_size_char_box_method'] == fit['char_box_validation']['method']
            assert measure_item['font_size_detected'] == 67
            assert measure_item['font_size_char_box'] == retained_side
            assert fit['char_box_validation']['mixed_boxes'] == [box['bbox'] for box in merged]
            expected = copy.deepcopy((measure, output))
            assert measure_ocr.apply_calibrated_font_sizes(measure, output, measure_debug=debug) == 0
            assert expected == (measure, output)
        else:
            assert measure_item['font_size'] == 68
            assert 'char_box_validation' not in fit

    check('mixed')
    check('mixed', orientation='horizontal')
    check('mixed', retained_side=40)
    check('no_reduction', retained_side=70)
    for mode in ('too_few_retained', 'one_column', 'text_mismatch', 'few_fits', 'inherited', 'no_ocr', 'sound'):
        check(mode)


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--output', type=Path, required=True); args = parser.parse_args()
    check_mixed_char_box_calibration()
    core.TextDetector = FixtureDetector
    with tempfile.TemporaryDirectory(prefix='prelayout-probe-') as temporary:
        root = Path(temporary)
        for method in ('single_char', 'ocr_aligned', 'fixed'):
            folder = root / method; images = folder / 'input'; images.mkdir(parents=True)
            image = Image.new('RGB', (600, 900), 'white'); draw = ImageDraw.Draw(image)
            draw.ellipse((55, 50, 225, 340), outline='black', width=3)
            for y in (95, 150, 210): draw.rectangle((100, y, 145, y + 40), fill='black')
            image.save(images / '001.png'); Image.new('RGB', (600, 900), 'white').save(images / '002.png')
            record = {'pages': [{'id': name, 'name': name, 'width': 600, 'height': 900} for name in ('001.png', '002.png')], 'options': {'method': method, 'font_size': 24, 'step': 2}}
            run_ctd(folder, record, images, root / 'external-model-placeholder')
            assert not (images / 'ctd' / 'backgrounds').exists()
            assert not list((images / 'ctd' / 'progressing' / 'align' / 'masks').glob('*.npz'))
            assert not list((images / 'ctd' / 'progressing' / 'align' / 'neck').glob('*.png'))
            for name in ('001.png', '002.png'):
                with Image.open(images / name) as original, load_overlay(images / 'ctd' / 'inpainted' / Path(name).with_suffix('.npz')) as patch:
                    assert patch.mode == 'RGBA' and patch.size == original.size
                    source = original.convert('RGB')
                    composite = Image.alpha_composite(source.convert('RGBA'), patch).convert('RGB')
                    alpha = np.asarray(patch.getchannel('A'))
                    changed = np.any(np.asarray(source) != np.asarray(composite), axis=2)
                    assert not np.any(changed & (alpha == 0))
                    assert bool(np.any(alpha)) == (name == '001.png')
            measure = validate_measure(load(images / 'ctd' / 'measure.json'), record['pages'])
            assert measure['pages']['001.png'], 'Expected the fixture text region'
            assert measure['pages']['002.png'] == [], 'Blank pages must survive'
            if method == 'single_char':
                single_char_sizes = [item['font_size'] for item in measure['pages']['001.png']]
                assert all('font_size_char_box' not in item for item in measure['pages']['001.png'])
            elif method == 'ocr_aligned':
                assert [item['font_size_char_box'] for item in measure['pages']['001.png']] == single_char_sizes
                for suggested, status in ((16, 'ready'), (80, 'ready'), (16, 'ready_overlap_inherited'), (None, 'no_reliable_characters')):
                    updated = copy.deepcopy(measure)
                    fits = {'pages': {'001.png': [{'measure_item_index': index, 'font_fit': {
                        'status': status, 'suggested_font_size': suggested}}
                        for index in range(len(single_char_sizes))]}}
                    measure_ocr.apply_calibrated_font_sizes(updated, fits)
                    for index, item in enumerate(updated['pages']['001.png']):
                        assert item['font_size'] == max(single_char_sizes[index], suggested or 0)
                        assert item['font_size_char_box'] == single_char_sizes[index]
                        if suggested:
                            assert item['font_size_ocr'] == suggested
                            assert item['font_size_method'] == 'max_char_box_ocr_aligned'
                    # Applying cached OCR twice must not feed the previous result back into the baseline.
                    expected = copy.deepcopy(updated)
                    assert measure_ocr.apply_calibrated_font_sizes(updated, fits) == 0
                    assert updated == expected
            else:
                fixed_items = measure['pages']['001.png']
                assert all(item['font_size'] == 24 and item['font_size_method'] == 'fixed' for item in fixed_items)
                debug = load(images / 'ctd' / 'measure.debug.json')
                assert all(not item['char_boxes'] for item in debug['font_size']['001.png'])
                assert measure['font_size_calculation_settings'] == {'default_font_size': 24.0}
            if method != 'fixed':
                # Exercise real OCR crop/line alignment without a model or font calibration.
                output = measure_ocr.run(str(images / 'ctd' / 'measure.json'), str(images), None,
                    model_path='', alphabet_path='', implementation_path='', device='cuda', pads=[4, 8], minimum_probability=.3,
                    page=None, measure_debug_path=None, source_block_index=None, limit_pages=None, limit_items=None,
                    batch_size=32, save_crops=None, dry_run=True)
                assert set(load(output)['pages']) == {'001.png', '002.png'}
            finalize_output(images / 'ctd', record)
            assert not (images / 'ctd' / 'progressing').exists()
            assert not (images / 'ctd' / 'measure.debug.json').exists()
            assert (images / 'ctd' / 'measure_ocr.json').exists() is (method == 'ocr_aligned')
            print(f'{method}: alignment, measurement and source styling contracts passed', flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({'passed': True, 'synthetic_detector': True, 'gpu_verified': False, 'methods': ['single_char', 'ocr_aligned', 'fixed']}))


if __name__ == '__main__': main()
