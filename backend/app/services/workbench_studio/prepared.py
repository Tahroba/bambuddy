"""Private upload, slicing, and verification for the guided Studio workflow."""

import hashlib
import json
import math
import shutil
import stat
import subprocess
import tempfile
import uuid
import zipfile
import zlib
from pathlib import Path
from threading import BoundedSemaphore
from typing import BinaryIO

from backend.app.schemas.workbench_studio import (
    PreparedProjectResponse,
    PreparedSettingMismatch,
    PreparedSliceResponse,
    StudioEstimates,
)
from backend.app.utils.threemf_tools import names_carry_gcode

from . import remap, studio_cli
from .hashing import sha256_file
from .service import prepared_dir
from .settings_writer import CFG

MAX_UPLOAD_BYTES = 128 * 1024 * 1024
_MAX_METADATA_BYTES = 4 * 1024 * 1024
_MAX_ARCHIVE_ENTRIES = 4096
_MAX_UNPACKED_BYTES = 1024 * 1024 * 1024
_SLICE_CONFIG = "Metadata/slice_info.config"
_VERIFIED_OUTPUT = "verified.gcode.3mf"
_STUDIO_SLOTS = BoundedSemaphore(2)


class PreparedError(Exception):
    """A safe, user-facing guided workflow error."""


class UploadTooLarge(PreparedError):
    pass


class PreparedNotFound(PreparedError):
    pass


class StudioBusy(PreparedError):
    pass


def _display_name(filename: str) -> str:
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if (
        not name.lower().endswith(".3mf")
        or name.lower().endswith(".gcode.3mf")
        or len(name) <= len(".3mf")
        or len(name) > 255
        or any(not char.isprintable() for char in name)
    ):
        raise PreparedError("Choose a saved Bambu Studio project (.3mf).")
    return name


def _finite_number(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("Non-finite number in project metadata")
    return value


def _archive_settings(path: Path, *, sliced: bool) -> dict:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > _MAX_ARCHIVE_ENTRIES or sum(info.file_size for info in entries) > _MAX_UNPACKED_BYTES:
                raise PreparedError("The project contents exceed the supported archive size.")
            names: set[str] = set()
            for info in entries:
                name = info.orig_filename
                components = name.rstrip("/").split("/")
                if (
                    name.casefold() in names
                    or "\\" in name
                    or ":" in name
                    or any(not component or component in (".", "..") for component in components)
                    or any(not char.isprintable() for char in name)
                    or stat.S_ISLNK(info.external_attr >> 16)
                    or info.flag_bits & 1
                    or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                ):
                    raise PreparedError("The project archive contains unsupported entries.")
                names.add(name.casefold())

            contains_gcode = names_carry_gcode(list(names))
            if sliced:
                if not contains_gcode or archive.getinfo(_SLICE_CONFIG).file_size > _MAX_METADATA_BYTES:
                    raise PreparedError("Studio did not produce a valid sliced project.")
            elif contains_gcode:
                raise PreparedError("Choose a saved project without embedded G-code.")
            elif "[content_types].xml" not in names or not any(
                name.startswith("3d/") and name.endswith(".model") for name in names
            ):
                raise PreparedError("The saved project is missing its 3MF model.")

            info = archive.getinfo(CFG)
            if info.file_size > _MAX_METADATA_BYTES:
                raise PreparedError("The project settings exceed the supported metadata size.")
            settings = json.loads(archive.read(info), parse_float=_finite_number, parse_constant=_finite_number)
    except (KeyError, OSError, RecursionError, RuntimeError, ValueError, zipfile.BadZipFile, zlib.error) as exc:
        raise PreparedError("The archive does not contain readable Bambu Studio project settings.") from exc
    if not isinstance(settings, dict):
        raise PreparedError("The project settings must be a JSON object.")
    return settings


def _printer_setting(settings: dict, key: str) -> str:
    name = settings.get(key)
    if not isinstance(name, str) or not name.strip() or len(name) > 256 or not name.isprintable():
        raise PreparedError("The project must contain a saved printer model and preset.")
    return name


def _copy_upload(upload: BinaryIO, target: Path) -> str:
    digest = hashlib.sha256()
    total = 0
    with target.open("xb") as output:
        while chunk := upload.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                raise UploadTooLarge("The project must be 128 MiB or smaller.")
            digest.update(chunk)
            output.write(chunk)
    return digest.hexdigest()


def prepare_project(upload: BinaryIO, filename: str, owner: str | None) -> PreparedProjectResponse:
    source_name = _display_name(filename)
    root = prepared_dir()
    root.mkdir(parents=True, exist_ok=True)
    project_id = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(dir=root, prefix=".prepare-") as temporary:
        staging = Path(temporary) / "project"
        staging.mkdir()
        source = staging / "source.3mf"
        source_hash = _copy_upload(upload, source)
        settings = _archive_settings(source, sliced=False)
        result = PreparedProjectResponse(
            project_id=project_id,
            source_name=source_name,
            printer_model=_printer_setting(settings, "printer_model"),
            printer_preset=_printer_setting(settings, "printer_settings_id"),
            source_sha256=source_hash,
        )
        manifest = {"owner": owner, "project": result.model_dump()}
        (staging / "project.json").write_text(json.dumps(manifest), encoding="utf-8")
        staging.rename(root / project_id)
    return result


def _regular_file(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _owned_project(project_id: uuid.UUID, owner: str | None) -> tuple[Path, PreparedProjectResponse]:
    directory = prepared_dir() / project_id.hex
    try:
        manifest = json.loads((directory / "project.json").read_text(encoding="utf-8"))
        project = PreparedProjectResponse.model_validate(manifest["project"])
        if (
            manifest["owner"] == owner
            and project.project_id == project_id.hex
            and _regular_file(directory / "source.3mf")
        ):
            return directory, project
    except (KeyError, OSError, TypeError, ValueError):
        pass
    raise PreparedNotFound("Prepared project not found.")


def _nozzle_problems(settings: dict) -> list[str]:
    try:
        return remap.nozzle_state_problems(settings)
    except (TypeError, ValueError):
        return ["The saved project contains invalid nozzle settings."]


def _verify_settings(expected: dict, actual: dict, result: PreparedSliceResponse) -> None:
    for key in studio_cli.TRACKED_KEYS:
        if key in expected:
            if key not in actual:
                result.missing.append(key)
            elif json.dumps(expected[key], sort_keys=True) != json.dumps(actual[key], sort_keys=True):
                result.mismatches.append(PreparedSettingMismatch(key=key, expected=expected[key], actual=actual[key]))
    result.settings_match = not result.missing and not result.mismatches


def _source_matches(source: Path, expected_sha256: str) -> bool:
    try:
        return _regular_file(source) and sha256_file(source) == expected_sha256
    except OSError:
        return False


def slice_project(project_id: uuid.UUID, owner: str | None) -> PreparedSliceResponse:
    directory, project = _owned_project(project_id, owner)
    source = directory / "source.3mf"
    result = PreparedSliceResponse(source_unchanged=_source_matches(source, project.source_sha256))
    if not result.source_unchanged:
        result.error = "The prepared source has changed. Upload the saved project again."
        return result
    if not _STUDIO_SLOTS.acquire(blocking=False):
        raise StudioBusy("Studio is busy. Try slicing again after the current jobs finish.")
    try:
        with tempfile.TemporaryDirectory(dir=directory, prefix="slice-") as temporary:
            scratch = Path(temporary)
            copy = scratch / "project.3mf"
            shutil.copyfile(source, copy)
            expected = _archive_settings(copy, sliced=False)
            result.nozzle_problems = _nozzle_problems(expected)
            if sha256_file(copy) != project.source_sha256:
                result.source_unchanged = False
                result.error = "The prepared source has changed. Upload the saved project again."
                return result

            studio_output = scratch / "out"
            output = studio_output / _VERIFIED_OUTPUT
            run = studio_cli.slice_project(copy, _VERIFIED_OUTPUT, studio_output, read_metadata=False)
            result.slice_ok = run["ok"]
            result.source_unchanged = _source_matches(source, project.source_sha256)
            if not result.slice_ok:
                result.error = "Bambu Studio could not slice this saved project."
                return result
            if not result.source_unchanged:
                result.error = "The prepared source has changed. Upload the saved project again."
                return result

            if not _regular_file(output):
                raise PreparedError("The Studio output is not a regular file.")
            actual = _archive_settings(output, sliced=True)
            _verify_settings(expected, actual, result)
            if not result.settings_match:
                result.error = "Sliced settings differ from the saved project."
                return result
            estimates = StudioEstimates.model_validate(studio_cli.read_estimates(output))
            if estimates.prediction_s <= 0:
                result.error = "Studio did not report a positive print-time estimate."
                return result

            result_id = uuid.uuid4().hex
            result_directory = directory / "results" / result_id
            result_directory.mkdir(parents=True)
            output.rename(result_directory / _VERIFIED_OUTPUT)
            result.ok = True
            result.result_id = result_id
            result.output_name = _output_name(project)
            result.estimates = estimates
    except subprocess.TimeoutExpired:
        result.source_unchanged = _source_matches(source, project.source_sha256)
        result.error = "Bambu Studio took too long to slice this project."
    except (KeyError, OSError, PreparedError, RecursionError, ValueError, zipfile.BadZipFile):
        result.source_unchanged = _source_matches(source, project.source_sha256)
        result.error = "The prepared project or Studio output could not be verified."
    finally:
        _STUDIO_SLOTS.release()
    return result


def _output_name(project: PreparedProjectResponse) -> str:
    return f"{project.source_name[: -len('.3mf')]}.gcode.3mf"


def verified_download(project_id: uuid.UUID, result_id: uuid.UUID, owner: str | None) -> tuple[Path, str]:
    directory, project = _owned_project(project_id, owner)
    output = directory / "results" / result_id.hex / _VERIFIED_OUTPUT
    if not _regular_file(output):
        raise PreparedNotFound("Verified result not found.")
    return output, _output_name(project)
