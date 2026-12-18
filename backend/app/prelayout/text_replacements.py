"""Literal, non-recursive replacement shared by preview and apply."""


def replacement(text: str, find: str, substitute: str) -> tuple[str, int]:
    occurrences = text.count(find)
    if len(text) + occurrences * (len(substitute) - len(find)) > 50000:
        raise ValueError('替換後文字超過每框 50,000 個字元')
    return (text.replace(find, substitute), occurrences) if occurrences else (text, 0)


def validate_request(find, substitute):
    if not isinstance(find, str) or not find or len(find) > 50000:
        raise ValueError('搜尋文字須為 1 至 50,000 個字元')
    if not isinstance(substitute, str) or len(substitute) > 50000:
        raise ValueError('替換文字不可超過 50,000 個字元')


def remap_annotations(text, find, substitute, marks):
    """Match JS UTF-16 offsets and replace each original occurrence exactly once."""
    from bisect import bisect_right

    def units(value):
        return len(value.encode('utf-16-le', 'surrogatepass')) // 2

    positions = []
    cursor = offset = 0
    width = units(find)
    delta = units(substitute) - width
    while (index := text.find(find, cursor)) >= 0:
        offset += units(text[cursor:index])
        positions.append(offset)
        cursor = index + len(find)
        offset += width

    def move(pos, is_end):
        count = bisect_right(positions, pos)
        if count and pos < positions[count - 1] + width:
            left = positions[count - 1]
            return left + (count - 1) * delta + (width + delta if is_end and pos > left else 0)
        return pos + count * delta

    result = []
    for mark in marks:
        if not isinstance(mark, dict) or any(type(mark.get(k)) is not int for k in ('start', 'end')):
            result.append(mark)
            continue
        start, end = move(mark['start'], False), move(mark['end'], True)
        if start < end:
            result.append({**mark, 'start': start, 'end': end})
    return result
