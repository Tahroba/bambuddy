"""Schemas for the Print Workbench Studio endpoints (phase-2 port)."""

from typing import Any

from pydantic import BaseModel, Field, FiniteFloat


class StudioStatusResponse(BaseModel):
    found: bool
    path: str | None = None
    resolved: str | None = None
    version: str | None = None
    binary_sha256: str | None = None
    version_source: str | None = None
    error: str | None = None


class SettingsWriteRequest(BaseModel):
    source_path: str = Field(..., description="Saved project 3MF under a Workbench storage root; never modified")
    set_keys: dict[str, str] = Field(default_factory=dict, description="Scalar project settings to set")
    filament: dict[int, dict[str, str]] = Field(default_factory=dict, description="Per-filament edits by index")
    reopen: bool = Field(True, description="Reopen the candidate in Studio and fail if any tracked value changed")


class SliceRequest(BaseModel):
    project_path: str = Field(..., description="Project 3MF under a Workbench storage root; sliced as a copy")


class CheckRequest(BaseModel):
    candidate_path: str
    slice_ok: bool
    slice_output_path: str | None = None
    estimates: dict[str, Any] | None = None


class RemapRequest(BaseModel):
    project_path: str = Field(..., description="Saved project 3MF under a Workbench storage root; remapped as a copy")
    printer: str = Field("Bambu Lab H2C", description="Target printer model (system profile family)")
    machine: str | None = Field(None, description="Target machine preset; default '<printer> <source nozzle> nozzle'")
    process: str | None = Field(None, description="Target process preset; default: same base name @BBL <printer>")
    filaments: list[str] | None = Field(None, description="One target filament preset per project filament")
    verify_slice: bool = Field(True, description="Re-slice the saved remapped project and fail on any error")


class StudioJobResponse(BaseModel):
    ok: bool
    model_config = {"extra": "allow"}


class PreparedProjectResponse(BaseModel):
    project_id: str
    source_name: str
    printer_model: str
    printer_preset: str
    source_sha256: str


class StudioEstimates(BaseModel):
    prediction_s: FiniteFloat
    weight_g: FiniteFloat
    client_version: str | None = None
    filament_used_g: dict[str, FiniteFloat] = Field(default_factory=dict)


class PreparedSettingMismatch(BaseModel):
    key: str
    expected: Any
    actual: Any


class PreparedSliceResponse(BaseModel):
    ok: bool = False
    slice_ok: bool = False
    settings_match: bool | None = None
    source_unchanged: bool
    result_id: str | None = None
    output_name: str | None = None
    estimates: StudioEstimates | None = None
    missing: list[str] = Field(default_factory=list)
    mismatches: list[PreparedSettingMismatch] = Field(default_factory=list)
    error: str | None = None
    nozzle_problems: list[str] = Field(default_factory=list)
