"""Unit tests for the Workbench Studio remap (lane A, Print Workbench phase 2).

Covers the H2C "No valid nozzle found" cause: a saved project carrying an empty
`extruder_nozzle_stats` list is flagged, and the remap writes the target printer's own
nozzle layout while copying every other archive entry unchanged.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from backend.app.services.workbench_studio import remap

CFG = "Metadata/project_settings.config"

H2C_MACHINE = {
    "name": "Bambu Lab H2C 0.4 nozzle",
    "type": "machine",
    "printer_model": "Bambu Lab H2C",
    "nozzle_diameter": ["0.4", "0.4"],
    "extruder_max_nozzle_count": ["1", "6"],
    "default_nozzle_volume_type": ["Standard", "Standard"],
}


def _profiles(root: Path) -> Path:
    v = root / "BBL"
    for sub, data in {
        "machine": [
            H2C_MACHINE,
            {
                "name": "Bambu Lab H2C 0.2 nozzle",
                "inherits": "Bambu Lab H2C 0.4 nozzle",
                "nozzle_diameter": ["0.2", "0.2"],
            },
        ],
        "process": [
            {
                "name": "0.20mm Standard @BBL H2C",
                "type": "process",
                "layer_height": "0.2",
                "enable_support": "0",
                "sparse_infill_density": "15%",
            }
        ],
        "filament": [
            {"name": "Bambu PLA Matte @BBL H2C", "type": "filament", "nozzle_temperature": ["220", "220"]},
            {
                "name": "Bambu PETG HF @BBL H2C",
                "type": "filament",
                "nozzle_temperature": ["245", "245"],
                "nozzle_temperature_initial_layer": ["255", "255"],
            },
        ],
    }.items():
        (v / sub).mkdir(parents=True)
        for d in data:
            (v / sub / f"{d['name']}.json").write_text(json.dumps(d))
    return v


def _settings(**kw):
    s = {
        "printer_model": "Bambu Lab H3C",
        "printer_variant": "0.4",
        "nozzle_diameter": ["0.4"],
        "print_settings_id": "0.20mm Standard @BBL H3C",
        "filament_settings_id": ["Bambu PLA Matte @BBL H3C", "Support - Bambu PETG"],
        "inherits_group": ["", "", "Bambu PETG HF @BBL H3C", ""],
        "different_settings_to_system": [
            "enable_support;sparse_infill_density",
            "",
            "nozzle_temperature_initial_layer",
            "",
        ],
        "enable_support": "1",
        "sparse_infill_density": "20%",
        "nozzle_temperature_initial_layer": ["220", "230"],
        "extruder_nozzle_stats": ["Standard#8"],
        "extruder_max_nozzle_count": ["9"],
    }
    s.update(kw)
    return s


class TestNozzleDefaults:
    def test_h2c_layout_matches_studio_saved_projects(self):
        layout = remap.nozzle_defaults(H2C_MACHINE)
        assert layout["extruder_nozzle_stats"] == ["Standard#1", "Standard#6"]
        assert layout["extruder_nozzle_count"] == ["1", "6"]
        assert layout["extruder_nozzle_volume_type"] == ["Standard"] * 7
        assert layout["nozzle_volume_type"] == ["Standard", "Standard"]

    def test_single_extruder_without_max_count_gets_one_nozzle(self):
        layout = remap.nozzle_defaults({"nozzle_diameter": ["0.4"]})
        assert layout["extruder_nozzle_stats"] == ["Standard#1"]


class TestNozzleStateProblems:
    def test_empty_stats_is_the_no_valid_nozzle_cause(self):
        problems = remap.nozzle_state_problems(
            {
                "extruder_nozzle_stats": [],
                "extruder_max_nozzle_count": ["1", "6"],
                "filament_settings_id": ["a", "b"],
                "filament_map": ["1"],
            }
        )
        assert any("present but empty" in p for p in problems)
        assert any("filament_map has 1 entries for 2" in p for p in problems)

    def test_studio_saved_h2c_state_is_clean(self):
        assert (
            remap.nozzle_state_problems(
                {
                    "extruder_nozzle_stats": ["Standard#1", "Standard#6"],
                    "extruder_nozzle_stats_new": ["Standard#1", "Standard#6"],
                    "extruder_max_nozzle_count": ["1", "6"],
                    "filament_settings_id": ["a"],
                    "filament_map": ["1"],
                }
            )
            == []
        )

    def test_wrong_extruder_count_and_zero_nozzles(self):
        problems = remap.nozzle_state_problems(
            {"extruder_nozzle_stats": ["Standard#0"], "extruder_max_nozzle_count": ["1", "6"]}
        )
        assert any("1 extruders, printer has 2" in p for p in problems)
        assert any("no nozzles" in p for p in problems)

    def test_absent_keys_are_fine(self):
        # Studio rebuilds stats itself when the key is absent.
        assert remap.nozzle_state_problems({"extruder_max_nozzle_count": ["1", "6"]}) == []


class TestPlan:
    def test_maps_presets_by_base_name_and_inherits(self, tmp_path):
        v = _profiles(tmp_path)
        chosen = remap.plan(_settings(), v)
        assert chosen["machine"] == "Bambu Lab H2C 0.4 nozzle"
        assert chosen["process"] == "0.20mm Standard @BBL H2C"
        assert chosen["filaments"] == ["Bambu PLA Matte @BBL H2C", "Bambu PETG HF @BBL H2C"]
        assert chosen["keep_process"] == {"enable_support": "1", "sparse_infill_density": "20%"}
        assert chosen["keep_filaments"] == {1: {"nozzle_temperature_initial_layer": "230"}}

    def test_nozzle_variant_picks_machine(self, tmp_path):
        v = _profiles(tmp_path)
        assert remap.plan(_settings(printer_variant="0.2"), v)["machine"] == "Bambu Lab H2C 0.2 nozzle"

    def test_unknown_filament_needs_explicit_choice(self, tmp_path):
        v = _profiles(tmp_path)
        s = _settings(
            filament_settings_id=["Weird Silk @Brand"],
            inherits_group=["", "", ""],
            different_settings_to_system=["", "", ""],
        )
        with pytest.raises(remap.RemapError, match="pass `filaments`"):
            remap.plan(s, v)
        assert remap.plan(s, v, filaments=["Bambu PLA Matte @BBL H2C"])["filaments"] == ["Bambu PLA Matte @BBL H2C"]

    def test_filament_count_must_match(self, tmp_path):
        with pytest.raises(remap.RemapError, match="2 project filaments"):
            remap.plan(_settings(), _profiles(tmp_path), filaments=["Bambu PLA Matte @BBL H2C"])

    def test_missing_machine(self, tmp_path):
        with pytest.raises(remap.RemapError, match="machine preset"):
            remap.plan(_settings(), _profiles(tmp_path), printer="Bambu Lab P9Z")


class TestStageAndWrite:
    def test_stage_applies_kept_edits_and_layout(self, tmp_path):
        v = _profiles(tmp_path)
        staged = remap.stage(tmp_path / "w", v, remap.plan(_settings(), v))
        machine = json.loads(staged["machine"].read_text())
        process = json.loads(staged["process"].read_text())
        petg = json.loads(staged["filaments"][1].read_text())
        assert machine["extruder_nozzle_count"] == ["1", "6"] and machine["from"] == "system"
        assert process["enable_support"] == "1" and process["sparse_infill_density"] == "20%"
        assert petg["nozzle_temperature_initial_layer"] == ["230", "230"]
        assert petg["nozzle_temperature"] == ["245", "245"]

    def test_write_nozzle_state_changes_only_nozzle_keys(self, tmp_path):
        src = tmp_path / "s.3mf"
        settings = _settings(extruder_nozzle_stats=[], filament_map=["1"])
        with zipfile.ZipFile(src, "w") as z:
            z.writestr("3D/3dmodel.model", b"<mesh/>" * 100)
            z.writestr(CFG, json.dumps(settings))
        state = remap.target_nozzle_state(remap.nozzle_defaults(H2C_MACHINE), 2)
        previous = remap.write_nozzle_state(src, tmp_path / "d.3mf", state)
        assert previous["extruder_nozzle_stats"] == [] and previous["filament_map"] == ["1"]
        with zipfile.ZipFile(tmp_path / "d.3mf") as z:
            out = json.loads(z.read(CFG))
            assert z.read("3D/3dmodel.model") == b"<mesh/>" * 100
        assert out["extruder_nozzle_stats_new"] == ["Standard#1", "Standard#6"]
        assert out["filament_map"] == ["1", "1"] and out["filament_nozzle_map"] == ["0", "0"]
        unchanged = {k: v for k, v in settings.items() if k not in remap.NOZZLE_STATE_KEYS}
        assert {k: out[k] for k in unchanged} == unchanged
        # Studio writes the H2C extruder_max_nozzle_count from the loaded machine preset.
        assert remap.nozzle_state_problems({**out, "extruder_max_nozzle_count": ["1", "6"]}) == []
