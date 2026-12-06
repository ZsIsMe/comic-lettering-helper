"""Recover clearly separated OCR rows from ordered, validated glyph boxes."""
from __future__ import annotations

import math
import statistics
import unicodedata


def is_body_token(text):
    # Prolongation marks and dots can have very different widths from letters.
    return any(unicodedata.category(char)[0] in 'LN' and char not in 'ー〜～'
               for char in text)


def recover_line_groups(characters, orientation):
    """Preserve every token while recovering parallel lines in reading order.

    The caller validates boxes and their page bounds. Coordinates remain in
    original image pixels, including when a glyph missed the text ink mask.
    """
    if orientation not in ('vertical', 'horizontal') or len(characters) < 4:
        return None
    cross, along = (0, 1) if orientation == 'vertical' else (1, 0)
    direction = -1 if orientation == 'vertical' else 1
    boxes = [character['model_bbox'] for character in characters]
    centers = [((box[cross] + box[cross + 2]) / 2,
                (box[along] + box[along + 2]) / 2) for box in boxes]
    cross_sizes = [box[cross + 2] - box[cross] for box in boxes]
    along_sizes = [box[along + 2] - box[along] for box in boxes]
    body = [index for index, character in enumerate(characters) if is_body_token(character['ocr_text'])]
    if len(body) < 4:
        return None
    cross_size = statistics.median(cross_sizes[index] for index in body)
    along_size = statistics.median(along_sizes[index] for index in body)
    body = [index for index in body if cross_sizes[index] >= .6 * cross_size
            and along_sizes[index] >= .6 * along_size]
    if len(body) < 4:
        return None

    slopes = []
    for first, second in zip(centers, centers[1:]):
        delta_cross, delta_along = second[0] - first[0], second[1] - first[1]
        if .35 * along_size <= delta_along <= 2.2 * along_size and abs(delta_cross) <= .7 * cross_size:
            slopes.append(delta_cross / delta_along)
    if len(slopes) < 2:
        return None
    slope = statistics.median(slopes)
    if abs(slope) > .6:
        return None
    length = math.hypot(1, slope)
    points = [((x - slope * y) / length, (y + slope * x) / length) for x, y in centers]

    groups = [[0]]
    for index in range(1, len(points)):
        previous, current = points[index - 1], points[index]
        reset = previous[1] - current[1]
        shift = direction * (current[0] - previous[0])
        if reset >= .45 * along_size and shift >= .7 * cross_size:
            groups.append([])
        groups[-1].append(index)
    if len(groups) < 2:
        return None

    body_set = set(body)
    baselines = []
    intervals = []
    for group in groups:
        letters = [index for index in group if index in body_set]
        if len(letters) < 2:
            return None
        if any(cross_sizes[index] > 1.8 * cross_size or along_sizes[index] > 1.8 * along_size
               for index in letters):
            return None
        baseline = statistics.median(points[index][0] for index in letters)
        if any(abs(points[index][0] - baseline) > .5 * cross_size for index in letters):
            return None
        if any(abs(points[index][0] - baseline) > 1.3 * cross_size for index in group):
            return None
        for first, second in zip(group, group[1:]):
            advance = points[second][1] - points[first][1]
            if advance < .1 * along_size:
                return None
            # A leading punctuation mark may sit above the body of its column.
            if advance > 3 * along_size and first in body_set:
                return None
        baselines.append(baseline)
        intervals.append((min(points[index][1] for index in letters),
                          max(points[index][1] for index in letters) + along_size))

    if any(direction * (second - first) < 1.05 * cross_size
           for first, second in zip(baselines, baselines[1:])):
        return None
    # Each neighbouring pair must share some of its reading-axis span.
    for first, second in zip(intervals, intervals[1:]):
        overlap = min(first[1], second[1]) - max(first[0], second[0])
        if overlap < .3 * min(first[1] - first[0], second[1] - second[0]):
            return None
    return groups


def recover_lines(characters, orientation):
    groups = recover_line_groups(characters, orientation)
    if groups:
        return [''.join(characters[index]['ocr_text'] for index in group) for group in groups]
    return None
