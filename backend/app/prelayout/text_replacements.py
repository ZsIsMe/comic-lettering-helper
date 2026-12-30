"""Deterministic replacements shared by preview, apply and annotation offsets."""
import re

REPAIR_MODES = ('tilde', 'toolbox', 'passion')


def repair_edits(text, mode):
    if mode == 'tilde':
        edits = []
        for match in re.finditer('[～~]+', text):
            length = len(match[0])
            grows = length > 1 and length % 2 == 1
            for index in range(match.start(), match.end()):
                value = '~~' if grows and index == match.end() - 1 else '~'
                if text[index] != value:
                    edits.append((index, index + 1, value))
        return edits
    left, right = ('“', '”') if mode == 'toolbox' else ('〝', '〞')
    opening, closing, neutral = '“〝„‟❝', '”〞〟❞', '\"＂″'
    stack, pairs = [], []
    for index, char in enumerate(text):
        if char in opening:
            stack.append(index)
        elif char in closing:
            if stack:
                pairs.append((stack.pop(), index))
        elif char in neutral:
            # A numeric prime is a measurement. Neutral straight quotes can
            # close an active quotation, including a quoted numeric value.
            numeric = index > 0 and text[index - 1].isdigit()
            if numeric and (char == '″' or not stack):
                continue
            if stack:
                pairs.append((stack.pop(), index))
            else:
                stack.append(index)
    edits = []
    for start, end in pairs:
        for index, value in ((start, left), (end, right)):
            if text[index] != value:
                edits.append((index, index + 1, value))
    return sorted(edits)


def apply_edits(text, edits):
    chunks, cursor = [], 0
    for start, end, value in edits:
        chunks.extend((text[cursor:start], value))
        cursor = end
    chunks.append(text[cursor:])
    return ''.join(chunks)


def replacement(text: str, find: str, substitute: str, mode=None) -> tuple[str, int]:
    if mode:
        edits = repair_edits(text, mode)
        after = apply_edits(text, edits)
        if len(after) > 50000:
            raise ValueError('替換後文字超過每框 50,000 個字元')
        count = (sum('～' in match[0] or (len(match[0]) > 1 and len(match[0]) % 2 == 1)
                     for match in re.finditer('[～~]+', text)) if mode == 'tilde' else len(edits))
        return after, count
    occurrences = text.count(find)
    if len(text) + occurrences * (len(substitute) - len(find)) > 50000:
        raise ValueError('替換後文字超過每框 50,000 個字元')
    return (text.replace(find, substitute), occurrences) if occurrences else (text, 0)


def validate_request(find, substitute, mode=None):
    if mode is not None:
        if mode not in REPAIR_MODES or find != '' or substitute != '':
            raise ValueError('快捷修復模式無效，且不可同時指定搜尋及替換文字')
        return
    if not isinstance(find, str) or not find or len(find) > 50000:
        raise ValueError('搜尋文字須為 1 至 50,000 個字元')
    if not isinstance(substitute, str) or len(substitute) > 50000:
        raise ValueError('替換文字不可超過 50,000 個字元')


def remap_annotations(text, find, substitute, marks, mode=None):
    """Match JS UTF-16 offsets and replace each original occurrence exactly once."""
    from bisect import bisect_right

    def units(value):
        return len(value.encode('utf-16-le', 'surrogatepass')) // 2

    if mode:
        edits = repair_edits(text, mode)
    else:
        edits, cursor = [], 0
        while (index := text.find(find, cursor)) >= 0:
            edits.append((index, index + len(find), substitute))
            cursor = index + len(find)
    # Repair substitutions keep their character boundaries. Only a growing
    # run's last character changes width and needs annotation movement.
    if mode:
        edits = [(start, end, value) for start, end, value in edits
                 if units(text[start:end]) != units(value)]
    intervals = []
    cursor = offset = 0
    for start, end, value in edits:
        offset += units(text[cursor:start])
        width = units(text[start:end])
        intervals.append((offset, offset + width, units(value)))
        offset += width
        cursor = end
    positions = [start for start, end, width in intervals]
    offsets = [0]
    for start, end, width in intervals:
        offsets.append(offsets[-1] + width - (end - start))

    def move(pos, is_end):
        count = bisect_right(positions, pos)
        if count:
            left, end, width = intervals[count - 1]
            if pos < end:
                return left + offsets[count - 1] + (width if is_end and pos > left else 0)
        return pos + offsets[count]

    result = []
    for mark in marks:
        if not isinstance(mark, dict) or any(type(mark.get(k)) is not int for k in ('start', 'end')):
            result.append(mark)
            continue
        start, end = move(mark['start'], False), move(mark['end'], True)
        if start < end:
            result.append({**mark, 'start': start, 'end': end})
    return result
