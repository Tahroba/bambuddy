"""Offline integration coverage for guided Studio Workbench uploads and verified artifacts."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import create_access_token
from backend.app.core.config import settings as app_settings
from backend.app.core.permissions import Permission
from backend.app.models.group import Group
from backend.app.models.settings import Settings
from backend.app.models.user import User
from backend.app.services.workbench_studio import prepared, studio_cli

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

BASE = "/api/v1/workbench/studio"
PROJECT_CONFIG = "Metadata/project_settings.config"
SLICE_INFO = "Metadata/slice_info.config"
SAFE_PROJECT = {
    "printer_model": "Bambu Lab P1S",
    "printer_settings_id": "Bambu Lab P1S 0.4 nozzle",
    "print_settings_id": "0.20mm Standard @BBL X1C",
    "filament_settings_id": ["Bambu PLA Basic @BBL X1C"],
    "nozzle_diameter": ["0.4"],
    "layer_height": "0.2",
    "wall_loops": "2",
    "enable_support": "0",
    "extruder_nozzle_stats": ["Standard#1"],
}
SLICED_INFO = (
    '<config><plate><metadata key="prediction" value="1234"/>'
    '<metadata key="weight" value="5.5"/><filament id="1" used_g="5.5"/></plate></config>'
)


def _project(settings: dict | None = SAFE_PROJECT, *, sliced: bool = False) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("3D/3dmodel.model", "<model/>")
        if settings is not None:
            archive.writestr(PROJECT_CONFIG, json.dumps(settings))
        if sliced:
            archive.writestr(SLICE_INFO, SLICED_INFO)
            archive.writestr("Metadata/plate_1.gcode", "; synthetic test output\n")
    return data.getvalue()


async def _prepare(client: AsyncClient, payload: bytes, filename: str = "cube.3mf", **kwargs):
    return await client.post(
        f"{BASE}/prepare",
        files={"file": (filename, payload, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml")},
        **kwargs,
    )


def _download_url(project_id: str, result_id: str) -> str:
    return f"{BASE}/prepared/{project_id}/results/{result_id}"


@pytest.fixture
async def prepared_client(async_client: AsyncClient, tmp_path: Path, monkeypatch) -> AsyncClient:
    monkeypatch.setattr(app_settings, "base_dir", tmp_path)
    monkeypatch.setenv("WORKBENCH_STORAGE_ROOTS", str(tmp_path / "workbench"))
    async_client.headers["Host"] = "127.0.0.1"
    return async_client


@pytest.fixture
def fake_studio(monkeypatch, tmp_path: Path):
    def install(*, settings_override: dict | None = None, fail: bool = False) -> list[bytes]:
        source_bytes = []

        def slice_project(project: Path, out_name: str, outdir: Path, binary=None, *, read_metadata=True):
            project = Path(project)
            assert project.resolve().is_relative_to(tmp_path.resolve())
            assert read_metadata is False
            source_bytes.append(project.read_bytes())
            if fail:
                return {
                    "ok": False,
                    "exit_code": 156,
                    "result": {"return_code": -100, "error_string": "No valid nozzle found"},
                    "output": None,
                    "estimates": {"prediction_s": 1234},
                    "log_tail": "",
                }

            settings = studio_cli.read_project_settings(project)
            settings.update(settings_override or {})
            outdir = Path(outdir)
            outdir.mkdir(parents=True, exist_ok=True)
            output = outdir / out_name
            output.write_bytes(_project(settings, sliced=True))
            return {
                "ok": True,
                "exit_code": 0,
                "result": {"return_code": 0},
                "output": str(output),
                "estimates": studio_cli.read_estimates(output),
                "log_tail": "",
            }

        monkeypatch.setattr(studio_cli, "slice_project", slice_project)
        return source_bytes

    return install


@pytest.fixture
async def member_headers(db_session: AsyncSession) -> tuple[dict[str, str], dict[str, str]]:
    db_session.add(Settings(key="auth_enabled", value="true"))
    group = Group(
        name="Workbench Test Members",
        permissions=[Permission.LIBRARY_READ.value, Permission.LIBRARY_UPLOAD.value],
    )
    owner = User(username="workbench-owner", is_active=True, groups=[group])
    other = User(username="workbench-other", is_active=True, groups=[group])
    db_session.add_all([owner, other])
    await db_session.commit()
    return (
        {"Authorization": f"Bearer {create_access_token({'sub': owner.username})}"},
        {"Authorization": f"Bearer {create_access_token({'sub': other.username})}"},
    )


async def test_prepare_slice_and_download_verified_project(prepared_client: AsyncClient, fake_studio):
    source = _project()
    slicer_inputs = fake_studio()
    upload = await _prepare(prepared_client, source)
    assert upload.status_code == 200, upload.text
    prepared = upload.json()
    assert prepared["source_name"] == "cube.3mf"
    assert prepared["source_sha256"] == hashlib.sha256(source).hexdigest()
    assert prepared["printer_model"] == SAFE_PROJECT["printer_model"]
    assert prepared["printer_preset"] == SAFE_PROJECT["printer_settings_id"]
    assert "source_path" not in prepared
    assert slicer_inputs == []

    project_id = prepared["project_id"]
    response = await prepared_client.post(f"{BASE}/prepared/{project_id}/slice")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is True
    assert result["slice_ok"] is True
    assert result["settings_match"] is True
    assert result["source_unchanged"] is True
    assert result["missing"] == []
    assert result["mismatches"] == []
    assert result["nozzle_problems"] == []
    assert result["error"] is None
    assert result["estimates"]["prediction_s"] == 1234.0
    assert result["estimates"]["weight_g"] == 5.5
    assert "output_path" not in result
    assert slicer_inputs == [source]

    assert result["result_id"]
    assert result["output_name"].endswith(".gcode.3mf")
    download = await prepared_client.get(_download_url(project_id, result["result_id"]))
    assert download.status_code == 200, download.text
    assert "attachment" in download.headers["content-disposition"]
    assert result["output_name"] in download.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        assert json.loads(archive.read(PROJECT_CONFIG)) == SAFE_PROJECT
        assert archive.read(SLICE_INFO).decode() == SLICED_INFO


@pytest.mark.parametrize(
    ("filename", "payload"),
    [
        pytest.param("broken.3mf", b"not a 3MF archive", id="invalid-archive"),
        pytest.param("mesh.3mf", _project(None), id="project-settings-missing"),
        pytest.param("already-sliced.gcode.3mf", _project(sliced=True), id="sliced-extension"),
        pytest.param("renamed.3mf", _project(sliced=True), id="sliced-content"),
    ],
)
async def test_prepare_rejects_invalid_or_already_sliced_upload(
    prepared_client: AsyncClient, filename: str, payload: bytes, fake_studio
):
    slicer_inputs = fake_studio()
    response = await _prepare(prepared_client, payload, filename)
    assert response.status_code == 400, response.text
    assert "project_id" not in response.json()
    assert slicer_inputs == []


async def test_slice_mismatch_returns_no_download_or_estimates(prepared_client: AsyncClient, fake_studio):
    fake_studio(settings_override={"layer_height": "0.26"})
    upload = await _prepare(prepared_client, _project())
    assert upload.status_code == 200, upload.text
    response = await prepared_client.post(f"{BASE}/prepared/{upload.json()['project_id']}/slice")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is False
    assert result["slice_ok"] is True
    assert result["settings_match"] is False
    assert result["source_unchanged"] is True
    assert any(item["key"] == "layer_height" for item in result["mismatches"])
    assert result["result_id"] is None
    assert result["output_name"] is None
    assert result["estimates"] is None


async def test_slice_failure_returns_no_download_or_estimates(prepared_client: AsyncClient, fake_studio):
    fake_studio(fail=True)
    upload = await _prepare(prepared_client, _project())
    assert upload.status_code == 200, upload.text
    response = await prepared_client.post(f"{BASE}/prepared/{upload.json()['project_id']}/slice")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is False
    assert result["slice_ok"] is False
    assert result["settings_match"] is None
    assert result["source_unchanged"] is True
    assert result["error"]
    assert result["result_id"] is None
    assert result["output_name"] is None
    assert result["estimates"] is None


async def test_prepared_projects_and_results_are_owner_scoped(
    prepared_client: AsyncClient, member_headers, fake_studio
):
    owner, other = member_headers
    slicer_inputs = fake_studio()
    upload = await _prepare(prepared_client, _project(), headers=owner)
    assert upload.status_code == 200, upload.text
    other_upload = await _prepare(prepared_client, _project(), headers=other)
    assert other_upload.status_code == 200, other_upload.text
    project_id = upload.json()["project_id"]
    slice_url = f"{BASE}/prepared/{project_id}/slice"

    assert (await prepared_client.post(slice_url, headers=other)).status_code == 404
    assert slicer_inputs == []

    response = await prepared_client.post(slice_url, headers=owner)
    assert response.status_code == 200, response.text
    result_id = response.json()["result_id"]
    assert result_id

    download_url = _download_url(project_id, result_id)
    assert (await prepared_client.get(download_url, headers=other)).status_code == 404
    assert (await prepared_client.get(download_url, headers=owner)).status_code == 200
    other_project_id = other_upload.json()["project_id"]
    assert (await prepared_client.get(_download_url(other_project_id, result_id), headers=other)).status_code == 404


async def test_auth_off_prepared_endpoints_reject_nonloopback_and_foreign_origin(
    prepared_client: AsyncClient, fake_studio
):
    from backend.app.main import app

    fake_studio()
    upload = await _prepare(prepared_client, _project())
    project_id = upload.json()["project_id"]
    slice_url = f"{BASE}/prepared/{project_id}/slice"
    sliced = await prepared_client.post(slice_url)
    download_url = _download_url(project_id, sliced.json()["result_id"])

    # ASGI transport supplies a remote peer without opening a listener or sending network traffic.
    remote_transport = ASGITransport(app=app, client=("192.0.2.2", 18443))
    async with AsyncClient(transport=remote_transport, base_url="http://127.0.0.1") as remote:
        assert (await _prepare(remote, _project())).status_code == 403
        assert (await remote.post(slice_url)).status_code == 403
        assert (await remote.get(download_url)).status_code == 403

    assert (await _prepare(prepared_client, _project(), headers={"Host": "example.test"})).status_code == 403
    assert (await prepared_client.post(slice_url, headers={"Origin": "https://example.test"})).status_code == 403


async def test_prepare_rejects_oversized_file_body_and_settings(prepared_client: AsyncClient, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(prepared, "MAX_UPLOAD_BYTES", 1)
        assert (await _prepare(prepared_client, _project())).status_code == 413
        assert (await _prepare(prepared_client, b"0" * (70 * 1024))).status_code == 413

    monkeypatch.setattr(prepared, "_MAX_METADATA_BYTES", 32)
    response = await _prepare(prepared_client, _project())
    assert response.status_code == 400
    assert "metadata size" in response.json()["detail"]


async def test_existing_path_routes_cannot_open_prepared_storage(prepared_client: AsyncClient, monkeypatch, tmp_path):
    source = _project()
    upload = await _prepare(prepared_client, source)
    path = tmp_path / "workbench-prepared" / upload.json()["project_id"] / "source.3mf"
    assert path.read_bytes() == source
    monkeypatch.setenv("WORKBENCH_STORAGE_ROOTS", str(tmp_path))
    response = await prepared_client.post(f"{BASE}/check", json={"candidate_path": str(path), "slice_ok": False})
    assert response.status_code == 400
    assert "project ID" in response.json()["detail"]
