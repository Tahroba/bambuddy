"""Integration tests for /workbench/studio routes (Print Workbench phase-2 port).

A fake Bambu Studio executable stands in for the real binary so the suite stays fast and offline;
it mimics the CLI contract the harness qualified on Studio 2.9.2.65 (result.json in --outputdir,
--export-3mf, --slice 0). A real-Studio check is opt-in via WORKBENCH_REAL_STUDIO_FIXTURE.
"""

from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path

import pytest
from httpx import AsyncClient

CFG = "Metadata/project_settings.config"

FAKE_STUDIO = r'''#!{python}
import json, shutil, sys, zipfile
from pathlib import Path
a = sys.argv[1:]
if "--help" in a:
    print("BambuStudio-02.09.02.65:"); sys.exit(0)
out = Path(a[a.index("--outputdir") + 1]); name = a[a.index("--export-3mf") + 1]
src = Path([x for i, x in enumerate(a) if x.endswith(".3mf") and a[i - 1] != "--export-3mf"][-1])
out.mkdir(parents=True, exist_ok=True)
if "--slice" in a and "fail" in src.name:
    (out / "result.json").write_text(json.dumps({{"return_code": -100, "error_string": "No valid nozzle found"}}))
    sys.exit(1)
shutil.copy(src, out / name)
if "--slice" in a:
    with zipfile.ZipFile(out / name, "a") as z:
        z.writestr("Metadata/slice_info.config", '<config><plate><metadata key="prediction" value="1234"/>'
                   '<metadata key="weight" value="5.5"/><filament id="1" used_g="5.5"/></plate></config>')
(out / "result.json").write_text(json.dumps({{"return_code": 0, "error_string": "Success."}}))
'''


def _project(path: Path, **overrides) -> Path:
    cfg = {"printer_model": "Bambu Lab P1S", "layer_height": "0.2", "wall_loops": "2", "enable_support": "1",
           "filament_settings_id": ["Bambu PLA Basic @BBL X1C"], "nozzle_temperature": ["220"]}
    cfg.update(overrides)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", b"<model>mesh</model>" * 50)
        z.writestr(CFG, json.dumps(cfg))
    return path


@pytest.fixture
def workbench_env(tmp_path, monkeypatch):
    from backend.app.core.config import settings as app_settings

    if os.name == "nt":
        script = tmp_path / "bambu-studio.py"
        script.write_text(FAKE_STUDIO.format(python=sys.executable))
        fake = tmp_path / "bambu-studio.cmd"
        fake.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n')
    else:
        fake = tmp_path / "bambu-studio"
        fake.write_text(FAKE_STUDIO.format(python=sys.executable))
        fake.chmod(0o755)
    root = tmp_path / "projects"
    root.mkdir()
    monkeypatch.setenv("WORKBENCH_STUDIO_BIN", str(fake))
    monkeypatch.setenv("WORKBENCH_STORAGE_ROOTS", os.pathsep.join([str(root), str(tmp_path / "workbench")]))
    monkeypatch.setattr(app_settings, "base_dir", tmp_path)
    return root


class TestWorkbenchStudioAPI:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_status_reports_studio_version(self, async_client: AsyncClient, workbench_env):
        response = await async_client.get("/api/v1/workbench/studio/status")
        assert response.status_code == 200
        body = response.json()
        assert body["found"] is True and body["version"] == "2.9.2.65"

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_settings_write_changes_only_named_keys(self, async_client: AsyncClient, workbench_env):
        src = _project(workbench_env / "p.3mf")
        before = src.read_bytes()
        response = await async_client.post(
            "/api/v1/workbench/studio/settings",
            json={"source_path": str(src), "set_keys": {"layer_height": "0.16"}, "filament": {"0": {"nozzle_temperature": "225"}}},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["ok"] is True
        assert body["changed"] == ["layer_height", "nozzle_temperature[filament 0]"]
        assert body["unrelated_diff"] == [] and body["source_unchanged"] is True
        assert body["reopen"]["ok"] is True and body["reopen"]["changed_on_reopen"] == []
        with zipfile.ZipFile(body["candidate_path"]) as z:
            cfg = json.loads(z.read(CFG))
            assert z.read("3D/3dmodel.model") == b"<model>mesh</model>" * 50
        assert cfg["layer_height"] == "0.16" and cfg["nozzle_temperature"] == ["225"] and cfg["enable_support"] == "1"
        assert src.read_bytes() == before

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_settings_write_rejects_unknown_key_and_outside_path(self, async_client: AsyncClient, workbench_env, tmp_path):
        src = _project(workbench_env / "p.3mf")
        bad_key = await async_client.post("/api/v1/workbench/studio/settings", json={"source_path": str(src), "set_keys": {"nope": "1"}})
        assert bad_key.status_code == 400
        outside = _project(tmp_path / "outside.3mf")
        bad_path = await async_client.post("/api/v1/workbench/studio/settings", json={"source_path": str(outside)})
        assert bad_path.status_code == 400 and "storage roots" in bad_path.json()["detail"]

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_slice_then_check_matches_candidate(self, async_client: AsyncClient, workbench_env):
        src = _project(workbench_env / "p.3mf")
        sliced = (await async_client.post("/api/v1/workbench/studio/slice", json={"project_path": str(src)})).json()
        assert sliced["ok"] is True and sliced["estimates"]["prediction_s"] == 1234.0
        check = await async_client.post(
            "/api/v1/workbench/studio/check",
            json={"candidate_path": str(src), "slice_ok": True, "slice_output_path": sliced["output_path"]},
        )
        assert check.status_code == 200 and check.json()["ok"] is True and check.json()["settings_match"] is True

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_check_flags_settings_mismatch(self, async_client: AsyncClient, workbench_env):
        cand = _project(workbench_env / "cand.3mf", layer_height="0.16")
        other = _project(workbench_env / "other.3mf")
        sliced = (await async_client.post("/api/v1/workbench/studio/slice", json={"project_path": str(other)})).json()
        check = (await async_client.post(
            "/api/v1/workbench/studio/check",
            json={"candidate_path": str(cand), "slice_ok": True, "slice_output_path": sliced["output_path"]},
        )).json()
        assert check["ok"] is False and check["mismatches"][0]["key"] == "layer_height"

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_failed_slice_has_no_estimates_and_check_accepts_it(self, async_client: AsyncClient, workbench_env):
        src = _project(workbench_env / "fail.3mf")
        sliced = (await async_client.post("/api/v1/workbench/studio/slice", json={"project_path": str(src)})).json()
        assert sliced["ok"] is False and sliced["estimates"] == {} and sliced["output_path"] is None
        assert "No valid nozzle found" in sliced["error"]
        check = (await async_client.post(
            "/api/v1/workbench/studio/check",
            json={"candidate_path": str(src), "slice_ok": False, "estimates": sliced["estimates"]},
        )).json()
        assert check["ok"] is True and check["no_estimates"] is True
        leaked = (await async_client.post(
            "/api/v1/workbench/studio/check",
            json={"candidate_path": str(src), "slice_ok": False, "estimates": {"prediction_s": 9}},
        )).json()
        assert leaked["ok"] is False
