"""Session uploads (plan 05): GET /session, POST /uploads, POST /uploads/url, GET /uploads, GET /uploads/{id},
DELETE /uploads/{id}. Every route works on the caller's owner key only; another session's upload is a 404."""
from __future__ import annotations

import logging
import re
import shutil
import uuid
from functools import lru_cache

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile

from folio.contracts import SessionInfo, Upload, UploadLimits, UrlUploadRequest
from folio.ingest.deps import get_qdrant, get_repo
from folio.ingest.repo import BookRepo
from folio.uploads import config, store
from folio.uploads.caps import Counters, RateLimited, Unavailable, get_counters
from folio.uploads.extract import ACCEPTED_TEXT, ExtractError, ext_of, sniff
from folio.uploads.guard import UrlRejected, check_url
from folio.uploads.session import current_owner

router = APIRouter()
log = logging.getLogger("folio.uploads")
CHUNK = 1024 * 1024


@lru_cache
def get_sessions():
    from folio.db.session import session_factory
    return session_factory()


def enqueue(upload_id: str) -> None:
    """Hand the upload to the worker (queue `uploads` through the task routes)."""
    from folio.worker import app
    app.send_task("folio.uploads.tasks.process_upload", args=[upload_id],
                  retry=True, retry_policy={"max_retries": 1, "interval_start": 0.2})


def get_enqueue():
    return enqueue


def _limits() -> UploadLimits:
    return UploadLimits(max_bytes=config.max_bytes(), max_uploads=config.per_session(),
                        uploads_per_day=config.per_day(), asks_per_day=config.asks_per_day(),
                        ttl_days=config.ttl_days(), accepted=list(config.ACCEPTED),
                        links_enabled=config.firecrawl_url() is not None)


@router.get("/session", response_model=SessionInfo)
def session_info(owner: str = Depends(current_owner), S=Depends(get_sessions), counters: Counters = Depends(get_counters)):
    try:
        today = counters.uploads_today(owner)
    except Unavailable:
        today = config.per_day()                       # fail closed: show the cap as used
    return SessionInfo(uploads=store.count_live(S, owner), uploads_today=today,
                       asks_left_today=counters.asks_left(owner), limits=_limits())


def _admit(owner: str, S, counters: Counters) -> None:
    """Cheap checks before any bytes are stored: live uploads and today's count."""
    if store.count_live(S, owner) >= config.per_session():
        raise HTTPException(429, f"You already have {config.per_session()} uploads. Delete one to add another.")
    try:
        if counters.uploads_today(owner) >= config.per_day():
            raise HTTPException(429, "Daily upload limit reached. You can add more tomorrow (UTC).")
    except Unavailable:
        raise HTTPException(503, "Uploads are paused because the limit counter is unavailable. Try again shortly.") from None


def _take(owner: str, counters: Counters) -> None:
    try:
        counters.take_upload(owner)
    except RateLimited as e:
        raise HTTPException(429, str(e)) from None
    except Unavailable:
        raise HTTPException(503, "Uploads are paused because the limit counter is unavailable. Try again shortly.") from None


def _display(name: str | None, ext: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()[:200]
    return base or f"upload{ext}"


def _queue(S, upload_id: str, owner: str, kind: str, source: str, size: int | None, enq) -> Upload:
    row = store.create(S, upload_id, owner, kind, source, size)
    try:
        enq(upload_id)
    except Exception:  # noqa: BLE001 - broker down: nothing was queued, so leave nothing behind
        log.exception("could not queue upload %s", upload_id)
        store.drop_row(S, upload_id)
        raise HTTPException(503, "Uploads are paused because the work queue is unavailable. Try again shortly.") from None
    return row


@router.post("/uploads", status_code=202, response_model=Upload)
def upload_file(file: UploadFile = File(...), owner: str = Depends(current_owner), S=Depends(get_sessions),
                counters: Counters = Depends(get_counters), enq=Depends(get_enqueue)):
    ext = ext_of(file.filename or "")
    if ext not in config.ACCEPTED:
        raise HTTPException(400, f"This file type is not supported. {ACCEPTED_TEXT}")
    _admit(owner, S, counters)
    upload_id = uuid.uuid4().hex
    folder = store.upload_path(owner, upload_id)            # built from hex only, never from the client's filename
    dest = folder / f"original{ext}"

    folder.mkdir(parents=True, exist_ok=True)
    size, cap, queued = 0, config.max_bytes(), False
    try:
        with open(dest, "wb") as out:
            while chunk := file.file.read(CHUNK):
                size += len(chunk)
                if size > cap:
                    raise HTTPException(413, f"That upload is too large. The limit is {cap // (1024 * 1024)} MB per file.")
                out.write(chunk)
        if size == 0:
            raise HTTPException(400, "That file is empty.")
        try:
            sniff(dest, ext)
        except ExtractError as e:
            raise HTTPException(400, str(e)) from None
        _take(owner, counters)
        row = _queue(S, upload_id, owner, "file", _display(file.filename, ext), size, enq)
        queued = True
        return row
    finally:
        if not queued:
            shutil.rmtree(folder, ignore_errors=True)


@router.post("/uploads/url", status_code=202, response_model=Upload)
def upload_url(req: UrlUploadRequest, owner: str = Depends(current_owner), S=Depends(get_sessions),
               counters: Counters = Depends(get_counters), enq=Depends(get_enqueue)):
    if config.firecrawl_url() is None:
        raise HTTPException(503, "Links are not enabled on this server. Upload a file instead.")
    try:
        url = check_url(req.url)
    except UrlRejected as e:
        raise HTTPException(400, str(e)) from None
    _admit(owner, S, counters)
    _take(owner, counters)
    return _queue(S, uuid.uuid4().hex, owner, "url", url, None, enq)


@router.get("/uploads", response_model=list[Upload])
def list_uploads(owner: str = Depends(current_owner), S=Depends(get_sessions)):
    return store.list_for(S, owner)


@router.get("/uploads/{upload_id}", response_model=Upload)
def get_upload(upload_id: str, owner: str = Depends(current_owner), S=Depends(get_sessions)):
    up = store.get(S, upload_id, owner)
    if up is None:
        raise HTTPException(404, "No such upload.")
    return up


@router.delete("/uploads/{upload_id}", status_code=204)
def delete_upload(upload_id: str, owner: str = Depends(current_owner), S=Depends(get_sessions),
                  repo: BookRepo = Depends(get_repo), client=Depends(get_qdrant)):
    if store.get(S, upload_id, owner) is None:
        raise HTTPException(404, "No such upload.")
    store.delete_upload(S, repo, client, upload_id)
    return Response(status_code=204)
