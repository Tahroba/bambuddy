"""Qualify Bambu Studio's own project save vs the custom 3MF settings writer.

Reproducible CLI script (Print Workbench phase 2, Lane C). Copies the input
3MF into --out (never modifies the original), runs Bambu Studio headless with
a private --datadir under --out (never touches user AppData profiles), and
prints a JSON summary comparing:
  - W        : custom writer (settings_writer.write_edits)
  - S0       : Studio reopen + --export-3mf of unchanged source (noise baseline)
  - S        : Studio --load-settings + --load-filaments + --export-3mf with edits
  - W-reopen : W reopened + --export-3mf by Studio
  - Probes   : partial-override CLI test and pre-existing project-local override test
  - Slices   : adapter slice route on W and S (plate 0 + plate 1 check), plus
               a non-H2C (P1S generated-cube) saved-project slice control so
               sliced estimates and tracked settings are also compared end-to-end.

Usage (from repo root):
  python scripts/workbench/qualify_save.py \\
      --input C:\\Workbench\\baseline\\projects\\baseline.3mf \\
      --out C:\\Workbench\\phase2\\lane-c-scratch\\qualify-save
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

# Ensure repo root is importable when invoked as a script.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.services.workbench_studio import (  # noqa: E402
    hashing,
    presets,
    settings_writer,
    studio,
    studio_cli,
)

DEFAULT_EXPECTED_SHA256 = "488d415f33207c45f60249bd93db3f9c2c48837e45fb6426013e1bd24547e661"
CFG_ENTRY = "Metadata/project_settings.config"

DEFAULT_SET_KEYS = {
    "layer_height": "0.16",
    "wall_loops": "3",
    "sparse_infill_density": "25%",
}
DEFAULT_FILAMENT_EDITS = {
    0: {"nozzle_temperature": "225"},
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inspect_archive(path: Path) -> dict[str, dict]:
    entries: dict[str, dict] = {}
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            raw = zf.read(info.filename)
            entries[info.filename] = {
                "size": len(raw),
                "compress_type": info.compress_type,
                "sha256": sha256_bytes(raw),
            }
    return entries


def read_settings(path: Path) -> dict:
    with zipfile.ZipFile(path, "r") as zf:
        return json.loads(zf.read(CFG_ENTRY).decode("utf-8"))


def _read_entry_text(path: Path, entry: str) -> str:
    with zipfile.ZipFile(path, "r") as zf:
        return zf.read(entry).decode("utf-8", errors="replace")


def _is_per_filament_array(settings: dict, key: str, value) -> bool:
    if not isinstance(value, list):
        return False
    n_fil = len(settings.get("filament_settings_id") or [])
    if n_fil <= 0:
        return False
    if key.startswith("filament_") or key in {
        "nozzle_temperature",
        "nozzle_temperature_initial_layer",
        "nozzle_temperature_range_high",
        "nozzle_temperature_range_low",
        "hot_plate_temp",
        "hot_plate_temp_initial_layer",
        "textured_plate_temp",
        "textured_plate_temp_initial_layer",
        "cool_plate_temp",
        "cool_plate_temp_initial_layer",
        "eng_plate_temp",
        "eng_plate_temp_initial_layer",
        "supertack_plate_temp",
        "supertack_plate_temp_initial_layer",
        "compatible_printers_condition",
    }:
        return True
    return len(value) >= n_fil and (len(value) % n_fil == 0)


def compare_pair(
    name_a: str,
    path_a: Path,
    name_b: str,
    path_b: Path,
    intended_keys: set[str],
    expected_b: dict | None = None,
) -> dict:
    cfg_a = read_settings(path_a)
    cfg_b = read_settings(path_b)
    all_keys = sorted(set(cfg_a) | set(cfg_b))

    only_in_a = sorted(k for k in cfg_a if k not in cfg_b)
    only_in_b = sorted(k for k in cfg_b if k not in cfg_a)

    intended_diffs: dict[str, dict] = {}
    unrelated_diffs: dict[str, dict] = {}
    per_filament_diffs: dict[str, dict] = {}

    for k in all_keys:
        va = cfg_a.get(k, "<MISSING>")
        vb = cfg_b.get(k, "<MISSING>")
        if va != vb:
            entry = {"a": va, "b": vb}
            if k in intended_keys:
                intended_diffs[k] = entry
            else:
                unrelated_diffs[k] = entry
            if _is_per_filament_array(cfg_a, k, va) or _is_per_filament_array(cfg_b, k, vb):
                per_filament_diffs[k] = entry

    expected_check = None
    if expected_b is not None:
        mismatches = {}
        for k, want in expected_b.items():
            got = cfg_b.get(k, "<MISSING>")
            if got != want:
                mismatches[k] = {"expected": want, "actual": got}
        expected_check = {
            "all_intended_applied": not mismatches,
            "mismatches": mismatches,
        }

    arc_a = inspect_archive(path_a)
    arc_b = inspect_archive(path_b)
    names_a = set(arc_a)
    names_b = set(arc_b)
    entries_only_a = sorted(names_a - names_b)
    entries_only_b = sorted(names_b - names_a)
    common = sorted(names_a & names_b)

    entry_rows = []
    identical_entries = []
    changed_entries = []
    for ename in common:
        same = arc_a[ename]["sha256"] == arc_b[ename]["sha256"]
        row = {
            "name": ename,
            "byte_identical": same,
            "size_a": arc_a[ename]["size"],
            "size_b": arc_b[ename]["size"],
            "sha256_a": arc_a[ename]["sha256"],
            "sha256_b": arc_b[ename]["sha256"],
        }
        entry_rows.append(row)
        if same:
            identical_entries.append(ename)
        else:
            changed_entries.append(ename)

    return {
        "pair": f"{name_a} vs {name_b}",
        "file_a": str(path_a),
        "file_b": str(path_b),
        "sha256_a": hashing.sha256_file(path_a),
        "sha256_b": hashing.sha256_file(path_b),
        "settings": {
            "total_keys_a": len(cfg_a),
            "total_keys_b": len(cfg_b),
            "keys_only_in_a": only_in_a,
            "keys_only_in_b": only_in_b,
            "intended_diffs": intended_diffs,
            "unrelated_diff_count": len(unrelated_diffs),
            "unrelated_diffs": unrelated_diffs,
            "per_filament_diff_count": len(per_filament_diffs),
            "per_filament_diffs": per_filament_diffs,
            "expected_check": expected_check,
        },
        "archive": {
            "count_a": len(arc_a),
            "count_b": len(arc_b),
            "only_in_a": entries_only_a,
            "only_in_b": entries_only_b,
            "identical_count": len(identical_entries),
            "changed_count": len(changed_entries),
            "identical_entries": identical_entries,
            "changed_entries": changed_entries,
            "entries": entry_rows,
        },
    }


def stage_presets_fast(
    work: Path,
    machine_name: str,
    process_name: str,
    filament_names: list[str],
    vdir: Path,
    idx: dict,
    overrides: dict | None = None,
) -> dict:
    """Same flattening logic as studio_cli.stage_presets, reusing a single preset index."""
    overrides = overrides or {}
    pdir = Path(work) / "presets"
    pdir.mkdir(parents=True, exist_ok=True)

    m = presets.resolve(vdir, machine_name, _idx=idx)
    if m.get("printer_model") == "Bambu Lab H2C" and len(m.get("nozzle_diameter", [])) == 2:
        m["extruder_nozzle_count"] = ["1", "1"]
    m.update(overrides.get("machine", {}))

    p = presets.resolve(vdir, process_name, _idx=idx)
    p.update(overrides.get("process", {}))

    out = {"machine": pdir / "machine.json", "process": pdir / "process.json", "filaments": []}
    out["machine"].write_text(json.dumps(m, indent=1), encoding="utf-8")
    out["process"].write_text(json.dumps(p, indent=1), encoding="utf-8")

    for i, fname in enumerate(filament_names):
        fd = presets.resolve(vdir, fname, _idx=idx)
        fil_ov = (overrides.get("filaments") or {}).get(i, {})
        for k, v in fil_ov.items():
            if isinstance(fd.get(k), list) and not isinstance(v, list):
                fd[k] = [str(v)] * len(fd[k])
            else:
                fd[k] = v
        fp = pdir / f"filament-{i + 1}.json"
        fp.write_text(json.dumps(fd, indent=1), encoding="utf-8")
        out["filaments"].append(fp)
    return out


def _write_unit_cube_stl(dest: Path, size_mm: float = 20.0) -> Path:
    s = size_mm
    tris = [
        ((0, 0, -1), (0, 0, 0), (s, s, 0), (s, 0, 0)),
        ((0, 0, -1), (0, 0, 0), (0, s, 0), (s, s, 0)),
        ((0, 0, 1), (0, 0, s), (s, 0, s), (s, s, s)),
        ((0, 0, 1), (0, 0, s), (s, s, s), (0, s, s)),
        ((0, -1, 0), (0, 0, 0), (s, 0, 0), (s, 0, s)),
        ((0, -1, 0), (0, 0, 0), (s, 0, s), (0, 0, s)),
        ((0, 1, 0), (0, s, 0), (s, s, s), (s, s, 0)),
        ((0, 1, 0), (0, s, 0), (0, s, s), (s, s, s)),
        ((-1, 0, 0), (0, 0, 0), (0, 0, s), (0, s, s)),
        ((-1, 0, 0), (0, 0, 0), (0, s, s), (0, s, 0)),
        ((1, 0, 0), (s, 0, 0), (s, s, s), (s, 0, s)),
        ((1, 0, 0), (s, 0, 0), (s, s, 0), (s, s, s)),
    ]
    lines = ["solid cube"]
    for n, a, b, c in tris:
        lines.extend(
            [
                f"  facet normal {n[0]} {n[1]} {n[2]}",
                "    outer loop",
                f"      vertex {a[0]} {a[1]} {a[2]}",
                f"      vertex {b[0]} {b[1]} {b[2]}",
                f"      vertex {c[0]} {c[1]} {c[2]}",
                "    endloop",
                "  endfacet",
            ]
        )
    lines.append("endsolid cube")
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


def run_slice_with_plate_check(project: Path, label: str, outdir: Path, binary: str) -> dict:
    """Run adapter slice route (--slice 0), and also probe --slice 1 if plate 0 fails."""
    p0_dir = outdir / "plate0"
    run0 = studio_cli.slice_project(project, f"{label}.plate0.gcode.3mf", p0_dir, binary=binary)
    res: dict = {
        "label": label,
        "project": str(project),
        "plate0": {
            "cmd": run0["cmd"],
            "exit_code": run0["exit_code"],
            "ok": run0["ok"],
            "result": run0["result"],
            "output": run0["output"],
            "estimates": run0["estimates"],
            "log_tail": run0["log_tail"][-800:],
        },
    }
    if run0["ok"] and run0["output"]:
        res["plate0"]["tracked_compare"] = studio_cli.compare(
            studio_cli.tracked(project), Path(run0["output"])
        )
        res["plate0"]["tracked"] = studio_cli.tracked(Path(run0["output"]))
        return res

    # Fallback diagnostic: try --slice 1 (1-based plate index) to see if plate 0 vs 1 differs.
    p1_dir = outdir / "plate1"
    out_name = f"{label}.plate1.gcode.3mf"
    run1 = studio_cli._run(["--slice", "1", "--export-3mf", out_name, str(project)], p1_dir, binary=binary)
    out1 = p1_dir / out_name
    ok1 = run1["exit_code"] == 0 and run1["result"].get("return_code") == 0 and out1.is_file()
    res["plate1"] = {
        "cmd": run1["cmd"],
        "exit_code": run1["exit_code"],
        "ok": ok1,
        "result": run1["result"],
        "output": str(out1) if ok1 else None,
        "estimates": studio_cli.read_estimates(out1) if ok1 else {},
        "log_tail": run1["log_tail"][-800:],
    }
    if ok1:
        res["plate1"]["tracked_compare"] = studio_cli.compare(studio_cli.tracked(project), out1)
        res["plate1"]["tracked"] = studio_cli.tracked(out1)
    return res


def run_p1s_slice_control(out_dir: Path, vdir: Path, idx: dict, studio_bin: str) -> dict:
    """Non-H2C control (Bambu Lab P1S 0.4 nozzle, generated 20mm cube) to compare sliced W vs S."""
    ctrl = out_dir / "p1s_slice_control"
    ctrl.mkdir(parents=True, exist_ok=True)
    cube_stl = _write_unit_cube_stl(ctrl / "cube_20mm.stl")

    machine = "Bambu Lab P1S 0.4 nozzle"
    process = "0.20mm Standard @BBL X1C"
    filaments = ["Bambu PLA Basic @BBL X1C"]

    staged_base = stage_presets_fast(ctrl / "base", machine, process, filaments, vdir, idx)
    exp_base = studio_cli.export_project(
        [cube_stl], staged_base, "p1s_base.3mf", ctrl / "base", arrange=True, binary=studio_bin
    )
    if not exp_base["ok"]:
        return {"ok": False, "error": "failed to build P1S base project", "export": exp_base}

    base_3mf = Path(exp_base["output"])
    # Plant pre-existing project-local overrides (process + filament).
    local_set = {"enable_support": "1"}
    local_fil = {0: {"nozzle_temperature_initial_layer": "230"}}
    src_ov = ctrl / "p1s_with_overrides.3mf"
    settings_writer.write_edits(base_3mf, src_ov, set_keys=local_set, filament=local_fil)

    # Apply the same edit set via custom writer (W) and Studio CLI (S).
    w_path = ctrl / "p1s_W.3mf"
    settings_writer.write_edits(src_ov, w_path, set_keys=DEFAULT_SET_KEYS, filament=DEFAULT_FILAMENT_EDITS)

    staged_edit = stage_presets_fast(
        ctrl / "S",
        machine,
        process,
        filaments,
        vdir,
        idx,
        overrides={
            "process": dict(DEFAULT_SET_KEYS),
            "filaments": {0: {"nozzle_temperature": "225"}},
        },
    )
    exp_s = studio_cli.export_project(
        [src_ov], staged_edit, "p1s_S.3mf", ctrl / "S", arrange=False, binary=studio_bin
    )
    s_path = Path(exp_s["output"])

    sw = studio_cli.slice_project(w_path, "p1s_W.gcode.3mf", ctrl / "slice_W", binary=studio_bin)
    ss = studio_cli.slice_project(s_path, "p1s_S.gcode.3mf", ctrl / "slice_S", binary=studio_bin)

    w_tracked_out = studio_cli.tracked(Path(sw["output"])) if sw["ok"] and sw["output"] else {}
    s_tracked_out = studio_cli.tracked(Path(ss["output"])) if ss["ok"] and ss["output"] else {}
    tracked_diffs_w_vs_s = {
        k: {"W_sliced": w_tracked_out.get(k), "S_sliced": s_tracked_out.get(k)}
        for k in sorted(set(w_tracked_out) | set(s_tracked_out))
        if w_tracked_out.get(k) != s_tracked_out.get(k)
    }

    return {
        "ok": bool(sw["ok"] and ss["ok"]),
        "local_overrides_planted": {
            "enable_support": "1",
            "nozzle_temperature_initial_layer[filament 0]": "230",
        },
        "W_slice": {
            "cmd": sw["cmd"],
            "ok": sw["ok"],
            "exit_code": sw["exit_code"],
            "estimates": sw["estimates"],
            "tracked_compare_vs_candidate": (
                studio_cli.compare(studio_cli.tracked(w_path), Path(sw["output"]))
                if sw["ok"] and sw["output"]
                else None
            ),
            "tracked": w_tracked_out,
        },
        "S_slice": {
            "cmd": ss["cmd"],
            "ok": ss["ok"],
            "exit_code": ss["exit_code"],
            "estimates": ss["estimates"],
            "tracked_compare_vs_candidate": (
                studio_cli.compare(studio_cli.tracked(s_path), Path(ss["output"]))
                if ss["ok"] and ss["output"]
                else None
            ),
            "tracked": s_tracked_out,
        },
        "tracked_diffs_W_sliced_vs_S_sliced": tracked_diffs_w_vs_s,
    }


def qualify(
    input_path: Path,
    out_dir: Path,
    expected_sha256: str | None = DEFAULT_EXPECTED_SHA256,
    binary: str | None = None,
    profiles_dir: Path | None = None,
) -> dict:
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    studio_bin = binary or os.environ.get("WORKBENCH_STUDIO_BIN") or studio_cli.default_binary()
    vdir = profiles_dir or Path(
        os.environ.get("WORKBENCH_STUDIO_PROFILES") or studio_cli.vendor_dir(studio_bin)
    )
    os.environ["WORKBENCH_STUDIO_BIN"] = str(studio_bin)
    os.environ["WORKBENCH_STUDIO_PROFILES"] = str(vdir)

    disc = studio.discover(explicit=str(studio_bin))

    # 1. Copy source 3MF to scratch and verify SHA-256 (never modify input).
    src_dir = out_dir / "source"
    src_dir.mkdir(parents=True, exist_ok=True)
    src_copy = src_dir / input_path.name
    shutil.copy2(input_path, src_copy)
    src_sha = hashing.sha256_file(src_copy)
    if expected_sha256 and src_sha.lower() != expected_sha256.lower():
        raise ValueError(f"Input SHA-256 mismatch: expected {expected_sha256}, got {src_sha}")

    src_cfg = read_settings(src_copy)
    n_fil = len(src_cfg["filament_settings_id"])
    per_fil = len(src_cfg["nozzle_temperature"]) // n_fil

    expected_nozzle = list(src_cfg["nozzle_temperature"])
    for v in range(per_fil):
        expected_nozzle[v] = "225"

    expected_values = {
        **DEFAULT_SET_KEYS,
        "nozzle_temperature": expected_nozzle,
    }
    intended_keys = set(expected_values)

    # 2. Produce W via custom settings writer.
    w_dir = out_dir / "W"
    w_dir.mkdir(parents=True, exist_ok=True)
    w_path = w_dir / "W.3mf"
    w_changed = settings_writer.write_edits(
        src_copy, w_path, set_keys=DEFAULT_SET_KEYS, filament=DEFAULT_FILAMENT_EDITS
    )

    # 3. Produce S0: Studio reopen + export of UNCHANGED source.
    s0_dir = out_dir / "S0"
    s0_run = studio_cli._run(
        ["--arrange", "0", "--orient", "0", "--export-3mf", "S0.3mf", str(src_copy)],
        s0_dir,
        binary=str(studio_bin),
    )
    s0_path = s0_dir / "S0.3mf"
    s0_ok = s0_run["exit_code"] == 0 and s0_run["result"].get("return_code") == 0 and s0_path.is_file()

    # 4. Produce S: Studio --load-settings + --load-filaments with the same edits.
    idx = presets._index(vdir)
    s_dir = out_dir / "S"
    staged = stage_presets_fast(
        work=s_dir,
        machine_name=src_cfg["printer_settings_id"],
        process_name=src_cfg["print_settings_id"],
        filament_names=src_cfg["filament_settings_id"],
        vdir=vdir,
        idx=idx,
        overrides={
            "process": dict(DEFAULT_SET_KEYS),
            "filaments": {0: {"nozzle_temperature": "225"}},
        },
    )
    s_run = studio_cli.export_project(
        [src_copy], staged, "S.3mf", s_dir, arrange=False, binary=str(studio_bin)
    )
    s_path = s_dir / "S.3mf"

    # 5. Produce W-reopen: Studio reopen + export of W.
    wr_dir = out_dir / "W-reopen"
    wr_run = studio_cli._run(
        ["--arrange", "0", "--orient", "0", "--export-3mf", "W-reopen.3mf", str(w_path)],
        wr_dir,
        binary=str(studio_bin),
    )
    wr_path = wr_dir / "W-reopen.3mf"
    wr_ok = wr_run["exit_code"] == 0 and wr_run["result"].get("return_code") == 0 and wr_path.is_file()

    # Capture unified diff of 3D/3dmodel.model between source and S0.
    model_diff = ""
    if s0_ok:
        model_diff = "".join(
            difflib.unified_diff(
                _read_entry_text(src_copy, "3D/3dmodel.model").splitlines(True),
                _read_entry_text(s0_path, "3D/3dmodel.model").splitlines(True),
                fromfile="source/3D/3dmodel.model",
                tofile="S0/3D/3dmodel.model",
            )
        )

    # 6. Probe A: Does Studio CLI accept a partial override JSON via --load-settings alone?
    sp_dir = out_dir / "probe_partial"
    sp_dir.mkdir(parents=True, exist_ok=True)
    partial_json = sp_dir / "partial_override.json"
    partial_json.write_text(json.dumps(DEFAULT_SET_KEYS, indent=2), encoding="utf-8")
    sp_run = studio_cli._run(
        [
            "--load-settings",
            str(partial_json),
            "--arrange",
            "0",
            "--orient",
            "0",
            "--export-3mf",
            "S-partial.3mf",
            str(src_copy),
        ],
        sp_dir,
        binary=str(studio_bin),
    )
    sp_path = sp_dir / "S-partial.3mf"
    sp_ok = sp_run["exit_code"] == 0 and sp_run["result"].get("return_code") == 0 and sp_path.is_file()
    probe_partial = {
        "cmd": sp_run["cmd"],
        "exit_code": sp_run["exit_code"],
        "ok": sp_ok,
        "result": sp_run["result"],
    }

    # 7. Probe B: Project-local override preservation check on baseline.3mf.
    ov_dir = out_dir / "probe_override_preservation"
    ov_dir.mkdir(parents=True, exist_ok=True)
    ov_src = ov_dir / "source_with_local_overrides.3mf"
    local_set = {"enable_support": "1", "brim_type": "outer_only"}
    local_fil = {0: {"nozzle_temperature_initial_layer": "230"}}
    settings_writer.write_edits(src_copy, ov_src, set_keys=local_set, filament=local_fil)

    ov_s_run = studio_cli.export_project(
        [ov_src], staged, "S_on_overridden.3mf", ov_dir / "studio", arrange=False, binary=str(studio_bin)
    )
    ov_s_path = ov_dir / "studio" / "S_on_overridden.3mf"
    ov_w_path = ov_dir / "W_on_overridden.3mf"
    settings_writer.write_edits(ov_src, ov_w_path, set_keys=DEFAULT_SET_KEYS, filament=DEFAULT_FILAMENT_EDITS)

    planted_keys = ["enable_support", "brim_type", "nozzle_temperature_initial_layer"]
    before_ov = {k: read_settings(ov_src).get(k) for k in planted_keys}
    studio_after = {k: read_settings(ov_s_path).get(k) for k in planted_keys} if ov_s_run["ok"] else None
    writer_after = {k: read_settings(ov_w_path).get(k) for k in planted_keys}
    ov_probe = {
        "before": before_ov,
        "studio_cmd": ov_s_run["cmd"],
        "studio_ok": ov_s_run["ok"],
        "studio_after": studio_after,
        "writer_after": writer_after,
        "studio_preserved_local_overrides": studio_after == before_ov if studio_after is not None else False,
        "writer_preserved_local_overrides": writer_after == before_ov,
    }

    # 8. Required pairwise comparisons.
    comparisons = {
        "source_vs_W": compare_pair("source", src_copy, "W", w_path, intended_keys, expected_values),
        "source_vs_S0": (
            compare_pair("source", src_copy, "S0", s0_path, set()) if s0_ok else {"ok": False}
        ),
        "source_vs_S": (
            compare_pair("source", src_copy, "S", s_path, intended_keys, expected_values)
            if s_run["ok"]
            else {"ok": False}
        ),
        "W_vs_S": (
            compare_pair("W", w_path, "S", s_path, set()) if s_run["ok"] else {"ok": False}
        ),
        "W_vs_W-reopen": (
            compare_pair("W", w_path, "W-reopen", wr_path, set()) if wr_ok else {"ok": False}
        ),
    }

    # 9. Slice W and S via adapter slice route (plus unmodified source diagnostic & H2C STL build_and_slice).
    slice_w = run_slice_with_plate_check(w_path, "W", out_dir / "slice_W", str(studio_bin))
    slice_s = (
        run_slice_with_plate_check(s_path, "S", out_dir / "slice_S", str(studio_bin))
        if s_run["ok"]
        else {"ok": False, "error": "S export failed"}
    )
    slice_src = studio_cli.slice_project(
        src_copy, "source.plate0.gcode.3mf", out_dir / "slice_source_diag", binary=str(studio_bin)
    )
    h2c_cube_stl = _write_unit_cube_stl(out_dir / "h2c_diag_cube_20mm.stl")
    h2c_build_slice = studio_cli.build_and_slice(
        [h2c_cube_stl], staged, "h2c_cube.gcode.3mf", out_dir / "h2c_build_and_slice_diag", binary=str(studio_bin)
    )

    # 10. Non-H2C (P1S) saved-project slice control to compare sliced estimates & tracked settings of W vs S.
    p1s_control = run_p1s_slice_control(out_dir, vdir, idx, str(studio_bin))

    summary = {
        "studio": disc,
        "profiles_dir": str(vdir),
        "input": {
            "original_path": str(input_path),
            "scratch_copy": str(src_copy),
            "sha256": src_sha,
            "sha256_verified": expected_sha256 is None or src_sha.lower() == expected_sha256.lower(),
            "printer_model": src_cfg.get("printer_model"),
            "printer_settings_id": src_cfg.get("printer_settings_id"),
            "print_settings_id": src_cfg.get("print_settings_id"),
            "filament_settings_id": src_cfg.get("filament_settings_id"),
            "different_settings_to_system": src_cfg.get("different_settings_to_system"),
        },
        "edits": {
            "set_keys": DEFAULT_SET_KEYS,
            "filament": {str(k): v for k, v in DEFAULT_FILAMENT_EDITS.items()},
            "expected_values": expected_values,
        },
        "artifacts": {
            "W": {"path": str(w_path), "sha256": hashing.sha256_file(w_path), "changed": w_changed},
            "S0": {
                "path": str(s0_path) if s0_ok else None,
                "sha256": hashing.sha256_file(s0_path) if s0_ok else None,
                "ok": s0_ok,
                "cmd": s0_run["cmd"],
                "exit_code": s0_run["exit_code"],
                "result": s0_run["result"],
            },
            "S": {
                "path": str(s_path) if s_run["ok"] else None,
                "sha256": hashing.sha256_file(s_path) if s_run["ok"] else None,
                "ok": s_run["ok"],
                "cmd": s_run["cmd"],
                "exit_code": s_run["exit_code"],
                "result": s_run["result"],
            },
            "W-reopen": {
                "path": str(wr_path) if wr_ok else None,
                "sha256": hashing.sha256_file(wr_path) if wr_ok else None,
                "ok": wr_ok,
                "cmd": wr_run["cmd"],
                "exit_code": wr_run["exit_code"],
                "result": wr_run["result"],
            },
        },
        "model_xml_diff_source_vs_S0": model_diff,
        "comparisons": comparisons,
        "probes": {
            "partial_load_settings": probe_partial,
            "override_preservation": ov_probe,
        },
        "slices": {
            "W": slice_w,
            "S": slice_s,
            "source_unchanged_diagnostic": {
                "cmd": slice_src["cmd"],
                "ok": slice_src["ok"],
                "exit_code": slice_src["exit_code"],
                "result": slice_src["result"],
            },
            "h2c_build_and_slice_from_stl_diagnostic": {
                "cmd": h2c_build_slice["cmd"],
                "ok": h2c_build_slice["ok"],
                "exit_code": h2c_build_slice["exit_code"],
                "estimates": h2c_build_slice["estimates"],
            },
            "p1s_saved_project_slice_control": p1s_control,
        },
    }

    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Qualify Bambu Studio CLI save vs custom 3MF settings writer."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(r"C:\Workbench\baseline\projects\baseline.3mf"),
        help="Input 3MF project (copied into --out; never modified).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Scratch output directory (all outputs and private Studio --datadir stay here).",
    )
    parser.add_argument(
        "--expected-sha256",
        default=DEFAULT_EXPECTED_SHA256,
        help="Expected SHA-256 of --input (pass empty string to skip verification).",
    )
    parser.add_argument(
        "--studio-bin",
        default=None,
        help="Path to Bambu Studio binary (default: WORKBENCH_STUDIO_BIN env var).",
    )
    parser.add_argument(
        "--profiles-dir",
        type=Path,
        default=None,
        help="Path to BBL profiles directory (default: WORKBENCH_STUDIO_PROFILES env var).",
    )
    args = parser.parse_args(argv)

    expected = args.expected_sha256 or None
    summary = qualify(
        input_path=args.input,
        out_dir=args.out,
        expected_sha256=expected,
        binary=args.studio_bin,
        profiles_dir=args.profiles_dir,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
