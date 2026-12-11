"""Print Workbench: local Bambu Studio integration (phase-2 port of the CLI harness).

All operations run the locally installed Bambu Studio on copies. Nothing here talks to a printer.
"""

import logging

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.models.user import User
from backend.app.schemas.workbench_studio import (
    CheckRequest,
    RemapRequest,
    SettingsWriteRequest,
    SliceRequest,
    StudioJobResponse,
    StudioStatusResponse,
)
from backend.app.services.workbench_studio import service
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
