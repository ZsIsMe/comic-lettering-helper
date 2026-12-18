"""Inspect saved PSD EngineData against Meo typography. No Photoshop calls."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from psd_tools import PSDImage
from audit_psd import normalize


def value(item):
    return getattr(item, 'value', item)


def describe(layer):
    styles = []
    fonts = layer.resource_dict['FontSet']
    for entry in layer.engine_dict['StyleRun']['RunArray']:
        s = entry['StyleSheet']['StyleSheetData']
        color = [float(value(v)) for v in s['FillColor']['Values']][1:]
        styles.append({'font': value(fonts[int(value(s['Font']))]['Name']),
                       'size': float(value(s['FontSize'])),
                       'color': '#'+''.join('%02X'%round(v*255) for v in color),
                       'auto_leading': bool(value(s['AutoLeading'])),
                       'dlig': bool(value(s.get('DLigatures', False)))})
    paragraphs = layer.engine_dict['ParagraphRun']['RunArray']
    return {'text': normalize(layer.text),
            'direction': 'vertical' if layer._data.text_data[b'Ornt'].enum == b'Vrtc' else 'horizontal',
            'styles': styles,
            'leading_ratios': [float(value(p['ParagraphSheet']['Properties']['AutoLeading'])) for p in paragraphs]}


def compare(label, actual, groups):
    group_id = label.get('groupId', 0)
    group = groups[group_id] if isinstance(group_id, int) and 0 <= group_id < len(groups) else {}
    expected = {'font': label.get('font') or group.get('font'),
                'size': label.get('font-size'), 'direction': label.get('orientation'),
                'color': label.get('color')}
    errors = []
    if expected['direction'] and expected['direction'] != actual['direction']:
        errors.append('direction')
    for field in ['font', 'size', 'color']:
        target = expected[field]
        if target is None:
            continue
        if field == 'color':
            target = '#'+target.lstrip('#').upper()
        if any(s[field] != target for s in actual['styles']):
            errors.append(field)
    return errors


def inspect(meo, output, pages):
    data = json.loads(Path(meo).read_text(encoding='utf-8-sig'))
    result = []
    for page in pages:
        psd = PSDImage.open(Path(output) / (str(page)+'.psd'))
        candidates = defaultdict(list)
        for layer in psd.descendants():
            if layer.kind == 'type':
                desc = describe(layer)
                candidates[desc['text']].append(desc)
        entries = []
        for label in data['transMap'][str(page)+'.jpg']:
            choices = candidates[normalize(label['text'])]
            if not choices:
                entries.append({'index': label.get('index'), 'errors': ['text matching unavailable, may be annotated']})
                continue
            # Duplicate strings may have distinct sizes. Consume each layer once
            # and prefer the candidate matching the expected typography.
            selected = min(range(len(choices)), key=lambda i: len(compare(label, choices[i], data['groupList'])))
            actual = choices.pop(selected)
            entries.append({'index': label.get('index'), 'errors': compare(label, actual, data['groupList']), 'actual': actual})
        result.append({'page': page, 'layers': entries})
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--meo', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--pages', nargs='+', required=True)
    args = p.parse_args()
    print(json.dumps(inspect(args.meo, args.output, args.pages), ensure_ascii=False, indent=2))
