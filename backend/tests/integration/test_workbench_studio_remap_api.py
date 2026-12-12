"""Integration tests for POST /workbench/studio/remap (lane A, Print Workbench phase 2).

A fake Bambu Studio reproduces the real 2.9.2.65 behaviour that matters here: re-slicing a saved
project whose `extruder_nozzle_stats` is an empty list fails with "No valid nozzle found".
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

FAKE_STUDIO = r"""#!{python}
import json, shutil, sys, zipfile
from pathlib import Path
a = sys.argv[1:]
if "--help" in a:
    print("BambuStudio-02.09.02.65:"); sys.exit(0)
out = Path(a[a.index("--outputdir") + 1]); name = a[a.index("--export-3mf") + 1]
src = Path([x for i, x in enumerate(a) if x.endswith(".3mf") and a[i - 1] != "--export-3mf"][-1])
out.mkdir(parents=True, exist_ok=True)
cfg = json.loads(zipfile.ZipFile(src).read("Metadata/project_settings.config"))
if "--load-settings" in a:
    machine, process = [json.loads(Path(p).read_text()) for p in a[a.index("--load-settings") + 1].split(";")]
    fils = [json.loads(Path(p).read_text()) for p in a[a.index("--load-filaments") + 1].split(";")]
    cfg.update({{k: v for k, v in machine.items() if k not in ("name", "from", "inherits", "type")}})
    cfg.update({{k: v for k, v in process.items() if k not in ("name", "from", "inherits", "type")}})
    cfg["printer_settings_id"] = machine["name"]; cfg["print_settings_id"] = process["name"]
    cfg["filament_settings_id"] = [f["name"] for f in fils]
if "--slice" in a and cfg.get("extruder_nozzle_stats") == []:
    (out / "result.json").write_text(json.dumps({{"return_code": -100, "error_string": "Failed slicing the model."}}))
    print("No valid nozzle found. Please check nozzle count."); sys.exit(156)
with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out / name, "w") as zout:
    for i in zin.infolist():
        zout.writestr(i, json.dumps(cfg) if i.filename == "Metadata/project_settings.config" else zin.read(i.filename))
    if "--slice" in a:
        zout.writestr("Metadata/slice_info.config", '<config><plate><metadata key="prediction" value="4321"/>'
                      '<metadata key="weight" value="9.5"/><filament id="1" used_g="9.5"/></plate></config>')
(out / "result.json").write_text(json.dumps({{"return_code": 0, "error_string": "Success."}}))
"""


def _profiles(root: Path) -> Path:
    v = root / "BBL"
    for sub, d in [
        (
            "machine",
            {
                "name": "Bambu Lab H2C 0.4 nozzle",
                "printer_model": "Bambu Lab H2C",
                "nozzle_diameter": ["0.4", "0.4"],
                "extruder_max_nozzle_count": ["1", "6"],
                "default_nozzle_volume_type": ["Standard", "Standard"],
            },
        ),
        ("process", {"name": "0.20mm Standard @BBL H2C", "layer_height": "0.2", "enable_support": "0"}),
        ("filament", {"name": "Bambu PLA Basic @BBL H2C", "nozzle_temperature": ["220", "220"]}),
    ]:
        (v / sub).mkdir(parents=True)
        (v / sub / f"{d['name']}.json").write_text(json.dumps(d))
    return v


def _project(path: Path, **overrides) -> Path:
    cfg = {
        "printer_model": "Bambu Lab P1S",
        "printer_variant": "0.4",
        "nozzle_diameter": ["0.4"],
        "print_settings_id": "0.20mm Standard @BBL P1S",
        "filament_settings_id": ["Bambu PLA Basic @BBL P1S"],
        "different_settings_to_system": ["enable_support", "", ""],
        "enable_support": "1",
        "layer_height": "0.2",
        "extruder_nozzle_stats": ["Standard#1"],
    }
    cfg.update(overrides)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", b"<model>mesh</model>" * 50)
        z.writestr(CFG, json.dumps(cfg))
    return path


@pytest.fixture
def remap_env(tmp_path, monkeypatch):
    from backend.app.core.config import settings as app_settings

    if os.name == "nt":
        # Windows cannot exec a shebang script; wrap it in a .cmd shim (same approach as lane C).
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
    monkeypatch.setenv("WORKBENCH_STUDIO_PROFILES", str(_profiles(tmp_path / "profiles")))
    monkeypatch.setenv("WORKBENCH_STORAGE_ROOTS", os.pathsep.join([str(root), str(tmp_path / "workbench")]))
    monkeypatch.setattr(app_settings, "base_dir", tmp_path)
    return root


class TestWorkbenchStudioRemapAPI:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_remap_to_h2c_saves_a_resliceable_project(self, async_client: AsyncClient, remap_env):
        src = _project(remap_env / "p1s.3mf")
        before = src.read_bytes()
        r = await async_client.post("/api/v1/workbench/studio/remap", json={"project_path": str(src)})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True, body
        assert body["chosen"] == {
            "machine": "Bambu Lab H2C 0.4 nozzle",
            "process": "0.20mm Standard @BBL H2C",
            "filaments": ["Bambu PLA Basic @BBL H2C"],
        }
        assert body["kept_process_keys"] == ["enable_support"]
        assert body["nozzle_problems"] == [] and body["settings_check"]["ok"] is True
        assert body["nozzle_state"]["extruder_nozzle_stats"] == ["Standard#1", "Standard#6"]
        assert body["reslice"]["ok"] is True and body["reslice"]["no_valid_nozzle_error"] is False
        assert body["reslice"]["estimates"]["prediction_s"] == 4321.0
        assert body["source_unchanged"] is True and src.read_bytes() == before
        with zipfile.ZipFile(body["project_path"]) as z:
            cfg = json.loads(z.read(CFG))
            assert z.read("3D/3dmodel.model") == b"<model>mesh</model>" * 50
        assert cfg["enable_support"] == "1" and cfg["printer_model"] == "Bambu Lab H2C"

        # The saved remapped project then slices through the ordinary /slice endpoint.
        sliced = (
            await async_client.post("/api/v1/workbench/studio/slice", json={"project_path": body["project_path"]})
        ).json()
        assert sliced["ok"] is True and sliced["nozzle_problems"] == []

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_remap_repairs_phase1_empty_nozzle_stats(self, async_client: AsyncClient, remap_env):
        broken = _project(
            remap_env / "h2c-saved.3mf",
            printer_model="Bambu Lab H2C",
            nozzle_diameter=["0.4", "0.4"],
            print_settings_id="0.20mm Standard @BBL H2C",
            filament_settings_id=["Bambu PLA Basic @BBL H2C"],
            extruder_nozzle_stats=[],
            extruder_max_nozzle_count=["1", "6"],
        )
        sliced = (await async_client.post("/api/v1/workbench/studio/slice", json={"project_path": str(broken)})).json()
        assert sliced["ok"] is False and any("present but empty" in p for p in sliced["nozzle_problems"])
        body = (await async_client.post("/api/v1/workbench/studio/remap", json={"project_path": str(broken)})).json()
        assert body["ok"] is True and body["previous_nozzle_state"]["extruder_nozzle_stats"] == []
        assert body["reslice"]["ok"] is True

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_remap_without_reslice_skips_check(self, async_client: AsyncClient, remap_env):
        src = _project(remap_env / "p1s.3mf")
        body = (
            await async_client.post(
                "/api/v1/workbench/studio/remap", json={"project_path": str(src), "verify_slice": False}
            )
        ).json()
        assert body["ok"] is True and body["reslice"] is None

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_remap_rejects_unmappable_and_outside(self, async_client: AsyncClient, remap_env, tmp_path):
        odd = _project(remap_env / "odd.3mf", filament_settings_id=["Mystery PLA @Brand"])
        r = await async_client.post("/api/v1/workbench/studio/remap", json={"project_path": str(odd)})
        assert r.status_code == 400 and "pass `filaments`" in r.json()["detail"]
        ok = await async_client.post(
            "/api/v1/workbench/studio/remap", json={"project_path": str(odd), "filaments": ["Bambu PLA Basic @BBL H2C"]}
        )
        assert ok.status_code == 200 and ok.json()["ok"] is True
        outside = _project(tmp_path / "outside.3mf")
        r = await async_client.post("/api/v1/workbench/studio/remap", json={"project_path": str(outside)})
        assert r.status_code == 400 and "storage roots" in r.json()["detail"]
        r = await async_client.post(
            "/api/v1/workbench/studio/remap",
            json={"project_path": str(_project(remap_env / "x.3mf")), "printer": "Bambu Lab Q9"},
        )
        assert r.status_code == 400 and "machine preset" in r.json()["detail"]
