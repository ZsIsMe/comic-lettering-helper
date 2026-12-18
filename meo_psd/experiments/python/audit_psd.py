"""Read-only structural audit of Meo-generated PSDs. Requires psd-tools>=1.28.

This does not certify Photoshop rendering or compare text placement visually.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time
from psd_tools import PSDImage


def normalize(text):
    return str(text).replace("\r\n", "\n").replace("\r", "\n").rstrip("\x00\n")


def layer_signature(layer):
    """Payload preservation including mask channels, independent of group order."""
    digest = hashlib.sha256()
    for channel in layer._channels:
        digest.update(bytes(channel.data))
    return (layer.kind, layer.name, tuple(layer.bbox), layer.visible,
            layer.opacity, str(layer.blend_mode), digest.hexdigest())


def inspect_page(output, labels, source=None):
    started = time.perf_counter()
    psd = PSDImage.open(output)
    layers = list(psd.descendants())
    texts = [layer for layer in layers if layer.kind == "type"]
    original_signatures = Counter()
    original_texts = Counter()
    errors = []
    if source is not None:
        original = PSDImage.open(source)
        originals = list(original.descendants())
        original_signatures.update(layer_signature(l) for l in originals)
        original_texts.update(normalize(l.text) for l in originals if l.kind == "type")
        lost = original_signatures - Counter(layer_signature(l) for l in layers)
        if lost:
            errors.append("Source layer records or channel payloads changed or disappeared")
        if psd.size != original.size:
            errors.append("Canvas dimensions changed")
    actual = Counter(normalize(l.text) for l in texts) - original_texts
    expected = Counter(normalize(l.get("text", "")) for l in labels if not l.get("customStyles"))
    # Annotation layout may insert spacing or replace punctuation. Report those
    # layers separately instead of accepting transformed content silently.
    annotations = [l for l in labels if l.get("customStyles")]
    missing = expected - actual
    if missing:
        errors.append("Some expected unannotated Meo strings are absent")
    expected_count = len(labels) + sum(original_texts.values())
    if len(texts) != expected_count:
        errors.append("Editable text layer count differs from Meo plus original")
    data = {
        "output": str(output), "source": str(source) if source else None,
        "size": psd.size, "layer_count": len(layers),
        "editable_text_layers": len(texts), "expected_text_layers": expected_count,
        "source_layers_preserved": not bool(source and lost),
        "missing_text": dict(missing),
        "annotation_layers_requiring_native_verification": len(annotations),
        "fonts": sorted(set(f for l in texts for f in l.font_names)),
        "errors": errors, "structural_ok": not errors,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "native_rendering_verified": False,
    }
    return data


def audit(meo, output_dir, source_dir=None):
    data = json.loads(Path(meo).read_text(encoding="utf-8-sig"))
    results = []
    for name, labels in data["transMap"].items():
        filename = Path(name).stem + ".psd"
        output = Path(output_dir) / filename
        if not output.exists():
            results.append({"output": str(output), "structural_ok": False,
                            "errors": ["Output PSD is missing"]})
            continue
        try:
            source = Path(source_dir) / filename if source_dir else None
            results.append(inspect_page(output, labels, source))
        except Exception as exc:
            results.append({"output": str(output), "structural_ok": False,
                            "errors": [str(exc)]})
    return {"ok": all(r["structural_ok"] for r in results), "pages": results,
            "scope": "Text presence, editable layer count, source layer channel preservation. Photoshop rendering and style fidelity require native verification."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--meo", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--source", type=Path)
    args = p.parse_args()
    result = audit(args.meo, args.output, args.source)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1

if __name__ == "__main__":
    sys.exit(main())
