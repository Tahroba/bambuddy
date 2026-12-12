"""Print Workbench: local Bambu Studio integration (phase-2 port of the CLI harness).

All operations run the locally installed Bambu Studio on copies. Nothing here talks to a printer.
"""

import ipaddress
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from backend.app.core.auth import ApiKeyActor, RequestActor, RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.models.user import User
from backend.app.schemas.workbench_studio import (
    CheckRequest,
    PreparedProjectResponse,
    PreparedSliceResponse,
    RemapRequest,
    SettingsWriteRequest,
    SliceRequest,
    StudioJobResponse,
    StudioStatusResponse,
)
from backend.app.services.workbench_studio import prepared, service
from backend.app.services.workbench_studio.presets import PresetError
from backend.app.services.workbench_studio.remap import RemapError
from backend.app.services.workbench_studio.settings_writer import WriterError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workbench/studio", tags=["workbench-studio"])


def _bad(exc: Exception):
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/status", response_model=StudioStatusResponse)
async def studio_status(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_READ),
):
    """Locate local Bambu Studio and report its version (read-only `--help`)."""
    return await run_in_threadpool(service.discover)


@router.post("/settings", response_model=StudioJobResponse)
async def write_settings(
    data: SettingsWriteRequest,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
):
    """Write only the named settings into a copy of a saved project, then verify by reopening in Studio."""
    try:
        return await run_in_threadpool(service.write_settings, data.source_path, data.set_keys, data.filament, data.reopen)
    except (service.PathPolicyError, WriterError) as exc:
        _bad(exc)


@router.post("/slice", response_model=StudioJobResponse)
async def slice_project(
    data: SliceRequest,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
):
    """Slice a copy of a saved project with local Studio (never sent to a printer)."""
    try:
        return await run_in_threadpool(service.slice_project, data.project_path)
    except service.PathPolicyError as exc:
        _bad(exc)


@router.post("/check", response_model=StudioJobResponse)
async def check_result(
    data: CheckRequest,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_READ),
):
    """Check a slice result: settings equal the candidate's, or a failed slice exposes no estimates."""
    try:
        return await run_in_threadpool(
            service.check_result, data.candidate_path, data.slice_output_path, data.slice_ok, data.estimates
        )
    except service.PathPolicyError as exc:
        _bad(exc)


@router.post("/remap", response_model=StudioJobResponse)
async def remap_project(
    data: RemapRequest,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
):
    """Switch a copy of a saved project to another printer's system profiles (default H2C), write that
    printer's nozzle layout, save it with local Studio, and check it by re-slicing the saved file."""
    try:
        return await run_in_threadpool(
            service.remap_project, data.project_path, data.printer, data.machine, data.process, data.filaments,
            data.verify_slice,
        )
    except (service.PathPolicyError, RemapError, PresetError) as exc:
        _bad(exc)


def _loopback(host: str | None) -> bool:
    try:
        return host is not None and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _prepared_owner(request: Request, actor: User | ApiKeyActor | None) -> str | None:
    if actor is not None:
        user = actor.owner if isinstance(actor, ApiKeyActor) else actor
        if user is None:
            raise HTTPException(status_code=403, detail="A user-owned credential is required for prepared projects.")
        return f"{user.id}:{user.created_at.isoformat()}"

    origin = request.headers.get("origin")
    if (
        request.client is None
        or not _loopback(request.client.host)
        or (request.url.hostname != "localhost" and not _loopback(request.url.hostname))
        or request.headers.get("sec-fetch-site") == "cross-site"
        or (origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}")
    ):
        raise HTTPException(status_code=403, detail="Prepared projects require authentication outside loopback.")
    return None


async def _bounded_upload_form(request: Request) -> FormData:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(status_code=415, detail="Upload the project as multipart/form-data.")

    # Bound the entire incoming stream as well as the file, including chunked uploads.
    async def chunks() -> AsyncIterator[bytes]:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > prepared.MAX_UPLOAD_BYTES + 64 * 1024:
                raise prepared.UploadTooLarge("The project must be 128 MiB or smaller.")
            yield chunk

    try:
        return await MultiPartParser(request.headers, chunks(), max_files=1, max_fields=0).parse()
    except prepared.UploadTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except MultiPartException as exc:
        raise HTTPException(status_code=400, detail="Expected one uploaded project file.") from exc


@router.post(
    "/prepare",
    response_model=PreparedProjectResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def prepare_project(
    request: Request,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_READ, Permission.LIBRARY_UPLOAD),
    actor: User | ApiKeyActor | None = RequestActor,
):
    """Accept a saved Bambu Studio project and describe its embedded printer preset."""
    owner = _prepared_owner(request, actor)
    form = await _bounded_upload_form(request)
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile) or not upload.filename:
            raise HTTPException(status_code=400, detail="Expected one uploaded project file.")
        if upload.size is not None and upload.size > prepared.MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="The project must be 128 MiB or smaller.")
        return await run_in_threadpool(prepared.prepare_project, upload.file, upload.filename, owner)
    except prepared.UploadTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except prepared.PreparedError as exc:
        _bad(exc)
    except OSError as exc:
        logger.exception("Could not store the prepared Studio project")
        raise HTTPException(status_code=500, detail="Could not store the prepared Studio project.") from exc
    finally:
        await form.close()


@router.post("/prepared/{project_id}/slice", response_model=PreparedSliceResponse)
async def slice_prepared_project(
    request: Request,
    project_id: UUID,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_READ, Permission.LIBRARY_UPLOAD),
    actor: User | ApiKeyActor | None = RequestActor,
):
    """Slice a copy and compare its output settings before making the result available."""
    owner = _prepared_owner(request, actor)
    try:
        return await run_in_threadpool(prepared.slice_project, project_id, owner)
    except prepared.PreparedNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except prepared.StudioBusy as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@router.get("/prepared/{project_id}/results/{result_id}", response_class=FileResponse)
async def download_prepared_result(
    request: Request,
    project_id: UUID,
    result_id: UUID,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_READ),
    actor: User | ApiKeyActor | None = RequestActor,
):
    """Download a verified result owned by the current caller."""
    owner = _prepared_owner(request, actor)
    try:
        path, filename = await run_in_threadpool(prepared.verified_download, project_id, result_id, owner)
    except prepared.PreparedNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path, filename=filename, media_type="application/octet-stream", headers={"Cache-Control": "no-store"}
    )
