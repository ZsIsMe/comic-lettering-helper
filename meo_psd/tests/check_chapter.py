"""Audit the native test4 acceptance run, matching repeated strings by position."""
import json
import math
from pathlib import Path
import sys
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experiments'/'python'))
from audit_psd import audit
from audit_typography import inspect

base = Path('/tmp/meo-fixture')
out = Path('/tmp/meo-new')
data = json.loads((base/'input.json').read_text())
source = audit(base/'input.json',out/'chapter',base/'inpainted_psds')
errors = [r['output'] for r in source['pages'] if not r['structural_ok']]
print('Invalid structure:', errors)
assert not errors
metadata = inspect(base/'input.json',out/'chapter',list(range(1,28)))
results = (out/'accept.tsv').read_text().splitlines()
results = results[max(i for i,s in enumerate(results) if s.startswith('start\t'))+1:]
assert results[-1].startswith('done')
fonts = Counter()
text_rows = [s.split('\t') for s in results if s.startswith('text\t') and '.jpg\t' in s]
deltas = []
for page in metadata:
    name = str(page['page'])+'.jpg'
    w,h = next(r['size'] for r in source['pages'] if Path(r['output']).stem == str(page['page']))
    for l,entry in zip(data['transMap'][name],page['layers'],strict=True):
        group = data['groupList'][l['groupId']]
        expected = l.get('font') or group['font']
        current = entry['actual']
        if entry['errors']:
            actual = current['styles'][0]['font']
            # Preserve the strict audit. Report the known missing traditional glyph separately.
            fallback = (name=='20.jpg' and l['text']=='嗶嗶…' and actual=='AdobeHeitiStd-Regular')
            if not (entry['errors']==['font'] and expected=='DFPuDing-UB-HKP-BF' and (actual=='DFPBuDingW12' or fallback)):
                errors.append((name,entry['index'],entry['errors'],expected,actual))
            fonts[expected,actual]+=1
        assert all(s['dlig'] for s in current['styles']), (name,entry)
        assert set(current['leading_ratios']) == {1.2}
        candidates = [r for r in text_rows if r[1:4]==[name,group['name'],l['text'].replace('\n','|')]]
        def distance(r):
            return math.hypot(float(r[7])-w*l['x'],float(r[8])-h*l['y'])
        winner = min(candidates,key=distance)
        deltas.append(distance(winner))
        text_rows.remove(winner)
print('Typography errors:',errors,'Aliases:',fonts)
print('Count',len(deltas),'Unmatched',len(text_rows),'Max center error (px)',max(deltas))
timings = [s.split('\t') for s in results if s.startswith('time\t') and '.jpg\t' in s]
for pages in (['2.jpg','9.jpg','20.jpg'],data['transMap']):
    print(len(pages),'pages (count, open, text, save ms)',[sum(int(r[i]) for r in timings if r[1] in pages) for i in range(2,6)])
assert not errors and not text_rows and max(deltas)<0.1 and len(timings)==27
