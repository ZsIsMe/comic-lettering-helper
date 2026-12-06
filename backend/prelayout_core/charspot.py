"""CharSpot character boxes adapted to the existing cached font calibration."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys

import cv2
import numpy as np


MODEL_DIRECTORY = 'manga-ocr-charspot-small'


def load_model(models: Path, device: str):
    """Choose the requested runtime explicitly; never switch after a failure."""
    if device not in ('cpu', 'cuda'):
        raise ValueError('CharSpot 設備只接受 cpu（ONNX）或 cuda')
    model_directory = Path(models) / MODEL_DIRECTORY
    sys.path.insert(0, str(model_directory))
    from manga_ocr_charspot_small import MangaOcrCharspotSmall
    return MangaOcrCharspotSmall(model_dir=str(model_directory),
                                backend='onnx' if device == 'cpu' else 'cuda')


def _crop_box(box, width, height, pad=0):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise ValueError('CharSpot 文字框缺少四個座標')
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in box):
        raise ValueError('CharSpot 文字框座標無效')
    x1, y1 = max(0, math.floor(box[0]) - pad), max(0, math.floor(box[1]) - pad)
    x2, y2 = min(width, math.ceil(box[2]) + pad), min(height, math.ceil(box[3]) + pad)
    if x2 <= x1 or y2 <= y1:
        raise ValueError('CharSpot 文字框沒有有效面積')
    return x1, y1, x2, y2


def _character_sample(character, mask, origin, index, orientation):
    """Measure CTD ink inside a predicted glyph box in original image pixels."""
    offset_x, offset_y = origin
    result = {
        'line_index': 0,
        'character_index': index,
        'orientation': orientation,
        'ocr_text': str(character.get('char') or ''),
        'detection_score': float(character.get('score') or 0),
        'status': 'invalid_model_box',
    }
    try:
        x1, y1, x2, y2 = _crop_box(character.get('box'), mask.shape[1], mask.shape[0])
    except ValueError:
        return result
    result.update(model_bbox=[x1 + offset_x, y1 + offset_y, x2 + offset_x, y2 + offset_y], status='no_ink')
    ys, xs = np.nonzero(mask[y1:y2, x1:x2])
    if xs.size < 2:
        return result
    box = [x1 + int(xs.min()) + offset_x, y1 + int(ys.min()) + offset_y,
           x1 + int(xs.max()) + 1 + offset_x, y1 + int(ys.max()) + 1 + offset_y]
    result.update(bbox=box, width=box[2] - box[0], height=box[3] - box[1], status='accepted')
    return result


def _character_line(box, polygons):
    """Accept a unique containing line or a clearly dominant box intersection."""
    if (not isinstance(box, list) or len(box) != 4
            or any(isinstance(value, bool) or not isinstance(value, (int, float))
                   or not math.isfinite(value) for value in box)):
        return None
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1:
        return None
    center = ((x1 + x2) / 2, (y1 + y2) / 2)
    containing = [index for index, polygon in enumerate(polygons)
                  if cv2.pointPolygonTest(polygon, center, False) >= 0]
    if len(containing) == 1:
        return containing[0]
    rectangle = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
    area = (x2 - x1) * (y2 - y1)
    overlaps = sorted(((cv2.intersectConvexConvex(rectangle, polygon)[0] / area, index)
                       for index, polygon in enumerate(polygons)), reverse=True)
    best, line_index = overlaps[0]
    runner_up = overlaps[1][0] if len(overlaps) > 1 else 0
    if best >= .35 and best - runner_up >= .25:
        return line_index
    return None


def _ocr_line_data(text, characters, lines):
    """Group the existing reading sequence without altering calibration samples."""
    if (not text or '\n' in text or '\r' in text or not characters
            or not isinstance(lines, list) or not lines
            or any(not character.get('ocr_text') for character in characters)):
        return {}
    if ''.join(character.get('ocr_text', '') for character in characters) != text:
        return {}
    polygons = []
    for line in lines:
        try:
            polygon = np.asarray(line, dtype=np.float32)
        except (TypeError, ValueError, OverflowError):
            return {}
        if (polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3
                or not np.isfinite(polygon).all() or not cv2.isContourConvex(polygon)
                or cv2.contourArea(polygon) <= 0):
            return {}
        polygons.append(polygon)
    groups = []
    seen = set()
    confirmed_breaks = []
    previous = None
    offset = 0
    complete = True
    for character in characters:
        line_index = _character_line(character.get('model_bbox'), polygons)
        token = character['ocr_text']
        if previous is not None and line_index is not None and previous != line_index:
            confirmed_breaks.append(offset)
        offset += len(token)
        previous = line_index
        if line_index is None:
            complete = False
            continue
        if not groups or groups[-1]['line_index'] != line_index:
            if line_index in seen:
                return {}
            seen.add(line_index)
            groups.append({'line_index': line_index, 'ocr_text': ''})
        groups[-1]['ocr_text'] += token
    if complete:
        return {'ocr_lines': groups, 'ocr_line_method': 'ctd_character_boxes'}
    return {'ocr_confirmed_breaks': confirmed_breaks} if confirmed_breaks else {}


def run_charspot(images, measure, models, device, on_page=None):
    """Return OCR samples for calibrate_ocr_output and apply_calibrated_font_sizes.

    CharSpot handles horizontal/vertical reading order itself. Its boxes are
    relative to the original unrotated crop, and its scores are detection
    heatmap peaks. They are kept as diagnostics without a CTC probability gate.
    """
    images = Path(images)
    ctd = images / 'ctd'
    blocks = json.loads((ctd / 'progressing' / 'block_map.json').read_bytes())['blockMap']
    model = load_model(Path(models), device)
    output = {'ocr_engine': 'charspot_small', 'device': device,
              'score_kind': 'character_center_heatmap', 'pages': {}}
    pages = measure.get('pages') or {}
    for page_index, (name, items) in enumerate(pages.items(), 1):
        image = cv2.imread(str(images / name), cv2.IMREAD_COLOR)
        mask = cv2.imread(str(ctd / 'progressing' / 'mask' / f'{Path(name).stem}.png'), cv2.IMREAD_GRAYSCALE)
        if image is None or mask is None or image.shape[:2] != mask.shape:
            raise ValueError(f'CharSpot 原圖或文字遮罩不完整：{name}')
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        original_blocks = {int(block.get('source_block_index', index)): block
                           for index, block in enumerate(blocks[name])}
        output_items = []
        for item_index, item in enumerate(items):
            source_index = int(item.get('source_block_index', item_index))
            # Measurement xyxy may already cover the whole bubble. OCR must
            # still use the detected source text block, including its padding.
            original = original_blocks[source_index]
            x1, y1, x2, y2 = _crop_box(original['xyxy_pixel'], image.shape[1], image.shape[0], pad=8)
            result = model.read(rgb[y1:y2, x1:x2])
            orientation = item.get('orientation') or 'vertical'
            characters = [_character_sample(character, mask[y1:y2, x1:x2], (x1, y1), index, orientation)
                          for index, character in enumerate(result.get('chars') or [])]
            text = str(result.get('text') or '')
            output_items.append({**item, 'measure_item_index': item_index,
                                 'ocr_text': text, 'ocr_characters': characters,
                                 **_ocr_line_data(text, characters, original.get('lines'))})
        output['pages'][name] = output_items
        if on_page is not None:
            on_page(page_index, len(pages))
    return output
