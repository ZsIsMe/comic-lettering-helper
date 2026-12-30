from __future__ import annotations

import json
import asyncio
import re
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator
from starlette.concurrency import run_in_threadpool

from .store import Conflict
from .local_fonts import local_fonts
from .offline_export import OfflineAssetsUnavailable
from prelayout_core.ocr_export import ocr_labelplus


class ReplacementPreview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    find: StrictStr = Field(max_length=50000)
    replacement: StrictStr = Field(max_length=50000)
    mode: Literal['tilde', 'toolbox', 'passion'] | None = None

    @model_validator(mode='after')
    def valid_operation(self):
        from .text_replacements import validate_request
        validate_request(self.find, self.replacement, self.mode)
        return self


class ReplacementSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    page_id: StrictStr
    item_id: StrictStr


class ReplacementApply(ReplacementPreview):
    expected_revision: StrictInt = Field(ge=0)
    selected: list[ReplacementSelection]
    operation_id: StrictStr = Field(min_length=1, max_length=100)


class ReplacementUndo(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation_id: StrictStr = Field(min_length=1, max_length=100)
    expected_revision: StrictInt = Field(ge=0)
    undo_operation_id: StrictStr = Field(min_length=1, max_length=100)


class ArchiveResponse(FileResponse):
    def __init__(self, path, lease, filename='prelayout.zip', remove=True, media_type=None):
        super().__init__(path, filename=filename, media_type=media_type)
        self.lease = lease
        self.remove = remove

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Also release on a disconnected client, rather than relying on a success-only callback.
            try:
                if self.remove:
                    self.path.unlink(missing_ok=True)
            finally:
                self.lease.__exit__(None, None, None)


def router(store, detector, max_bytes):
    api = APIRouter(prefix='/api/prelayout', tags=['prelayout'])
    upload_slots = asyncio.Semaphore(1)

    def call(function, *args):
        try:
            return function(*args)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except (KeyError, FileNotFoundError) as exc:
            raise HTTPException(404, str(exc)) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    async def uploads(files):
        result, total = [], 0
        for file in files:
            chunks = []
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(413, '上傳資料超過限制')
                chunks.append(chunk)
            result.append((file.filename or '', b''.join(chunks)))
        return result

    @api.get('/availability')
    def availability():
        return detector.availability()

    @api.get('/local-fonts')
    def installed_fonts(request: Request, response: Response, refresh: bool = False):
        response.headers['Cache-Control'] = 'no-store'
        return local_fonts(request.client.host if request.client else None, refresh=refresh)

    @api.get('/font')
    def font():
        path = detector.display_font
        if not path.is_file():
            raise HTTPException(404, '尚未準備預覽字型')
        media_type = 'font/ttf' if path.suffix.lower() == '.ttf' else 'font/otf'
        return FileResponse(path, media_type=media_type, headers={'Cache-Control': 'private, max-age=86400'})

    @api.get('/projects')
    def projects():
        return call(store.list)

    @api.post('/projects', status_code=201)
    async def create(name: str = Form(''), source_files: list[UploadFile] = File(...)):
        async with upload_slots:
            data = await uploads(source_files)
            return await run_in_threadpool(call, store.create, name, data)

    @api.post('/projects/import', status_code=201)
    async def import_project(archive: UploadFile = File(...)):
        async with upload_slots:
            data = await uploads([archive])
            return await run_in_threadpool(call, store.import_archive, data[0][1], max_bytes)

    @api.get('/projects/{pid}')
    def project(pid: str):
        return call(store.read, pid)

    @api.post('/projects/{pid}/text-replacements/preview')
    def preview_replacements(pid: str, data: ReplacementPreview):
        return call(store.preview_text_replacements, pid, data.find, data.replacement, data.mode)

    @api.post('/projects/{pid}/text-replacements/apply')
    def apply_replacements(pid: str, data: ReplacementApply):
        with store.lock(pid):
            if call(detector.busy, pid):
                raise HTTPException(409, '此項目正在偵測，請等待完成或取消')
            return call(store.apply_text_replacements, pid, data.find, data.replacement,
                        data.expected_revision, [key.model_dump() for key in data.selected], data.operation_id, data.mode)

    @api.get('/projects/{pid}/text-replacements/latest')
    def latest_replacement(pid: str):
        return call(store.latest_text_replacement, pid)

    @api.post('/projects/{pid}/text-replacements/undo')
    def undo_replacement(pid: str, data: ReplacementUndo):
        with store.lock(pid):
            if call(detector.busy, pid):
                raise HTTPException(409, '此項目正在偵測，請等待完成或取消')
            return call(store.undo_text_replacement, pid, data.operation_id,
                        data.expected_revision, data.undo_operation_id)

    @api.patch('/projects/{pid}')
    def rename(pid: str, data: dict = Body(...)):
        with store.lock(pid):
            record = call(store.read, pid)
            record['name'] = str(data.get('name', '')).strip()[:80] or record['name']
            record['revision'] += 1
            call(store.write, record)
            return record

    @api.put('/projects/{pid}/groups')
    def groups(pid: str, data: dict = Body(...)):
        with store.lock(pid):
            if data.get('fonts') and call(detector.busy, pid):
                raise HTTPException(409, '此項目正在偵測，請等待完成或取消')
            return call(store.update_groups, pid, data.get('expected_revision'), data.get('names'),
                        data.get('fonts'), data.get('apply_font_groups'))

    @api.put('/projects/{pid}/group-template')
    def group_template(pid: str, data: dict = Body(...)):
        with store.lock(pid):
            if call(detector.busy, pid):
                raise HTTPException(409, '此項目正在偵測，請等待完成或取消')
            return call(store.replace_group_template, pid, data.get('expected_revision'),
                        data.get('groupList'), data.get('mapping'))

    @api.get('/projects/{pid}/question-records')
    def question_records(pid: str):
        return call(store.question_records, pid)

    @api.put('/projects/{pid}/question-records')
    def save_question_records(pid: str, data: dict = Body(...)):
        if set(data) != {'expected_version', 'records'}:
            raise HTTPException(400, '疑問記錄請求須包含 expected_version 與 records')
        return call(store.save_question_records, pid, data['expected_version'], data['records'])

    @api.delete('/projects/{pid}')
    def delete(pid: str):
        with store.lock(pid):
            if detector.busy(pid):
                raise HTTPException(409, '此項目正在偵測，請等待完成或取消')
            call(store.delete, pid)
            return {'deleted': pid}

    @api.get('/projects/{pid}/pages/{page_id}')
    def page(pid: str, page_id: str):
        with store.lock(pid):
            return call(store.page, pid, page_id)

    @api.patch('/projects/{pid}/pages/{page_id}/text')
    def save(pid: str, page_id: str, data: dict = Body(...)):
        if not isinstance(data.get('operation_id'), str) or not data['operation_id'].strip() or len(data['operation_id']) > 100:
            raise HTTPException(400, '缺少有效操作 ID')
        return call(store.save_page, pid, page_id, data.get('expected_revision'), data.get('items'), data['operation_id'])

    @api.put('/projects/{pid}/pages/{page_id}/review')
    def review(pid: str, page_id: str, data: dict = Body(...)):
        return call(store.review_page, pid, page_id, data.get('expected_revision'), data.get('reviewed'))

    @api.post('/projects/{pid}/imports')
    async def import_data(pid: str, kind: str = Form(...), expected_revision: int = Form(...), apply: bool = Form(False),
                          apply_ctd_breaks: bool = Form(False), files: list[UploadFile] = File(...)):
        async with upload_slots:
            data = await uploads(files)
            if kind == 'clean':
                return await run_in_threadpool(call, store.clean_images, pid, data, expected_revision)
            if kind not in ('bt', 'labelplus') or len(data) != 1:
                raise HTTPException(400, '請選擇一份 BT 或 LabelPlus 文件')
            return await run_in_threadpool(call, store.import_translation, pid, data[0][1], kind, expected_revision,
                                           apply, apply_ctd_breaks)

    @api.get('/projects/{pid}/pages/{page_id}/layers/{kind}')
    def image_layer(pid: str, page_id: str, kind: str, edge: int | None = None,
                    x: int | None = None, y: int | None = None, w: int | None = None, h: int | None = None):
        values = (x, y, w, h)
        if any(v is not None for v in values) and not all(v is not None for v in values):
            raise HTTPException(400, '局部圖片需完整範圍')
        with store.preview_slots:
            payload, key, media = call(store.layer, pid, page_id, kind, edge, values if x is not None else None)
        return Response(payload, media_type=media, headers={'ETag': f'"{key}"', 'Cache-Control': 'no-store'})

    @api.get('/projects/{pid}/pages/{page_id}/preview')
    def preview(pid: str, page_id: str, edge: int = 1536, clean: bool = False, x: int | None = None, y: int | None = None, w: int | None = None, h: int | None = None):
        values = (x, y, w, h)
        if any(v is not None for v in values) and not all(v is not None for v in values):
            raise HTTPException(400, '局部圖片需完整範圍')
        with store.preview_slots:
            payload, key = call(store.preview, pid, page_id, edge, clean, values if x is not None else None)
        return Response(payload, media_type='image/jpeg', headers={'ETag': f'"{key}"', 'Cache-Control': 'no-store'})

    @api.get('/projects/{pid}/export/bt')
    def export_bt(pid: str):
        with store.lock(pid):
            data = call(store.translation, pid)
            return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type='application/json',
                            headers={'Content-Disposition': 'attachment; filename="Meo.json"'})

    @api.get('/projects/{pid}/export/discussion')
    def export_discussion(pid: str):
        filename, content = call(store.discussion, pid)
        return Response(content, media_type='text/markdown; charset=utf-8',
                        headers={'Content-Disposition': 'attachment; filename="discussion.md"; '
                                 f"filename*=UTF-8''{quote(filename, safe='')}",
                                 'Cache-Control': 'no-store'})

    @api.get('/projects/{pid}/export/ocr-meo')
    def export_ocr_meo(pid: str):
        data = call(store.ocr_translation, pid)
        return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type='application/json',
                        headers={'Content-Disposition': 'attachment; filename="OCR_Meo.json"',
                                 'Cache-Control': 'no-store'})

    @api.get('/projects/{pid}/export/ocr-lp')
    def export_ocr_lp(pid: str):
        data = call(store.ocr_translation, pid)
        return Response(call(ocr_labelplus, data), media_type='text/plain; charset=utf-8',
                        headers={'Content-Disposition': 'attachment; filename="OCR_LP.txt"',
                                 'Cache-Control': 'no-store'})

    @api.get('/projects/{pid}/export/offline')
    def export_offline(pid: str):
        lease = store.reader(pid)
        call(lease.__enter__)
        try:
            path = call(store.export_offline, pid)
            response = ArchiveResponse(path, lease, filename='prelayout-offline.zip', media_type='application/zip')
            response.headers['Cache-Control'] = 'no-store'
            return response
        except OfflineAssetsUnavailable as exc:
            lease.__exit__(None, None, None)
            raise HTTPException(503, str(exc)) from exc
        except BaseException:
            lease.__exit__(None, None, None)
            raise

    @api.post('/projects/{pid}/matches')
    def matches(pid: str):
        return call(store.matches, pid)

    @api.post('/projects/{pid}/matches/apply')
    def apply_matches(pid: str, data: dict = Body(...)):
        return call(store.apply_matches, pid, data.get('expected_revision'), data.get('manual', {}))

    @api.post('/projects/{pid}/detections', status_code=202)
    async def detect(pid: str, data: dict = Body(...)):
        try:
            return await detector.submit(pid, data)
        except (ValueError, KeyError) as exc:
            raise HTTPException(409 if isinstance(exc, Conflict) else 400, str(exc)) from exc

    @api.get('/projects/{pid}/detections')
    def detection(pid: str):
        return call(detector.status, pid)

    @api.get('/projects/{pid}/detections/{did}/log')
    def detection_log(pid: str, did: str):
        if not re.fullmatch(r'd_[a-f0-9]{32}', did):
            raise HTTPException(404, '偵測任務不存在')
        lease = store.reader(pid)
        call(lease.__enter__)
        try:
            path = detector.task_path(pid, did).parent / 'worker.log'
            if not path.is_file():
                raise HTTPException(404, '此任務尚無執行日誌')
            return ArchiveResponse(path, lease, filename=f'{did}.log', remove=False)
        except BaseException:
            lease.__exit__(None, None, None)
            raise

    @api.post('/projects/{pid}/detections/cancel')
    async def cancel(pid: str):
        try:
            return await detector.cancel(pid)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @api.get('/preferences')
    def preferences():
        return call(store.preferences)

    @api.put('/preferences')
    def save_preferences(data: list = Body(...)):
        return call(store.preferences, data)

    return api
