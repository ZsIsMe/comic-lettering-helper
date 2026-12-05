"""Validate retained OCR results and render block-level source documents."""
from __future__ import annotations

import copy
import math
import statistics

from .build_text_rect_update import _style_from_match
from .data import number, validate_items, validate_measure


def _blocks(items):
    if not isinstance(items, list):
        raise ValueError('OCR 文字框必須是清單')
    result = {}
    for fallback, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError('OCR 文字框格式無效')
        index = item.get('source_block_index', fallback)
        if type(index) is not int or index < 0 or index in result:
            raise ValueError('OCR 來源文字框編號重複或無效')
        result[index] = item
    return result


def _export_text(item):
    text = item['ocr_text']
    if item.get('ocr_line_method') != 'ctd_character_boxes':
        return text
    lines = item.get('ocr_lines')
    if not isinstance(lines, list) or not lines:
        raise ValueError('OCR 換行記錄格式無效')
    indices, texts = set(), []
    for line in lines:
        if (not isinstance(line, dict) or type(line.get('line_index')) is not int
                or line['line_index'] < 0 or line['line_index'] in indices
                or not isinstance(line.get('ocr_text'), str) or not line['ocr_text']
                or '\n' in line['ocr_text'] or '\r' in line['ocr_text']):
            raise ValueError('OCR 換行記錄格式無效')
        indices.add(line['line_index'])
        texts.append(line['ocr_text'])
    if ''.join(texts) != text:
        raise ValueError('OCR 換行記錄與原文不一致')
    return '\n'.join(texts)


def _aligned_bands(characters, boxes, orientation):
    """Accept separated rows/columns only when the OCR sequence follows them."""
    cross, along = (0, 1) if orientation == 'vertical' else (1, 0)
    cross_size = statistics.median(box[cross + 2] - box[cross] for box in boxes)
    along_size = statistics.median(box[along + 2] - box[along] for box in boxes)
    centers = [[(box[axis] + box[axis + 2]) / 2 for axis in (0, 1)] for box in boxes]
    groups = []
    for index in sorted(range(len(boxes)), key=lambda index: centers[index][cross]):
        if not groups or centers[index][cross] - centers[groups[-1][-1]][cross] > .75 * cross_size:
            groups.append([])
        groups[-1].append(index)
    if len(groups) < 2 or any(len(group) < 2 for group in groups):
        return None
    if orientation == 'vertical':
        groups.reverse()
    previous_cross = None
    intervals = []
    ordered = []
    for group in groups:
        group.sort()
        cross_centers = [centers[index][cross] for index in group]
        if max(cross_centers) - min(cross_centers) > .35 * cross_size:
            return None
        band_cross = statistics.median(cross_centers)
        if previous_cross is not None and abs(previous_cross - band_cross) < 1.2 * cross_size:
            return None
        previous_cross = band_cross
        for first, second in zip(group, group[1:]):
            advance = centers[second][along] - centers[first][along]
            if not .25 * along_size <= advance <= 2.2 * along_size:
                return None
        intervals.append((min(boxes[index][along] for index in group),
                          max(boxes[index][along + 2] for index in group)))
        ordered.extend(group)
    if ordered != list(range(len(characters))):
        return None
    common_start = max(interval[0] for interval in intervals)
    common_end = min(interval[1] for interval in intervals)
    if common_end - common_start < .6 * min(end - start for start, end in intervals):
        return None
    return '\n'.join(''.join(characters[index]['ocr_text'] for index in group) for group in groups)


def _infer_missed_lines(item, page):
    """Recover a CTD merged line from uniform, clearly separated glyph bands."""
    characters = item.get('ocr_characters') or []
    text = item['ocr_text']
    if len(characters) < 4 or '\n' in text or '\r' in text:
        return None
    boxes = []
    tokens = []
    for character in characters:
        if not isinstance(character, dict) or character.get('status') != 'accepted':
            return None
        token, box = character.get('ocr_text'), character.get('model_bbox')
        if (not isinstance(token, str) or not token or not isinstance(box, list) or len(box) != 4
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(value) for value in box)
                or not 0 <= box[0] < box[2] <= page['width']
                or not 0 <= box[1] < box[3] <= page['height']):
            return None
        tokens.append(token)
        boxes.append(box)
    if ''.join(tokens) != text:
        return None
    for axis in (0, 1):
        sizes = [box[axis + 2] - box[axis] for box in boxes]
        median = statistics.median(sizes)
        if min(sizes) < .65 * median or max(sizes) > 1.6 * median:
            return None
    candidates = [(lines, orientation) for orientation in ('vertical', 'horizontal')
                  if (lines := _aligned_bands(characters, boxes, orientation)) is not None]
    return candidates[0] if len(candidates) == 1 else None


def validate_ocr_output(data, measure, pages):
    """Require a complete one-to-one transcript for the published CTD blocks."""
    validate_measure(measure, pages)
    if (not isinstance(data, dict) or not isinstance(data.get('pages'), dict)
            or set(data['pages']) != {page['name'] for page in pages}):
        raise ValueError('OCR 輸出頁面不完整')
    for page in pages:
        measured = measure['pages'][page['name']]
        sources = _blocks(measured)
        recognized = _blocks(data['pages'][page['name']])
        if sources.keys() != recognized.keys():
            raise ValueError('OCR 與正式量測的文字框不一致')
        for index, item in recognized.items():
            if not isinstance(item.get('ocr_text'), str) or len(item['ocr_text']) > 50000:
                raise ValueError('OCR 原文格式無效或過長')
            if not isinstance(item.get('ocr_characters'), list):
                raise ValueError('OCR 逐字記錄格式無效')
            _export_text(item)
            position = item.get('measure_item_index')
            if position is not None and (type(position) is not int or not 0 <= position < len(measured)
                                         or measured[position] is not sources[index]):
                raise ValueError('OCR 與正式量測的文字框索引不一致')
    return data


def ocr_translation(data, measure, pages):
    validate_ocr_output(data, measure, pages)
    trans_map = {}
    for page in pages:
        measured = _blocks(measure['pages'][page['name']])
        recognized = _blocks(data['pages'][page['name']])
        items = []
        for index, source_index in enumerate(sorted(recognized), 1):
            block = measured[source_index]
            text = _export_text(recognized[source_index])
            orientation = block.get('orientation', 'vertical')
            if block.get('source_line_count') == 1 and '\n' not in text:
                inferred = _infer_missed_lines(recognized[source_index], page)
                if inferred is not None:
                    text, orientation = inferred
            box = block['xyxy_pixel']
            center = block.get('center_normalized', [
                (box[0] + box[2]) / (2 * page['width']),
                (box[1] + box[3]) / (2 * page['height']),
            ])
            if not isinstance(center, list) or len(center) != 2:
                raise ValueError('OCR 文字框中心座標無效')
            x, y = (number(value, 'OCR 中心座標', -1, 2) for value in center)
            size = number(block.get('font_size', 40), 'OCR 字級', .01, 100000)
            items.append({
                'index': index, 'groupId': 0, 'text': text, 'ocr_text': text,
                'source_block_index': source_index,
                'x': x, 'y': y, 'xyxy_pixel': copy.deepcopy(box),
                'orientation': orientation,
                'font-size': max(1, min(999, size)), 'rotation': 0,
                **_style_from_match(block),
            })
        trans_map[page['name']] = [
            {key: value for key, value in item.items() if key != '_id'}
            for item in validate_items(items, page['width'], page['height'])
        ]
    return {'version': [1, 0], 'comment': 'OCR 原文',
            'groupList': [{'name': 'OCR', 'color': 'FF0000', 'font-size': -1.0,
                           'text-direction': 'vertical'}], 'transMap': trans_map}


def ocr_labelplus(translation):
    lines = ['1, 0', '-', 'OCR', '-', 'OCR 原文']
    for name, items in translation['transMap'].items():
        if '\n' in name or '\r' in name or '>>>>>>>>[' in name or ']<<<<<<<<' in name:
            raise ValueError('圖片名稱無法寫入 LabelPlus，請匯出 OCR_Meo.json')
        lines.append(f'>>>>>>>>[{name}]<<<<<<<<')
        for item in items:
            text = item['text']
            if any(line.startswith(('>>>>>>>>[', '----------------[')) for line in text.splitlines()):
                raise ValueError('OCR 原文含 LabelPlus 分隔標記，請匯出 OCR_Meo.json')
            lines.append(f'----------------[{item["index"]}]----------------[{item["x"]},{item["y"]},1]')
            lines.append(text)
    return '\n'.join(lines) + '\n'
