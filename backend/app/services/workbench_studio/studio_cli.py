"""Bambu Studio CLI adapter (Studio stories 1-4) for a locally installed build.

Everything runs on copies in a scratch/output directory with a private --datadir, so the
user's global Studio profiles are never read for writing or changed. Never talks to a printer.

Qualified on Linux with Bambu Studio 2.9.2.65 (headless, no display):
  export : --load-settings "machine;process" --load-filaments "f1;f2" --export-3mf OUT --outputdir DIR INPUT
  slice  : --slice 0 --export-3mf OUT.gcode.3mf --outputdir DIR PROJECT.3mf
H2C note: the CLI needs extruder_nozzle_count per extruder (["1","1"]) or it fails with
"No valid nozzle found"; this adapter sets it in the flattened machine copy only.
"""

import json
import os
import re
import subprocess
import zipfile
from pathlib import Path

from . import presets
from .hashing import sha256_file

TRACKED_KEYS = [
    "printer_model", "printer_settings_id", "nozzle_diameter", "curr_bed_type", "print_settings_id",
    "filament_settings_id", "filament_colour", "nozzle_temperature", "nozzle_temperature_initial_layer",
    "filament_flow_ratio", "layer_height", "wall_loops", "sparse_infill_density", "enable_support",
    "hot_plate_temp", "textured_plate_temp", "cool_plate_temp", "eng_plate_temp",
]


class StudioError(Exception):
    pass


def default_binary():
    return os.environ.get("WORKBENCH_STUDIO_BIN", "/home/box/apps/slicers/bin/bambu-studio")


def vendor_dir(binary=None):
    env = os.environ.get("WORKBENCH_STUDIO_PROFILES")
    if env:
        return Path(env)
    text = Path(binary or default_binary()).read_text(errors="ignore")
    m = re.search(r"DIR=(\S+)", text)
    root = Path(m.group(1)) if m else Path(binary).parent
    return root / "resources" / "profiles" / "BBL"


def stage_presets(work: Path, machine, process, filaments, overrides=None, binary=None) -> dict:
    """Flatten system presets into work/presets and apply explicit overrides to the copies."""
    overrides = overrides or {}
    vdir = vendor_dir(binary)
    pdir = Path(work) / "presets"
    pdir.mkdir(parents=True, exist_ok=True)
    m = presets.resolve(vdir, machine)
    if m.get("printer_model") == "Bambu Lab H2C" and len(m.get("nozzle_diameter", [])) == 2:
        m["extruder_nozzle_count"] = ["1", "1"]
    m.update(overrides.get("machine", {}))
    p = presets.resolve(vdir, process)
    p.update(overrides.get("process", {}))
    out = {"machine": pdir / "machine.json", "process": pdir / "process.json", "filaments": []}
    out["machine"].write_text(json.dumps(m, indent=1))
    out["process"].write_text(json.dumps(p, indent=1))
    for i, f in enumerate(filaments):
        fd = presets.resolve(vdir, f)
        fd.update((overrides.get("filaments") or {}).get(i, {}))
        fp = pdir / f"filament-{i + 1}.json"
        fp.write_text(json.dumps(fd, indent=1))
        out["filaments"].append(fp)
    return out


def _run(args, outdir: Path, binary=None, timeout=900):
    outdir.mkdir(parents=True, exist_ok=True)
    datadir = outdir / ".studio-datadir"
    datadir.mkdir(exist_ok=True)
    cmd = [binary or default_binary(), "--datadir", str(datadir), *args, "--outputdir", str(outdir)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    result_path = outdir / "result.json"
    result = json.loads(result_path.read_text()) if result_path.is_file() else {}
    return {"cmd": cmd, "exit_code": proc.returncode, "result": result,
            "log_tail": (proc.stdout + proc.stderr)[-2000:]}


def export_project(inputs, staged, out_name, outdir, arrange=True, binary=None):
    args = ["--load-settings", f"{staged['machine']};{staged['process']}",
            "--load-filaments", ";".join(str(f) for f in staged["filaments"]),
            "--arrange", "1" if arrange else "0", "--orient", "0", "--export-3mf", out_name]
    run = _run(args + [str(i) for i in inputs], Path(outdir), binary)
    out = Path(outdir) / out_name
    run["ok"] = run["exit_code"] == 0 and run["result"].get("return_code") == 0 and out.is_file()
    run["output"] = str(out) if out.is_file() else None
    return run


def slice_project(project, out_name, outdir, binary=None, *, read_metadata=True):
    run = _run(["--slice", "0", "--export-3mf", out_name, str(project)], Path(outdir), binary)
    out = Path(outdir) / out_name
    run["ok"] = run["exit_code"] == 0 and run["result"].get("return_code") == 0 and out.is_file()
    run["output"] = str(out) if run["ok"] else None
    run["estimates"] = read_estimates(out) if run["ok"] and read_metadata else {}
    return run


def read_project_settings(path) -> dict:
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read("Metadata/project_settings.config"))


def read_estimates(path) -> dict:
    with zipfile.ZipFile(path) as z:
        xml = z.read("Metadata/slice_info.config").decode()
    get = lambda k: (re.search(rf'key="{k}" value="([^"]*)"', xml) or [None, None])[1]  # noqa: E731
    fil = re.findall(r'<filament id="(\d+)"[^>]*used_g="([^"]*)"', xml)
    return {"prediction_s": float(get("prediction") or 0), "weight_g": float(get("weight") or 0),
            "client_version": (re.search(r'X-BBL-Client-Version" value="([^"]*)"', xml) or [None, None])[1],
            "filament_used_g": {i: float(g) for i, g in fil}}


def compare(expected: dict, project) -> dict:
    """Compare intended effective values with what Studio wrote. Every mismatch is reported by name."""
    actual = read_project_settings(project)
    mismatches, missing = [], []
    for k, v in expected.items():
        if k not in actual:
            missing.append(k)
        elif _norm(actual[k]) != _norm(v):
            mismatches.append({"key": k, "expected": v, "actual": actual[k]})
    return {"ok": not mismatches and not missing, "mismatches": mismatches, "missing": missing,
            "project_sha256": sha256_file(project)}


def _norm(v):
    if isinstance(v, list):
        return [_norm(x) for x in v]
    s = str(v)
    try:
        return float(s.rstrip("%"))
    except ValueError:
        return s


def tracked(project) -> dict:
    s = read_project_settings(project)
    return {k: s[k] for k in TRACKED_KEYS if k in s}


def build_and_slice(inputs, staged, out_name, outdir, binary=None):
    """H2C route: export+slice in ONE invocation from source geometry and staged presets.

    On 2.9.2.65/Linux, re-slicing a saved H2C project 3MF via the CLI fails with
    "No valid nozzle found" (tried: plain, machine reload, --estimate-mode, full preset reload).
    """
    args = ["--load-settings", f"{staged['machine']};{staged['process']}",
            "--load-filaments", ";".join(str(f) for f in staged["filaments"]),
            "--arrange", "1", "--orient", "0", "--slice", "0", "--export-3mf", out_name]
    run = _run(args + [str(i) for i in inputs], Path(outdir), binary)
    out = Path(outdir) / out_name
    run["ok"] = run["exit_code"] == 0 and run["result"].get("return_code") == 0 and out.is_file()
    run["output"] = str(out) if run["ok"] else None
    run["estimates"] = read_estimates(out) if run["ok"] else {}
    return run
