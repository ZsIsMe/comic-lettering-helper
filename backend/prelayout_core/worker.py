"""Headless CTD/OCR worker. Each model phase runs in its own process."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from PIL import Image

from app.prelayout.store import atomic_json
from .data import read_json, validate_measure
from .characters import character_pages, validate_character_boxes
from .preview import load_overlay
from .ocr_engine import task_engine
from .ocr_export import validate_ocr_output


def load(path):
    return read_json(Path(path).read_bytes())


def progress(folder, stage, completed=0, total=0):
    atomic_json(folder / 'progress.json', {'state': stage, 'progress': {'stage': stage, 'completed': completed, 'total': total}})


def verify_sources(record, images):
    for page in record['pages']:
        path = images / page['name']
        if hashlib.sha256(path.read_bytes()).hexdigest() != page['sha256']:
            raise ValueError(f'原圖已改變：{page["name"]}')
        with Image.open(path) as image:
            image.load()
            if image.size != (page['width'], page['height']):
                raise ValueError('原圖尺寸不一致')


def preflight(method, device='cuda', ocr_engine=None, ocr_device=None):
    from .check import check
    root = Path(os.environ['COMIC_PRELAYOUT_MODEL_ROOT'])
    report = check(root, method, device=device, ocr_engine=ocr_engine, ocr_device=ocr_device)
    if not report['ok']:
        raise RuntimeError('；'.join(report['errors']))
    return root


def run_ctd(folder, record, images, models):
    from .vendor import new_detect_folder as core
    from .vendor import detect_folder
    from .vendor.analyze_text_core import enrich_measure_map
    names = [page['name'] for page in record['pages']]
    def image_list(directory, abs_path=False):
        return [str(Path(directory) / name) if abs_path else name for name in names]
    core.find_all_imgs = image_list
    detect_folder.find_all_imgs = image_list
    paths = core._ensure_dirs(str(images / 'ctd'))
    progress(folder, 'detecting', 0, len(names))
    block, lines = core._detect_pages(str(images), str(models / 'comictextdetector.pt'), record.get('device', 'cuda'), paths, save_line_trans_preview=False,
                                    on_page=lambda done, total: progress(folder, 'detecting', done, total))
    if set(block.get('blockMap', {})) != set(names):
        raise ValueError('CTD 未完整輸出全部原圖')
    core._write_json(str(images / 'ctd' / 'progressing' / core.BLOCK_MAP_JSON), block)
    core._write_json(str(images / 'ctd' / 'progressing' / core.LINE_TRANS_MAP_JSON), lines)
    progress(folder, 'aligning', 0, len(names))
    aligned, _ = core._align_pages(str(images), paths, block, save_center_preview=False, need_neck=True,
                                  on_page=lambda done, total: progress(folder, 'aligning', done, total),
                                  save_neck_preview=False, save_align_masks=False)
    core._write_json(str(images / 'ctd' / 'progressing' / core.ALIGNED_BOX_MAP_JSON), aligned)
    method = {'single_char': 'char_box', 'fixed': 'fixed'}.get(record['options']['method'], 'ocr_aligned')
    progress(folder, 'measuring', 0, len(names))
    measure, debug = core._build_measure_maps(str(images), paths, block, lines, aligned,
                                             font_size_calculation_method=method, default_font_size=record['options']['font_size'], font_size_step=record['options']['step'],
                                             on_page=lambda done, total: progress(folder, 'measuring', done, total))
    # Fixed size still keeps source color/stroke analysis, but avoids every
    # per-character and font-fitting operation.
    _, errors = enrich_measure_map(images, measure)
    if errors: raise ValueError('；'.join(errors))
    for name in names:
        if name not in measure['pages'] and not block['blockMap'][name]: measure['pages'][name] = []
    if set(measure['pages']) != set(names): raise ValueError('量測輸出頁面不完整')
    atomic_json(images / 'ctd' / 'measure.json', measure)
    atomic_json(images / 'ctd' / 'measure.debug.json', debug)
    progress(folder, 'measuring', len(names), len(names))
    # Keep the alpha patch only; the preview API composites it onto the original.
    progress(folder, 'previewing', 0, len(names))
    print('生成 inpainted 透明修補層（OpenCV Telea，radius=3，mask_expansion=5）', flush=True)
    core._write_inpainted_images(str(images), paths, names, block, output_format='npz')
    progress(folder, 'previewing', len(names), len(names))


def run_ocr(folder, record, images, models):
    from .ocr_engine import require_active_engine
    engine = task_engine(record)
    require_active_engine(engine)
    from .vendor import measure_ocr
    from .vendor.font_size_calibration import calibrate_ocr_output
    progress(folder, 'calibrating', 0, len(record['pages']))
    measure_path = images / 'ctd' / 'measure.json'
    measure = load(measure_path)
    on_page = lambda done, total: progress(folder, 'calibrating', done, total)
    from .charspot import run_charspot
    output = images / 'ctd' / 'measure_ocr.json'
    calibrated = run_charspot(images, measure, models, record['options']['ocr_device'], on_page=on_page)
    # mit48 inference is disabled at the user's request. Keep its original
    # call here alongside the vendored implementation for future comparison.
    # output = measure_ocr.run(str(measure_path), str(images), None,
    #     model_path=str(models / 'mit48pxctc_ocr.ckpt'), alphabet_path=str(models / 'alphabet-all-v5.txt'),
    #     implementation_path=str(Path(__file__).parent / 'vendor' / 'mit48px_ctc.py'), device=record.get('device', 'cuda'), pads=[4, 8], minimum_probability=.3,
    #     page=None, measure_debug_path=None, source_block_index=None, limit_pages=None, limit_items=None,
    #     batch_size=32, save_crops=None, dry_run=False, on_page=on_page)
    # calibrated = load(output)
    calibrate_ocr_output(calibrated, default_font_size=record['options']['font_size'], font_size_step=record['options']['step'])
    measure_ocr.apply_calibrated_font_sizes(measure, calibrated, measure_debug=load(images / 'ctd' / 'measure.debug.json'))
    measure['ocr_engine'] = calibrated['ocr_engine']
    measure['ocr_device'] = calibrated['device']
    # Provenance names describe external assets; archives must not depend on this host's paths.
    def portable(value):
        if isinstance(value, dict):
            return {key.replace('_path', '_asset') if key in ('model_path', 'alphabet_path', 'font_path', 'metrics_path') else key:
                    Path(child).name if key in ('model_path', 'alphabet_path', 'font_path', 'metrics_path') and isinstance(child, str) else portable(child)
                    for key, child in value.items()}
        if isinstance(value, list): return [portable(child) for child in value]
        return value
    atomic_json(measure_path, portable(measure)); atomic_json(output, portable(calibrated))
    progress(folder, 'calibrating', len(record['pages']), len(record['pages']))


def compact_json(path, value):
    """Compact only published numeric results, without changing project writes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.compact-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def finalize_output(output, record):
    """Publish complete page data and retain OCR source text before cleanup."""
    output = Path(output)
    measure = validate_measure(load(output / 'measure.json'), record['pages'])
    expected_names = {page['name'] for page in record['pages']}
    debug = load(output / 'measure.debug.json')
    if set(debug.get('font_size', {})) != expected_names:
        raise ValueError('逐字分析輸出頁面不完整')
    if record['options']['method'] == 'ocr_aligned':
        validate_ocr_output(load(output / 'measure_ocr.json'), measure, record['pages'])
    characters = character_pages(output, record['pages'], record['options']['method'])
    if set(characters) != {page['id'] for page in record['pages']}:
        raise ValueError('逐字框輸出頁面不完整')
    for page in record['pages']:
        validate_character_boxes(characters[page['id']], page)
        compact_json(output / 'page-measures' / f'{page["id"]}.json', measure['pages'][page['name']])
        compact_json(output / 'page-characters' / f'{page["id"]}.json', characters[page['id']])
    compact_json(output / 'measure.json', measure)
    for page in record['pages']:
        if load(output / 'page-measures' / f'{page["id"]}.json') != measure['pages'][page['name']]:
            raise ValueError('逐頁量測寫入不完整')
        saved_characters = validate_character_boxes(load(output / 'page-characters' / f'{page["id"]}.json'), page)
        if saved_characters != characters[page['id']]:
            raise ValueError('逐字框寫入不完整')
        with load_overlay(output / 'inpainted' / f'{Path(page["name"]).stem}.npz', (page['width'], page['height'])):
            pass
    (output / 'measure.debug.json').unlink(missing_ok=True)
    if record['options']['method'] != 'ocr_aligned':
        (output / 'measure_ocr.json').unlink(missing_ok=True)
    progressing = output / 'progressing'
    if progressing.is_symlink():
        raise ValueError('分析暫存不可為符號連結')
    if progressing.exists():
        shutil.rmtree(progressing)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--task', type=Path, required=True)
    parser.add_argument('--task-id', required=True)
    parser.add_argument('--images', type=Path, required=True)
    parser.add_argument('--phase', choices=['ctd', 'ocr'])
    parser.add_argument('--windows-job', action='store_true')
    args = parser.parse_args()
    # Join before importing/loading any model or creating any child. If Web died
    # before opening the job, fail safely instead of running an untracked GPU job.
    from .windows_job import WindowsJob, start_guard
    job = WindowsJob.open(args.task_id) if args.windows_job else None
    if args.windows_job and job is None:
        raise RuntimeError('Windows prelayout job no longer exists')
    with job if job else nullcontext():
        if job:
            job.assign_current()
            start_guard(args.task_id)
        run(args)


def run(args):
    record = load(args.task)
    if record['id'] != args.task_id: raise ValueError('任務 ID 不符')
    folder = args.task.parent
    if args.phase:
        device = record.get('device', 'cuda')
        models = preflight(record['options']['method'], device, task_engine(record), record['options'].get('ocr_device', device))
        print(f'預排版 {args.phase} 真實模型推理 · 設備：{device}', flush=True)
        if args.phase == 'ctd': run_ctd(folder, record, args.images, models)
        else: run_ocr(folder, record, args.images, models)
        return
    verify_sources(record, args.images)
    images = folder / 'input'; images.mkdir()
    for page in record['pages']:
        shutil.copyfile(args.images / page['name'], images / page['name'])
    phases = ['ctd'] + (['ocr'] if record['options']['method'] == 'ocr_aligned' else [])
    for phase in phases:
        subprocess.run([sys.executable, '-m', 'prelayout_core.worker', '--task', str(args.task), '--task-id', args.task_id,
                        '--images', str(images), '--phase', phase], check=True)
    if record['options'].get('bubble_centroid'):
        progress(folder, 'aligning', 0, len(record['pages']))
        python = os.environ.get('COMIC_MANGALENS_PYTHON') or os.environ.get('COMIC_DETECTION_PYTHON') or sys.executable
        # The prelayout wrapper adds its own site-packages to PYTHONPATH. The
        # isolated detector must use its own torch and ultralytics installation.
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        subprocess.run([python, '-m', 'prelayout_core.mangalens', '--images', str(images),
                        '--device', record.get('device', 'cuda')], env=env, check=True)
    progress(folder, 'publishing', len(record['pages']), len(record['pages']))
    finalize_output(images / 'ctd', record)
    (images / 'ctd').rename(folder / 'output')
    atomic_json(folder / 'output' / 'complete.json', {'pages': [page['name'] for page in record['pages']], 'inpainted': True})


if __name__ == '__main__':
    main()
