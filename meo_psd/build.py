"""Build one portable JSX with no runtime dependencies."""
from pathlib import Path
import argparse
ROOT = Path(__file__).resolve().parent
def bundle(entry):
    header = """#target photoshop
// Meo PSD. GPL-2.0. Includes adapted LabelPlus PS-Script routines (Noodlefighter).
(function () {
"""
    files = [ROOT / "src" / (name+".jsxinc") for name in ("io", "typography", "render", "batch", "ui")]
    return header + "".join("\n// "+f.name+"\n"+f.read_text(encoding="utf-8") for f in files+[entry]) + "\n}());\n"
if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--test',action='store_true')
    args = ap.parse_args()
    if args.test:
        dst = Path('/tmp/meo-new')
        dst.mkdir(exist_ok=True)
        (dst/'run.jsx').write_text(bundle(ROOT/'tests/bench.jsxinc'),encoding='utf-8')
    else:
        output = ROOT.parent / 'frontend/public/downloads/MeoPSD.jsx'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(bundle(ROOT/'src/main.jsxinc').encode('utf-8'))
