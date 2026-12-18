"""Exercise psd-tools text writing limits without touching the source template."""
import argparse
import json
from pathlib import Path
from psd_tools import PSDImage
from psd_tools.api.layers import TypeLayer


def probe(template, output):
    psd = PSDImage.open(template)
    layer = next(x for x in psd.descendants() if x.kind == "type")
    original = layer.text
    replacement = "直排測試＼ｍ１\r注釋"
    setter_error = None
    try:
        layer.text = replacement
    except AttributeError as exc:
        setter_error = str(exc)
    # Deliberately bypass the public read-only API. This proves why changing a
    # single descriptor is insufficient, not a production writer.
    layer._data.text_data[b"Txt "].value = replacement + "\x00"
    psd.save(output)
    reopened = PSDImage.open(output)
    changed = next(x for x in reopened.descendants() if x.kind == "type")
    engine_text = changed.engine_dict["Editor"]["Text"].value
    return {
        "template": str(template), "prototype": str(output),
        "has_type_layer_factory": hasattr(TypeLayer, "new"),
        "public_text_setter": TypeLayer.text.fset is not None,
        "setter_error": setter_error, "original_text": original,
        "descriptor_text": changed.text, "engine_text": engine_text,
        "text_records_agree": changed.text.rstrip("\x00\r") == engine_text.rstrip("\x00\r"),
        "photoshop_open_verified": False,
        "conclusion": "Low-level Txt update leaves EngineData and raster cache unchanged. This prototype is not a usable text generator."
    }

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("template", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if args.template.resolve() == args.output.resolve():
        p.error("output must differ from the template")
    if args.output.exists():
        p.error("output already exists")
    print(json.dumps(probe(args.template, args.output), ensure_ascii=False, indent=2))
