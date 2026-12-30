from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from prelayout_core.data import identifier, read_json, validate_items, validate_measure, parse_translation, export_item, match_translation
from prelayout_core.characters import validate_character_boxes
from prelayout_core.preview import compose_inpainted, load_overlay
from prelayout_core.ocr_export import ocr_translation, validate_ocr_output
from .text_replacements import replacement, validate_request, remap_annotations
from .question_records import chronological_records, rebind_imported_records, validate_question_records, validate_records
from .import_metadata import labelplus_indices, merge_template, preserve_item_information
from .import_line_breaks import (LINE_BREAK_SUGGESTIONS_VERSION, imported_sources, suggestions_for_page,
                                apply_ctd_defaults, cancel_changed_pending_defaults, refresh_changed_layouts,
                                upgrade_saved_suggestions, validate_archived_suggestions)
from .discussion_export import render_discussion
from .offline_export import export_offline


class Conflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


_IS_WINDOWS = os.name == 'nt'
# A short-lived reader without FILE_SHARE_DELETE can temporarily block replace.
# Keep the old file intact; retry only Windows access/sharing/lock violations.
_REPLACE_RETRY_DELAYS = (.01, .02, .04, .08, .1, .15, .2, .3)


def _replace_json(temporary, path):
    delays = iter(_REPLACE_RETRY_DELAYS)
    while True:
        try:
            os.replace(temporary, path)
            return
        except OSError as exc:
            if not _IS_WINDOWS or getattr(exc, 'winerror', None) not in (5, 32, 33):
                raise
            delay = next(delays, None)
            if delay is None:
                raise
            time.sleep(delay)


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode()
    fd, temporary = tempfile.mkstemp(prefix='.writing-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        _replace_json(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def filename(value):
    if not isinstance(value, str) or not value or Path(value).name != value or '\\' in value or any(ord(c) < 32 for c in value):
        raise ValueError('檔名不可包含路徑或控制字元')
    return value


def natural(value):
    return [int(v) if v.isdigit() else v.casefold() for v in re.split(r'(\d+)', value)]


class PrelayoutStore:
    def __init__(self, root: Path, forbidden=()):
        self.root = Path(root).resolve()
        for directory in forbidden:
            directory = Path(directory).resolve()
            if self.root == directory or self.root in directory.parents or directory in self.root.parents:
                raise ValueError('預排版資料目錄不可與修圖 projects／jobs 目錄重疊')
        self.projects = self.root / 'projects'
        self._locks = {}
        self._guard = threading.Lock()
        self.preview_slots = threading.BoundedSemaphore(2)
        self._readers = {}
        self._line_break_cache = OrderedDict()
        self._line_break_cache_bytes = 0

    @contextmanager
    def lock(self, pid):
        with self._guard:
            lock = self._locks.setdefault(pid, threading.RLock())
        with lock:
            yield

    def directory(self, pid):
        if not re.fullmatch(r'pl_[a-f0-9]{32}', pid):
            raise KeyError('預排版項目不存在')
        path = self.projects / pid
        if not path.is_dir() or path.is_symlink():
            raise KeyError('預排版項目不存在')
        return path

    @contextmanager
    def reader(self, pid):
        # Immutable asset references remain readable during save/import; deletion waits by conflict.
        with self.lock(pid):
            project, root = self.read(pid), self.directory(pid)
            self._readers[pid] = self._readers.get(pid, 0) + 1
        try:
            yield project, root
        finally:
            with self.lock(pid):
                self._readers[pid] -= 1

    def delete(self, pid):
        with self.lock(pid):
            if self._readers.get(pid):
                raise Conflict('項目正在讀取或封存，請稍後再刪除')
            shutil.rmtree(self.directory(pid))

    def read(self, pid):
        return read_json((self.directory(pid) / 'project.json').read_bytes())

    def write(self, project):
        project['updated_at'] = now()
        atomic_json(self.directory(project['id']) / 'project.json', project)

    def update_groups(self, pid, expected_revision, names, fonts=None, apply_font_groups=None):
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError('預期項目修訂無效')
        with self.lock(pid):
            project = self.read(pid)
            if project['revision'] != expected_revision:
                raise Conflict('項目已有更新，請重新載入分組')
            if not isinstance(names, list) or len(names) > 1000:
                raise ValueError('分組格式錯誤或超過 1,000 組')
            existing = project.get('template', {}).get('groupList', [])
            if isinstance(existing, list) and len(names) < len(existing):
                raise ValueError('不能刪除既有分組')
            groups, seen = [], set()
            for index, value in enumerate(names):
                if not isinstance(value, str):
                    raise ValueError('分組名稱格式錯誤')
                name = value.strip()
                if not name or len(name) > 80:
                    raise ValueError('分組名稱須為 1 至 80 個字元')
                key = name.casefold()
                if key in seen:
                    raise ValueError(f'分組名稱重複：{name}')
                seen.add(key)
                previous = existing[index] if isinstance(existing, list) and index < len(existing) else None
                group = copy.deepcopy(previous) if isinstance(previous, dict) else {}
                group['name'] = name
                groups.append(group)
            if fonts is not None:
                if not isinstance(fonts, dict):
                    raise ValueError('分組字體格式錯誤')
                for key, font in fonts.items():
                    if (not isinstance(key, str) or not re.fullmatch(r'0|[1-9][0-9]*', key)
                            or len(key) > 4 or int(key) >= len(groups)):
                        raise ValueError('分組字體索引無效')
                    if font is not None and (not isinstance(font, str) or not font.strip()
                            or len(font) > 512 or re.search(r'[\x00-\x1f\x7f-\x9f]', font)):
                        raise ValueError('分組字體須為 1 至 512 個字元且不可含控制字元')
                for key, font in fonts.items():
                    if font is None:
                        groups[int(key)].pop('font', None)
                    else:
                        groups[int(key)]['font'] = font
            apply_keys = None
            if apply_font_groups is not None:
                if not isinstance(apply_font_groups, list):
                    raise ValueError('套用分組字體清單格式錯誤')
                apply_keys = set()
                for key in apply_font_groups:
                    if (not isinstance(key, str) or key in apply_keys
                            or key not in (fonts or {}) or fonts[key] is None):
                        raise ValueError('套用分組字體索引無效或重複')
                    apply_keys.add(key)
            applied_fonts = {int(key): font for key, font in (fonts or {}).items()
                             if font is not None and (apply_keys is None or key in apply_keys)}
            if applied_fonts:
                root = self.directory(pid)
                for page in project['pages']:
                    state = read_json((root / page['state']).read_bytes())
                    changed = False
                    for item in state['items']:
                        group_id = item.get('groupId')
                        if type(group_id) is not int or group_id not in applied_fonts:
                            continue
                        font = applied_fonts[group_id]
                        if item.get('font') != font:
                            item.update(font=font, match_status='manual')
                            changed = True
                    if not changed:
                        continue
                    revision = page['revision'] + 1
                    relative = f'pages/{page["id"]}/{revision}-{identifier()}.json'
                    state['revision'] = revision
                    atomic_json(root / relative, state)
                    page.update(revision=revision, state=relative)
                    page.pop('reviewed_revision', None)
            # Publish the new groups and every affected immutable page in one manifest write.
            project.setdefault('template', {})['groupList'] = groups
            project['revision'] += 1
            self.write(project)
            return project

    def replace_group_template(self, pid, expected_revision, groups, mapping):
        """Replace defaults and remap references without changing individual text styles."""
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError('預期項目修訂無效')
        if not isinstance(groups, list) or len(groups) > 1000:
            raise ValueError('分組格式錯誤或超過 1,000 組')
        normalized, seen = [], set()
        for value in groups:
            if not isinstance(value, dict) or set(value) - {'name', 'font', 'color', 'font_file'}:
                raise ValueError('分組設定欄位無效')
            group = {}
            for key, limit in (('name', 80), ('font', 512), ('font_file', 255)):
                if key != 'name' and key not in value:
                    continue
                field = value.get(key)
                if (not isinstance(field, str) or not field.strip() or len(field) > limit
                        or re.search(r'[\x00-\x1f\x7f-\x9f]', field)):
                    raise ValueError('分組名稱、字體或檔名無效')
                group[key] = field.strip()
            if group['name'].casefold() in seen:
                raise ValueError('分組名稱重複')
            seen.add(group['name'].casefold())
            if 'font_file' in group:
                filename(group['font_file'])
                if group['font_file'] in {'.', '..'}:
                    raise ValueError('字體檔名無效')
            if 'color' in value:
                color = value['color']
                if not isinstance(color, str) or not re.fullmatch(r'#?[0-9a-fA-F]{6}', color):
                    raise ValueError('分組顏色須為六位十六進位值')
                group['color'] = color.removeprefix('#').upper()
            normalized.append(group)
        if not isinstance(mapping, dict):
            raise ValueError('分組對應格式錯誤')
        with self.lock(pid):
            project = self.read(pid)
            if project['revision'] != expected_revision:
                raise Conflict('項目已有更新，請重新載入分組')
            existing = project.get('template', {}).get('groupList', [])
            indices = {}
            for source, target in mapping.items():
                if (not isinstance(source, str) or not re.fullmatch(r'0|[1-9][0-9]{0,3}', source)
                        or int(source) >= len(existing) or type(target) is not int
                        or not 0 <= target < len(normalized)):
                    raise ValueError('分組對應索引無效')
                indices[int(source)] = target
            root, pending = self.directory(pid), []
            # Validate all references before writing any immutable page files.
            for page in project['pages']:
                state = read_json((root / page['state']).read_bytes())
                changed = False
                for item in state['items']:
                    source = item.get('groupId')
                    if source is None or (type(source) is int and source == -1):
                        continue
                    if type(source) is not int or source not in indices:
                        raise ValueError('使用中的分組缺少有效對應')
                    target = indices[source]
                    if target != source:
                        item['groupId'] = target
                        changed = True
                if changed:
                    pending.append((page, state))
            for page, state in pending:
                previous_revision = page['revision']
                revision = previous_revision + 1
                relative = f'pages/{page["id"]}/{revision}-{identifier()}.json'
                state['revision'] = revision
                atomic_json(root / relative, state)
                page.update(revision=revision, state=relative)
                if page.get('reviewed_revision') == previous_revision:
                    page['reviewed_revision'] = revision
            project.setdefault('template', {})['groupList'] = normalized
            project['revision'] += 1
            self.write(project)
            return project

    def question_records(self, pid):
        with self.lock(pid):
            project = self.read(pid)
            return validate_question_records(project['template'].get('questionRecords', {'version': 0, 'records': []}))

    def save_question_records(self, pid, expected_version, records):
        if type(expected_version) is not int or expected_version < 0:
            raise ValueError('疑問記錄版本無效')
        records = validate_records(records)
        with self.lock(pid):
            project = self.read(pid)
            current = validate_question_records(project['template'].get('questionRecords', {'version': 0, 'records': []}))
            # A lost response can safely be retried without an operation log or another write.
            if records == current['records']:
                return current
            if expected_version != current['version']:
                raise Conflict('疑問記錄已有更新，請重新載入後再儲存')
            result = {'version': current['version'] + 1, 'records': records}
            project['template']['questionRecords'] = result
            project['revision'] += 1
            self.write(project)
            return copy.deepcopy(result)

    def list(self):
        if not self.projects.exists():
            return []
        result = []
        for path in self.projects.glob('pl_*/project.json'):
            with self.lock(path.parent.name):
                try:
                    result.append(self.read(path.parent.name))
                except (KeyError, FileNotFoundError, ValueError):
                    continue
        return sorted(result, key=lambda p: p['updated_at'], reverse=True)

    def create(self, name, uploads):
        if not uploads:
            raise ValueError('請上傳原圖')
        pid = identifier('pl')
        self.projects.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix='.create-', dir=self.projects))
        try:
            (folder / 'originals').mkdir()
            pages, names, stems = [], set(), set()
            for name_in, data in sorted(uploads, key=lambda f: natural(f[0])):
                if name_in.startswith('._'):
                    continue
                name_in = filename(name_in)
                if Path(name_in).suffix.lower() not in ('.png', '.jpg', '.jpeg'):
                    raise ValueError('原圖只接受 PNG／JPG／JPEG')
                stem = Path(name_in).stem.casefold()
                if name_in.casefold() in names or stem in stems:
                    raise ValueError('圖片檔名或 stem 重複')
                names.add(name_in.casefold()); stems.add(stem)
                with Image.open(io.BytesIO(data)) as image:
                    if image.format not in ('PNG', 'JPEG'):
                        raise ValueError('原圖內容必須是 PNG／JPEG')
                    if image.getexif().get(274, 1) != 1:
                        raise ValueError(f'{name_in} 含 EXIF 旋轉，請先統一圖片方向以免排版錯位')
                    width, height = image.size
                    if width * height > 120_000_000:
                        raise ValueError('單張圖片超過 1.2 億像素')
                    image.load()
                (folder / 'originals' / name_in).write_bytes(data)
                page_id = identifier('p')
                relative = f'pages/{page_id}/0.json'
                atomic_json(folder / relative, {'revision': 0, 'items': [], 'operations': []})
                pages.append({'id': page_id, 'name': name_in, 'width': width, 'height': height,
                              'sha256': hashlib.sha256(data).hexdigest(), 'revision': 0, 'state': relative, 'clean': None})
            if not pages:
                raise ValueError('沒有可用原圖')
            project = {'id': pid, 'schema_version': 1, 'name': str(name).strip()[:80] or '未命名預排版',
                       'created_at': now(), 'updated_at': now(), 'pages': pages, 'revision': 0,
                       'template': {'version': [1, 0], 'groupList': [], 'comment': ''}, 'detection_id': None}
            atomic_json(folder / 'project.json', project)
            folder.rename(self.projects / pid)
            return project
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def page(self, pid, page_id):
        with self.lock(pid):
            return self._page(pid, page_id)

    def _page(self, pid, page_id):
        project = self.read(pid)
        page = next((p for p in project['pages'] if p['id'] == page_id), None)
        if page is None:
            raise KeyError('頁面不存在')
        state = read_json((self.directory(pid) / page['state']).read_bytes())
        state = self._line_break_state(pid, page, state)
        measure, characters = [], []
        did = project.get('detection_id')
        if did:
            path = self.directory(pid) / 'detections' / did / 'output' / 'measure.json'
            page_path = path.parent / 'page-measures' / f'{page_id}.json'
            if page_path.exists():
                measure = read_json(page_path.read_bytes())
            elif path.exists():
                data = read_json(path.read_bytes())
                measure = data.get('pages', {}).get(page['name'], [])
            character_path = path.parent / 'page-characters' / f'{page_id}.json'
            if not character_path.is_file():
                raise ValueError('缺少正式單字框資料，請重新偵測')
            characters = validate_character_boxes(read_json(character_path.read_bytes()), page)
        state.pop('line_break_sources', None)
        return {**page, **state, 'measure': measure, 'character_boxes': characters}

    def _line_break_state(self, pid, page, state):
        if (state.get('line_break_suggestions_version') == LINE_BREAK_SUGGESTIONS_VERSION
                or not {'line_break_sources', 'line_break_suggestions'} & state.keys()):
            return state
        # Immutable state references key a bounded, read-only lazy-upgrade cache.
        path = self.directory(pid) / page['state']
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        with self._guard:
            cached = self._line_break_cache.get(key)
            if cached is not None:
                self._line_break_cache.move_to_end(key)
                return {**state, **copy.deepcopy(cached[0])}
        upgraded = upgrade_saved_suggestions(state)
        metadata = {key: upgraded[key] for key in ('line_break_suggestions', 'line_break_suggestions_version')}
        size = 4 * sum(len(option['text']) + len(value['original_text'])
                       for value in metadata['line_break_suggestions'].values() for option in value['candidates'])
        # A single pathological page may exceed the cache budget; never retain it unboundedly.
        if size <= 64 * 1024 * 1024:
            with self._guard:
                self._line_break_cache[key] = (copy.deepcopy(metadata), size)
                self._line_break_cache_bytes += size
                while len(self._line_break_cache) > 32 or self._line_break_cache_bytes > 64 * 1024 * 1024:
                    _, (_, removed_size) = self._line_break_cache.popitem(last=False)
                    self._line_break_cache_bytes -= removed_size
        return {**state, **metadata}

    def save_page(self, pid, page_id, revision, items, operation_id):
        with self.lock(pid):
            project = self.read(pid)
            page = next((p for p in project['pages'] if p['id'] == page_id), None)
            if page is None:
                raise KeyError('頁面不存在')
            state = read_json((self.directory(pid) / page['state']).read_bytes())
            state = self._line_break_state(pid, page, state)
            if operation_id in state.get('operations', []):
                return self.page(pid, page_id)
            if revision != page['revision']:
                raise Conflict('此頁已有較新版本，請保留草稿並重新載入')
            items = validate_items(items, page['width'], page['height'])
            cancel_changed_pending_defaults(state, items)
            refresh_changed_layouts(state, items)
            updated = page['revision'] + 1
            relative = f'pages/{page_id}/{updated}-{identifier()}.json'
            operations = (state.get('operations', []) + [operation_id])[-128:]
            atomic_json(self.directory(pid) / relative, {**state, 'revision': updated, 'items': items, 'operations': operations})
            page.update(revision=updated, state=relative)
            page.pop('reviewed_revision', None)
            project['revision'] += 1
            self.write(project)
            return self.page(pid, page_id)

    @staticmethod
    def _replacement_summary(changes):
        return {'pages': len({change['page_id'] for change in changes}),
                'items': len(changes), 'occurrences': sum(change.get('occurrences', 1) for change in changes)}

    def _replacement_candidates(self, pid, project, find, substitute, mode=None):
        matches = []
        root = self.directory(pid)
        for number, page in enumerate(project['pages'], 1):
            state = read_json((root / page['state']).read_bytes())
            for item in state['items']:
                before = item['text']
                after, count = replacement(before, find, substitute, mode)
                if not count or before == after:
                    continue
                if len(after) > 50000:
                    raise ValueError('替換後文字超過每框 50,000 個字元')
                matches.append({'page_number': number, 'page_name': page['name'],
                                'page_id': page['id'], 'item_id': item['_id'],
                                'before': before, 'after': after, 'occurrences': count})
        return matches

    def preview_text_replacements(self, pid, find, substitute, mode=None):
        validate_request(find, substitute, mode)
        with self.lock(pid):
            project = self.read(pid)
            matches = self._replacement_candidates(pid, project, find, substitute, mode)
            return {'project_revision': project['revision'], 'matches': matches,
                    'summary': self._replacement_summary(matches)}

    @staticmethod
    def _validate_operation_id(value):
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            raise ValueError('操作 ID 須為 1 至 100 個字元')

    def _replacement_record(self, pid, entry):
        return read_json((self.directory(pid) / entry['record']).read_bytes())

    def _replacement_entry(self, project, operation_id):
        return next((entry for entry in project.get('text_replacements', [])
                     if entry['operation_id'] == operation_id), None)

    def _record_path(self, operation_id):
        return f'text-replacements/{hashlib.sha256(operation_id.encode()).hexdigest()}.json'

    def _publish_text_changes(self, pid, project, changes, entry, record):
        """Write immutable pages and operation record before the one manifest publication."""
        root = self.directory(pid)
        grouped = {}
        for change in changes:
            grouped.setdefault(change['page_id'], {})[change['item_id']] = change
        for page in project['pages']:
            selected = grouped.get(page['id'])
            if not selected:
                continue
            state = read_json((root / page['state']).read_bytes())
            items = copy.deepcopy(state['items'])
            for item in items:
                change = selected.get(item['_id'])
                if change:
                    styles = item.get('customStyles')
                    styles = styles if isinstance(styles, dict) else {}
                    marks = styles.get('annotations')
                    if entry['kind'] == 'apply' and isinstance(marks, list) and marks:
                        request = record['request']
                        change['marks_before'] = marks
                        change['marks_after'] = remap_annotations(
                            item['text'], request['find'], request['replacement'], marks, request.get('mode'))
                    if 'marks_before' in change:
                        undo = entry['kind'] == 'undo'
                        updated = change['marks_before' if undo else 'marks_after']
                        if updated:
                            styles['annotations'] = updated
                            item['customStyles'] = styles
                        else:
                            styles.pop('annotations', None)
                            if not styles:
                                item.pop('customStyles', None)
                    item['text'] = change['after']
            # Also checks the resulting text cap and all existing item constraints.
            items = validate_items(items, page['width'], page['height'])
            cancel_changed_pending_defaults(state, items)
            revision = page['revision'] + 1
            relative = f'pages/{page["id"]}/{revision}-{identifier()}.json'
            atomic_json(root / relative, {**state, 'revision': revision, 'items': items})
            was_reviewed = page.get('reviewed_revision') == page['revision']
            page.update(revision=revision, state=relative)
            if record.get('repair_mode') and was_reviewed:
                page['reviewed_revision'] = revision
            else:
                page.pop('reviewed_revision', None)
        atomic_json(root / entry['record'], record)
        project.setdefault('text_replacements', []).append(entry)
        project['revision'] += 1
        self.write(project)

    def apply_text_replacements(self, pid, find, substitute, expected_revision, selected, operation_id, mode=None):
        validate_request(find, substitute, mode)
        self._validate_operation_id(operation_id)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError('預期項目修訂無效')
        if not isinstance(selected, list) or any(not isinstance(key, dict) or
                set(key) != {'page_id', 'item_id'} or
                not isinstance(key['page_id'], str) or not isinstance(key['item_id'], str)
                for key in selected):
            raise ValueError('選取文字格式無效')
        keys = [(key['page_id'], key['item_id']) for key in selected]
        if len(keys) != len(set(keys)):
            raise ValueError('選取文字不可重複')
        request = {'find': find, 'replacement': substitute, 'expected_revision': expected_revision,
                   'selected': [{'page_id': page_id, 'item_id': item_id} for page_id, item_id in sorted(keys)]}
        if mode:
            request['mode'] = mode
        with self.lock(pid):
            project = self.read(pid)
            existing = self._replacement_entry(project, operation_id)
            if existing:
                if existing['kind'] != 'apply' or self._replacement_record(pid, existing)['request'] != request:
                    raise Conflict('操作 ID 已用於不同請求')
                return {'project': project, 'operation': {'operation_id': operation_id,
                        'summary': existing['summary']}, 'summary': existing['summary']}
            if project['revision'] != expected_revision:
                raise Conflict('文字替換預覽已過期，請重新預覽')
            candidates = self._replacement_candidates(pid, project, find, substitute, mode)
            by_key = {(match['page_id'], match['item_id']): match for match in candidates}
            if not set(keys).issubset(by_key):
                raise Conflict('選取文字已變更，請重新預覽')
            changes = [by_key[key] for key in sorted(keys)]
            summary = self._replacement_summary(changes)
            if changes:
                entry = {'operation_id': operation_id, 'kind': 'apply',
                         'record': self._record_path(operation_id), 'summary': summary}
                record = {'kind': 'apply', 'request': request, 'changes': changes, 'repair_mode': mode}
                self._publish_text_changes(pid, project, changes, entry, record)
            return {'project': project, 'operation': {'operation_id': operation_id, 'summary': summary},
                    'summary': summary}

    def _latest_text_replacement(self, project):
        undone = {entry['target'] for entry in project.get('text_replacements', []) if entry['kind'] == 'undo'}
        return next((entry for entry in reversed(project.get('text_replacements', []))
                     if entry['kind'] == 'apply' and entry['operation_id'] not in undone), None)

    def _check_text_undo(self, pid, project, entry):
        record = self._replacement_record(pid, entry)
        states = {}
        root = self.directory(pid)
        for page in project['pages']:
            states[page['id']] = {}
            for item in read_json((root / page['state']).read_bytes())['items']:
                styles = item.get('customStyles')
                marks = styles.get('annotations') if isinstance(styles, dict) else None
                states[page['id']][item['_id']] = (item['text'], marks or [])
        for change in record['changes']:
            text, marks = states.get(change['page_id'], {}).get(change['item_id'], (None, []))
            if text != change['after']:
                raise Conflict('文字已變更或文字框已刪除，無法撤銷整批替換')
            if marks != change.get('marks_after', []):
                raise Conflict('標註已變更，無法撤銷整批替換')
        return record['changes']

    def latest_text_replacement(self, pid):
        with self.lock(pid):
            project = self.read(pid)
            entry = self._latest_text_replacement(project)
            if entry is None:
                return {'operation': None, 'can_undo': False}
            try:
                self._check_text_undo(pid, project, entry)
                can_undo = True
            except Conflict:
                can_undo = False
            request = self._replacement_record(pid, entry)['request']
            return {'operation': {'operation_id': entry['operation_id'], 'summary': entry['summary'],
                                  'find': request['find'], 'replacement': request['replacement'], **({'mode': request['mode']} if request.get('mode') else {})},
                    'can_undo': can_undo}

    def undo_text_replacement(self, pid, operation_id, expected_revision, undo_operation_id):
        self._validate_operation_id(operation_id)
        self._validate_operation_id(undo_operation_id)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError('預期項目修訂無效')
        request = {'operation_id': operation_id, 'expected_revision': expected_revision}
        with self.lock(pid):
            project = self.read(pid)
            existing = self._replacement_entry(project, undo_operation_id)
            if existing:
                if existing['kind'] != 'undo' or self._replacement_record(pid, existing)['request'] != request:
                    raise Conflict('操作 ID 已用於不同請求')
                return {'project': project, 'summary': existing['summary']}
            if project['revision'] != expected_revision:
                raise Conflict('項目已有更新，請重新載入後撤銷')
            entry = self._latest_text_replacement(project)
            if entry is None or entry['operation_id'] != operation_id:
                raise Conflict('只能撤銷最近一次尚未撤銷的文字替換')
            original = self._check_text_undo(pid, project, entry)
            changes = [{**change, 'before': change['after'], 'after': change['before']}
                       for change in original]
            summary = entry['summary']
            undo_entry = {'operation_id': undo_operation_id, 'kind': 'undo',
                          'target': operation_id, 'record': self._record_path(undo_operation_id),
                          'summary': summary}
            self._publish_text_changes(pid, project, changes, undo_entry,
                                       {'kind': 'undo', 'request': request, 'changes': changes,
                                        'repair_mode': self._replacement_record(pid, entry).get('repair_mode')})
            return {'project': project, 'summary': summary}

    def review_page(self, pid, page_id, expected_revision, reviewed):
        if type(expected_revision) is not int or expected_revision < 0 or type(reviewed) is not bool:
            raise ValueError('完成狀態或預期修訂格式無效')
        with self.lock(pid):
            project = self.read(pid)
            page = next((p for p in project['pages'] if p['id'] == page_id), None)
            if page is None:
                raise KeyError('頁面不存在')
            if page['revision'] != expected_revision:
                raise Conflict('此頁已有較新版本，請重新載入後再標記完成')
            if reviewed:
                page['reviewed_revision'] = page['revision']
                state = read_json((self.directory(pid) / page['state']).read_bytes())
                if state.get('line_break_pending_ids'):
                    relative = f'pages/{page_id}/{page["revision"]}-{identifier()}.json'
                    atomic_json(self.directory(pid) / relative, {**state, 'line_break_pending_ids': []})
                    page['state'] = relative
            else:
                page.pop('reviewed_revision', None)
            project['revision'] += 1
            self.write(project)
            return self.page(pid, page_id)

    def translation(self, pid):
        project = self.read(pid)
        template = copy.deepcopy(project['template'])
        if 'questionRecords' in template:
            questions = template['questionRecords']
            questions['records'] = chronological_records(questions.get('records', []))
        return {**template, 'transMap': {
            page['name']: [export_item(item) for item in read_json((self.directory(pid) / page['state']).read_bytes())['items']]
            for page in project['pages']}}

    def ocr_translation(self, pid):
        with self.lock(pid):
            project = self.read(pid)
            did = project.get('detection_id')
            if not did:
                raise ValueError('尚無已完成的 OCR，請執行「OCR 對齊逐字計算」')
            if not isinstance(did, str) or not re.fullmatch(r'd_[a-f0-9]{32}', did):
                raise ValueError('已發布的 OCR 任務編號無效')
            folder = self.directory(pid) / 'detections' / did
            task = read_json((folder / 'task.json').read_bytes())
            if (not isinstance(task, dict) or task.get('id') != did
                    or task.get('project_id') != pid or task.get('state') != 'completed'):
                raise ValueError('OCR 任務與已發布結果不一致')
            options = task.get('options')
            if not isinstance(options, dict) or options.get('method') != 'ocr_aligned':
                raise ValueError('此偵測未執行 OCR，請執行「OCR 對齊逐字計算」後匯出')
            source_pages = [{key: page[key] for key in ('id', 'name', 'width', 'height', 'sha256')}
                            for page in project['pages']]
            if task.get('pages') != source_pages:
                raise ValueError('OCR 任務原圖與目前項目不一致')
            output = folder / 'output'
            complete = read_json((output / 'complete.json').read_bytes())
            if not isinstance(complete, dict) or complete.get('pages') != [page['name'] for page in project['pages']]:
                raise ValueError('OCR 已發布結果頁面不完整')
            raw = output / 'measure_ocr.json'
            if not raw.is_file():
                raise ValueError('此偵測未保留 OCR 原文，請重新執行「OCR 對齊逐字計算」後匯出')
            measure = read_json((output / 'measure.json').read_bytes())
            return ocr_translation(read_json(raw.read_bytes()), measure, project['pages'])

    def discussion(self, pid):
        # Read the title, current question records and every page as one snapshot.
        with self.lock(pid):
            title = self.read(pid)['name']
            data = self.translation(pid)
        safe_name = re.sub(r'[\\/\x00-\x1f\x7f]', '_', title).strip(' .') or '項目'
        return f'{safe_name}_疑問記錄.md', render_discussion(data, title)

    def export_offline(self, pid):
        return export_offline(self, pid)

    def import_translation(self, pid, raw, kind, expected_revision, apply=False, apply_ctd_breaks=False):
        if type(apply_ctd_breaks) is not bool:
            raise ValueError('套用 CTD 斷句選項須為布林值')
        with self.lock(pid):
            project = self.read(pid)
            if project['revision'] != expected_revision:
                raise Conflict('項目已更新，請重新預覽匯入內容')
            data = merge_template(project['template'], parse_translation(raw, kind), project['pages'])
            original_indices = labelplus_indices(raw) if kind == 'labelplus' else {}
            previous_questions = project['template'].get('questionRecords')
            if 'questionRecords' in data:
                data['questionRecords'] = validate_question_records(data['questionRecords'])
            elif previous_questions is not None:
                data['questionRecords'] = validate_question_records(previous_questions)
            mapping, unknown = {}, []
            for name, items in data['transMap'].items():
                page = next((p for p in project['pages'] if p['name'] == name), None)
                if page is None:
                    candidates = [p for p in project['pages'] if Path(p['name']).stem.casefold() == Path(name).stem.casefold()]
                    page = candidates[0] if len(candidates) == 1 else None
                if page is None:
                    unknown.append(name); continue
                if page['id'] in mapping:
                    raise ValueError('多個譯稿頁面對應到同一圖片')
                previous_items = read_json((self.directory(pid) / page['state']).read_bytes())['items']
                items = preserve_item_information(previous_items, items, original_indices.get(name))
                mapping[page['id']] = validate_items(items, page['width'], page['height'])
            if unknown:
                raise ValueError('譯稿找不到對應原圖：' + '、'.join(unknown[:12]))
            summary = {'pages': len(mapping), 'items': sum(map(len, mapping.values())),
                       'groups': data.get('groupList', []), 'project_revision': project['revision']}
            if not apply:
                return summary
            sources_by_page = {page_id: imported_sources(items) for page_id, items in mapping.items()}
            detection_measure = {}
            if project.get('detection_id'):
                output = self.directory(pid) / 'detections' / project['detection_id'] / 'output'
                detection_measure = read_json((output / 'measure.json').read_bytes())
            measures = detection_measure.get('pages', {})
            if kind == 'labelplus':
                for items in mapping.values():
                    for item in items:
                        item['match_status'] = 'unmatched'
                if project.get('detection_id'):
                    imported = {**data, 'transMap': {page['name']: mapping[page['id']]
                                for page in project['pages'] if page['id'] in mapping}}
                    matched = match_translation(imported, detection_measure, self.directory(pid) / 'originals')
                    for page in project['pages']:
                        if page['id'] in mapping:
                            mapping[page['id']] = validate_items(matched['transMap'][page['name']], page['width'], page['height'])
            if 'questionRecords' in data:
                current = validate_question_records(previous_questions if previous_questions is not None else {'version': 0, 'records': []})
                incoming = data['questionRecords']
                incoming['records'] = rebind_imported_records(incoming['records'], project['pages'], mapping)
                incoming['version'] = (current['version'] if incoming['records'] == current['records']
                                       else max(current['version'], incoming['version']) + 1)
            # Build every immutable page revision first, then publish a single manifest.
            for page in project['pages']:
                if page['id'] not in mapping:
                    continue
                items = mapping[page['id']]
                revision = page['revision'] + 1
                relative = f'pages/{page["id"]}/{revision}-{identifier()}.json'
                page_state = {'revision': revision, 'items': items, 'operations': []}
                sources = sources_by_page[page['id']]
                page_state['line_break_sources'] = sources
                page_state['line_break_suggestions_version'] = LINE_BREAK_SUGGESTIONS_VERSION
                page_state['line_break_suggestions'] = suggestions_for_page(
                    sources, items, page, measures.get(page['name'], []), use_matches=kind == 'labelplus')
                if apply_ctd_breaks:
                    if project.get('detection_id'):
                        apply_ctd_defaults(items, page_state['line_break_suggestions'], sources)
                    else:
                        page_state['line_break_pending_ids'] = list(sources)
                atomic_json(self.directory(pid) / relative, page_state)
                page.update(revision=revision, state=relative)
                page.pop('reviewed_revision', None)
            project['template'] = {k: v for k, v in data.items() if k != 'transMap'}
            project['revision'] += 1
            (self.directory(pid) / 'imports').mkdir(exist_ok=True)
            (self.directory(pid) / 'imports' / f'{identifier()}.{kind}').write_bytes(raw)
            if kind == 'labelplus':
                atomic_json(self.directory(pid) / 'imports' / f'{identifier()}_meo.json', data)
            self.write(project)
            return project

    def clean_images(self, pid, uploads, expected_revision=None):
        with self.lock(pid):
            project = self.read(pid)
            if expected_revision is not None and project['revision'] != expected_revision:
                raise Conflict('項目已有更新，請重新上傳去字圖')
            root = self.directory(pid)
            pending, seen = [], set()
            for name, data in uploads:
                if name.startswith('._'):
                    continue
                filename(name)
                if Path(name).suffix.lower() not in ('.png', '.jpg', '.jpeg'):
                    raise ValueError('去字圖只接受 PNG／JPG／JPEG')
                matches = [p for p in project['pages'] if p['name'] == name or Path(p['name']).stem.casefold() == Path(name).stem.casefold()]
                if len(matches) != 1 or matches[0]['id'] in seen:
                    raise ValueError(f'去字圖無法唯一配對：{name}')
                page = matches[0]; seen.add(page['id'])
                with Image.open(io.BytesIO(data)) as image:
                    if image.format not in ('PNG', 'JPEG') or image.size != (page['width'], page['height']) or image.getexif().get(274, 1) != 1:
                        raise ValueError(f'去字圖尺寸／方向不一致：{name}')
                    image.load()
                relative = f'clean/{identifier()}{Path(name).suffix.lower()}'
                pending.append((page, relative, data))
            for page, relative, data in pending:
                (root / 'clean').mkdir(exist_ok=True)
                (root / relative).write_bytes(data)
                page['clean'] = relative
                page['clean_kind'] = 'uploaded'
                page.pop('reviewed_revision', None)
            project['revision'] += 1
            self.write(project)
            return project

    @staticmethod
    def _preview_region(page, edge, region):
        if edge is not None and edge not in (384, 768, 1536, 3072):
            raise ValueError('預覽級別無效')
        if region is not None:
            x, y, w, h = region
            if min(x, y) < 0 or min(w, h) < 1 or max(w, h) > 8192 or x + w > page['width'] or y + h > page['height']:
                raise ValueError('局部預覽範圍無效')

    def layer(self, pid, page_id, kind, edge=None, region=None):
        if kind not in ('original', 'overlay'):
            raise ValueError('圖片圖層無效')
        with self.reader(pid) as (project, root):
            page = next((p for p in project['pages'] if p['id'] == page_id), None)
            if page is None:
                raise KeyError('頁面不存在')
            self._preview_region(page, edge, region)
            key = hashlib.sha256(f'layer-v1:{page["sha256"]}:{page["clean"] if kind == "overlay" else "source"}:{edge}:{region}'.encode()).hexdigest()
            if kind == 'original' and edge is None and region is None:
                path = root / 'originals' / page['name']
                with Image.open(path) as source:
                    media = 'image/png' if source.format == 'PNG' else 'image/jpeg'
                return path.read_bytes(), key, media
            if kind == 'overlay':
                if not page.get('clean') or page.get('clean_kind') != 'inpainted':
                    raise KeyError('此頁尚無透明修補層')
                image = load_overlay(root / page['clean'], (page['width'], page['height']))
            else:
                with Image.open(root / 'originals' / page['name']) as source:
                    image = source.convert('RGB')
            with image:
                if region is not None:
                    x, y, w, h = region
                    cropped = image.crop((x, y, x + w, y + h))
                else:
                    cropped = image.copy()
                with cropped:
                    if edge is not None:
                        cropped.thumbnail((edge, edge))
                    payload = io.BytesIO()
                    cropped.save(payload, 'PNG')
            return payload.getvalue(), key, 'image/png'

    def preview(self, pid, page_id, edge=1536, clean=False, region=None):
        # Auxiliary crop/comparison API: render in memory, never persist previews.
        with self.reader(pid) as (project, root):
            page = next((p for p in project['pages'] if p['id'] == page_id), None)
            if page is None:
                raise KeyError('頁面不存在')
            self._preview_region(page, edge, region)
            use_clean = bool(clean and page['clean'])
            key = hashlib.sha256(f'npz-composite-v1:{page["sha256"]}:{page["clean"] if use_clean else "source"}:{edge}:{region}'.encode()).hexdigest()
            if use_clean and page.get('clean_kind') == 'inpainted':
                image = compose_inpainted(root / 'originals' / page['name'], root / page['clean'], region)
            else:
                path = root / (page['clean'] if use_clean else f'originals/{page["name"]}')
                with Image.open(path) as source:
                    if region is not None:
                        x, y, w, h = region
                        image = source.crop((x, y, x + w, y + h)).convert('RGB')
                    else:
                        source.draft('RGB', (edge, edge))
                        image = source.convert('RGB')
            with image:
                image.thumbnail((edge, edge))
                output = io.BytesIO()
                image.save(output, 'JPEG', quality=88)
            return output.getvalue(), key

    def export_archive(self, pid):
        with self.reader(pid) as (project, root):
            self.root.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix='prelayout-', suffix='.zip', dir=self.root)
            os.close(fd)
            try:
                with zipfile.ZipFile(name, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
                    written = set()
                    def write_asset(path, relative):
                        name = f'prelayout/{relative}'
                        if name not in written:
                            archive.write(path, name)
                            written.add(name)
                    archive.writestr('prelayout/project.json', json.dumps(project, ensure_ascii=False))
                    for page in project['pages']:
                        for relative in (f'originals/{page["name"]}', page['state'], page['clean']):
                            if relative:
                                write_asset(root / relative, relative)
                    for path in (root / 'imports').glob('*'):
                        if path.is_file() and not path.is_symlink():
                            write_asset(path, path.relative_to(root))
                    # Only the immutable, published detection referenced by this snapshot belongs in it.
                    did = project.get('detection_id')
                    if did:
                        folder = root / 'detections' / did
                        task = read_json((folder / 'task.json').read_bytes())
                        task.update(pid=None, state='completed')
                        archive.writestr(f'prelayout/detections/{did}/task.json', json.dumps(task, ensure_ascii=False))
                        for path in (folder / 'output').rglob('*'):
                            if path.is_file() and not path.is_symlink():
                                write_asset(path, path.relative_to(root))
                return Path(name)
            except BaseException:
                Path(name).unlink(missing_ok=True)
                raise

    def refresh_imported_line_breaks(self, pid, project, measure):
        # The caller publishes all new immutable page references with the detection in one manifest.
        root = self.directory(pid)
        for page in project['pages']:
            state = read_json((root / page['state']).read_bytes())
            if not state.get('line_break_sources'):
                continue
            options = suggestions_for_page(state['line_break_sources'], state['items'], page, measure['pages'][page['name']])
            updated = {**state, 'line_break_suggestions': options,
                       'line_break_suggestions_version': LINE_BREAK_SUGGESTIONS_VERSION}
            pending = state.get('line_break_pending_ids')
            if pending:
                updated['line_break_pending_ids'] = []
                if page.get('reviewed_revision') != page['revision']:
                    items = copy.deepcopy(state['items'])
                    apply_ctd_defaults(items, options, pending)
                    if items != state['items']:
                        page['revision'] += 1
                        page.pop('reviewed_revision', None)
                        updated.update(revision=page['revision'], items=items, operations=[])
            if updated != state:
                relative = f'pages/{page["id"]}/{page["revision"]}-{identifier()}.json'
                atomic_json(root / relative, updated)
                page['state'] = relative

    def _match_inputs(self, pid, project):
        if not project.get('detection_id'):
            raise ValueError('請先完成 CTD 偵測')
        root = self.directory(pid)
        measure = read_json((root / 'detections' / project['detection_id'] / 'output/measure.json').read_bytes())
        original = self.translation(pid)
        return original, measure, match_translation(original, measure, root / 'originals')

    def matches(self, pid):
        with self.lock(pid):
            project = self.read(pid)
            original, _, data = self._match_inputs(pid, project)
            manual = sum(item.get('match_status') == 'manual' for items in original['transMap'].values() for item in items)
            total = sum(len(items) for items in data['transMap'].values())
            return {'project_revision': project['revision'], 'data': data, 'summary': {'manual': manual, 'automatic': total - manual}}

    def apply_matches(self, pid, expected_revision, manual):
        """Publish one matching transaction without touching the read-only measure version."""
        with self.lock(pid):
            project = self.read(pid)
            if project['revision'] != expected_revision:
                raise Conflict('匹配預覽已過期，請重新預覽後再套用')
            if not isinstance(manual, dict) or any(not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) for ids in manual.values()):
                raise ValueError('手動文字選取格式無效')
            _, measure, candidate = self._match_inputs(pid, project)
            for page in project['pages']:
                state = read_json((self.directory(pid) / page['state']).read_bytes())
                source = state['items']
                matched = candidate['transMap'].get(page['name'], [])
                if len(source) != len(matched):
                    raise ValueError('匹配輸出與原文字數量不同，未套用')
                selected = set(manual.get(page['id'], []))
                if not selected.issubset({item['_id'] for item in source}):
                    raise Conflict('選取文字已不存在，請重新預覽')
                items = [old if old.get('match_status') == 'manual' and old['_id'] not in selected else {**new, '_id': old['_id']}
                         for old, new in zip(source, matched)]
                options = suggestions_for_page(state.get('line_break_sources', {}), items, page,
                                               measure.get('pages', {}).get(page['name'], []), use_matches=True)
                text_changed = items != source
                if not text_changed and options == state.get('line_break_suggestions', {}):
                    continue
                if state.get('line_break_sources'):
                    state['line_break_suggestions'] = options
                    state['line_break_suggestions_version'] = LINE_BREAK_SUGGESTIONS_VERSION
                if text_changed:
                    page['revision'] += 1
                    page.pop('reviewed_revision', None)
                    state.update(revision=page['revision'], items=validate_items(items, page['width'], page['height']), operations=[])
                relative = f'pages/{page["id"]}/{page["revision"]}-{identifier()}.json'
                atomic_json(self.directory(pid) / relative, state)
                page['state'] = relative
            project['revision'] += 1
            self.write(project)
            return project

    def import_archive(self, raw, max_bytes):
        self.projects.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.import-', dir=self.projects))
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                entries = archive.infolist()
                names = [entry.filename for entry in entries]
                if len(names) != len(set(names)) or len(names) > 30000 or sum(e.file_size for e in entries) > max_bytes:
                    raise ValueError('封存含重複檔案或超過解壓限制')
                for entry in entries:
                    name = entry.filename
                    relative = Path(name)
                    if '\\' in name or relative.is_absolute() or '..' in relative.parts or relative.parts[:1] != ('prelayout',) or name.rstrip('/') != relative.as_posix():
                        raise ValueError('封存路徑無效')
                    if len(relative.parts) > 1 and relative.parts[1] not in ('project.json', 'originals', 'clean', 'pages', 'imports', 'detections'):
                        raise ValueError('封存包含非預排版資產')
                    if not entry.is_dir() and len(relative.parts) > 2 and relative.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.json', '.bt', '.labelplus', '.npz'):
                        raise ValueError('封存包含不支援的資產類型')
                    if (entry.external_attr >> 16) & 0o170000 == 0o120000:
                        raise ValueError('封存不可包含符號連結')
                    path = stage / relative
                    if entry.is_dir():
                        path.mkdir(parents=True, exist_ok=True)
                    else:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(entry) as source, path.open('wb') as target:
                            shutil.copyfileobj(source, target)
            content = stage / 'prelayout'
            project = read_json((content / 'project.json').read_bytes())
            if not isinstance(project, dict) or project.get('schema_version') != 1 or not isinstance(project.get('pages'), list) or not project['pages'] or not isinstance(project.get('template'), dict) or type(project.get('revision')) is not int:
                raise ValueError('不是支援的預排版封存')
            if 'questionRecords' in project['template']:
                project['template']['questionRecords'] = validate_question_records(project['template']['questionRecords'])
            def asset(relative, prefix):
                if not isinstance(relative, str) or '\\' in relative or Path(relative).is_absolute() or '..' in Path(relative).parts or Path(relative).parts[:1] != (prefix,):
                    raise ValueError('資產引用不在預排版封存內')
                path = content / relative
                if not path.is_file():
                    raise ValueError('封存缺少必要資產')
                return path
            ids, names = set(), set()
            for page in project['pages']:
                if not isinstance(page, dict) or type(page.get('revision')) is not int or page['revision'] < 0:
                    raise ValueError('封存頁面格式／修訂無效')
                reviewed_revision = page.get('reviewed_revision')
                if reviewed_revision is not None and (type(reviewed_revision) is not int or reviewed_revision < 0 or reviewed_revision > page['revision']):
                    raise ValueError('封存頁面完成修訂無效')
                filename(page['name'])
                if not re.fullmatch(r'p_[a-f0-9]{32}', page['id']) or page['id'] in ids or Path(page['name']).stem.casefold() in names:
                    raise ValueError('頁面 ID／名稱重複或無效')
                ids.add(page['id']); names.add(Path(page['name']).stem.casefold())
                source = asset(f'originals/{page["name"]}', 'originals')
                with Image.open(source) as image:
                    if image.format not in ('PNG', 'JPEG') or image.width * image.height > 120_000_000 or image.size != (page['width'], page['height']) or image.getexif().get(274, 1) != 1:
                        raise ValueError('封存原圖尺寸／方向不符')
                    image.load()
                if hashlib.sha256(source.read_bytes()).hexdigest() != page['sha256']:
                    raise ValueError('封存原圖雜湊不符')
                state = read_json(asset(page['state'], 'pages').read_bytes())
                if Path(page['state']).parts[:2] != ('pages', page['id']) or state['revision'] != page['revision']:
                    raise ValueError('封存修訂不一致')
                state['items'] = validate_items(state['items'], page['width'], page['height'])
                validate_archived_suggestions(state, page)
                state['operations'] = []
                atomic_json(content / page['state'], state)
                if page.get('clean'):
                    inpainted = page.get('clean_kind') == 'inpainted'
                    if inpainted:
                        expected = f'detections/{project.get("detection_id")}/output/inpainted/{Path(page["name"]).stem}.npz'
                        if page['clean'] != expected:
                            raise ValueError('封存修補層不屬於目前偵測頁面')
                    path = asset(page['clean'], 'detections' if inpainted else 'clean')
                    if inpainted:
                        with load_overlay(path, (page['width'], page['height'])):
                            pass
                    else:
                        with Image.open(path) as image:
                            image.load()
                            if image.size != (page['width'], page['height']) or image.getexif().get(274, 1) != 1:
                                raise ValueError('封存去字圖尺寸不符')
            did = project.get('detection_id')
            if did:
                if not re.fullmatch(r'd_[a-f0-9]{32}', did):
                    raise ValueError('偵測 ID 無效')
                measure = read_json(asset(f'detections/{did}/output/measure.json', 'detections').read_bytes())
                validate_measure(measure, project['pages'])
                task = read_json(asset(f'detections/{did}/task.json', 'detections').read_bytes())
                if task.get('id') != did or task.get('state') != 'completed':
                    raise ValueError('封存偵測任務與已發布結果不符')
                completed = read_json(asset(f'detections/{did}/output/complete.json', 'detections').read_bytes())
                if completed.get('pages') != [p['name'] for p in project['pages']]:
                    raise ValueError('封存偵測結果頁面不完整')
                output = content / f'detections/{did}/output'
                ocr_path = output / 'measure_ocr.json'
                if ocr_path.is_file():
                    validate_ocr_output(read_json(ocr_path.read_bytes()), measure, project['pages'])
                for page in project['pages']:
                    page_measure = read_json(asset(f'detections/{did}/output/page-measures/{page["id"]}.json', 'detections').read_bytes())
                    if page_measure != measure['pages'][page['name']]:
                        raise ValueError('封存逐頁量測與正式量測不一致')
                    chars = read_json(asset(f'detections/{did}/output/page-characters/{page["id"]}.json', 'detections').read_bytes())
                    validate_character_boxes(chars, page)
            project['id'] = identifier('pl')
            # Older archives may carry a manifest index, but operation records are
            # intentionally outside the legacy archive format.
            project.pop('text_replacements', None)
            project['created_at'] = project['updated_at'] = now()
            project['name'] = str(project['name'])[:80]
            project['imported'] = True
            for task_path in list((content / 'detections').glob('*/task.json')):
                task = read_json(task_path.read_bytes())
                old_id = task_path.parent.name
                new_id = identifier('d')
                task.update(id=new_id, project_id=project['id'], pid=None)
                if task.get('state') != 'completed':
                    task.update(state='cancelled', message='從封存匯入；未恢復原伺服器程序')
                atomic_json(task_path, task)
                task_path.parent.rename(task_path.parent.with_name(new_id))
                if old_id == project.get('detection_id'):
                    project['detection_id'] = new_id
                    for page in project['pages']:
                        if page.get('clean') and page.get('clean_kind') == 'inpainted':
                            page['clean'] = f'detections/{new_id}/output/inpainted/{Path(page["name"]).stem}.npz'
            atomic_json(content / 'project.json', project)
            content.rename(self.projects / project['id'])
            return project
        except (KeyError, TypeError, AttributeError, zipfile.BadZipFile) as exc:
            raise ValueError('預排版封存格式不完整或無效') from exc
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def preferences(self, items=None):
        with self.lock('preferences'):
            path = self.root / 'preferences' / 'clipboard.json'
            if items is not None:
                if len(items) > 200:
                    raise ValueError('常用文字框最多 200 筆')
                atomic_json(path, validate_items(items, 100000, 100000))
            return read_json(path.read_bytes()) if path.exists() else []
