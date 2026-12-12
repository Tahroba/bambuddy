"""Remap a saved project to another Bambu printer (H2C first) and save a checked project.

Lane A of Print Workbench phase 2. Builds on the ported harness modules (presets, studio_cli,
settings_writer) and only ever runs the locally installed Bambu Studio on copies. Never talks
to a printer.

Why not Studio's built-in CLI machine switch alone: on the stock Linux 2.9.2.65 install the
switch path (--switch-process / implicit default-process load) reads
resources/profiles/BBL/{machine,process,filament}_full/, which the shipped AppImage does not
contain ("can not find setting file ... process_full/..."). So this module does the preset
side itself (flatten the target system presets, keep the project's own edits the same way
Studio's switch_process does: the keys listed in different_settings_to_system) and lets Studio
do the rest in one --load-settings/--load-filaments export.

"No valid nozzle found" (phase-1 bug): a saved H2C project whose
Metadata/project_settings.config carries `extruder_nozzle_stats: []` fails every CLI re-slice.
Studio (BambuStudio.cpp, "extruder_nozzle_stat" block) only rebuilds the nozzle stats when the
key is ABSENT or the machine switched; a present-but-empty list is trusted, giving zero nozzles,
and ToolOrdering/FilamentGroup then throw. The CLI export (no slice) of a
project switched to H2C itself writes that empty list, so the phase-1 build route produced
unsliceable saves. The remap therefore writes the target printer's own default nozzle state into
the working copy before the export (what Studio's machine-switch rebuild computes: per extruder
`<volume type>#<max nozzle count>`), Studio carries it through, and the saved project is gated by
`nozzle_state_problems()` plus a plain re-slice of the saved file.
`nozzle_state_problems()` is the check used to gate the saved project.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from . import presets, studio_cli
from .hashing import sha256_file
from .settings_writer import CFG

# Project-level nozzle/extruder state that belongs to the printer, not the model. Removed from the
# working copy so stale values from the old printer (or the empty list from the phase-1 build
# route) cannot survive the remap.
NOZZLE_STATE_KEYS = [
    "extruder_nozzle_stats",
    "extruder_nozzle_stats_new",
    "extruder_nozzle_count",
    "extruder_nozzle_volume_type",
    "nozzle_volume_type",
    "filament_map",
    "filament_nozzle_map",
    "filament_volume_map",
]


class RemapError(Exception):
    pass


def _base(name: str) -> str:
    return name.split(" @", 1)[0].strip()


def machine_preset_name(printer: str, variant: str) -> str:
    return f"{printer} {variant} nozzle"


def nozzle_defaults(machine: dict) -> dict:
    """The per-slot nozzle layout Studio writes after a machine switch, from the machine preset.

    Mirrors ExtruderNozzleStat::on_printer_model_change_cli + the per-slot sync: each extruder gets
    its default volume type with its maximum nozzle count.
    """
    max_counts = [int(x) for x in machine.get("extruder_max_nozzle_count") or []]
    if not max_counts:
        n = len(machine.get("nozzle_diameter") or ["0.4"])
        max_counts = [1] * n
    vtypes = list(machine.get("default_nozzle_volume_type") or [])
    vtypes = [vtypes[i] if i < len(vtypes) else (vtypes[-1] if vtypes else "Standard") for i in range(len(max_counts))]
    per_slot = [vtypes[e] for e, c in enumerate(max_counts) for _ in range(c)]
    stats = [f"{vtypes[e]}#{c}" for e, c in enumerate(max_counts)]
    return {
        "extruder_nozzle_count": [str(c) for c in max_counts],
        "extruder_nozzle_volume_type": per_slot,
        "nozzle_volume_type": vtypes,
        "extruder_nozzle_stats": stats,
    }


def nozzle_state_problems(settings: dict) -> list[str]:
    """Reasons a saved multi-nozzle project would fail CLI re-slicing. Empty list == looks sound."""
    problems = []
    max_counts = settings.get("extruder_max_nozzle_count") or []
    for key in ("extruder_nozzle_stats", "extruder_nozzle_stats_new"):
        if key in settings and not settings[key]:
            problems.append(f"{key} is present but empty (Studio trusts it and finds no nozzle)")
    stats = settings.get("extruder_nozzle_stats_new") or settings.get("extruder_nozzle_stats")
    if stats and max_counts and len(stats) != len(max_counts):
        problems.append(f"extruder_nozzle_stats has {len(stats)} extruders, printer has {len(max_counts)}")
    if stats:
        for e, s in enumerate(stats):
            counts = [int(m) for m in re.findall(r"#(\d+)", s)]
            if not counts or sum(counts) <= 0:
                problems.append(f"extruder {e + 1} has no nozzles in extruder_nozzle_stats ({s!r})")
    n_fil = len(settings.get("filament_settings_id") or [])
    fmap = settings.get("filament_map")
    if fmap is not None and n_fil and len(fmap) != n_fil:
        problems.append(f"filament_map has {len(fmap)} entries for {n_fil} filaments")
    return problems


def target_nozzle_state(layout: dict, n_fil: int) -> dict:
    """Full nozzle state for the saved project, shaped like a Studio-saved H2C project.

    Filament routing starts at the defaults Studio writes for a fresh project (extruder 1, first
    nozzle, standard flow); with filament_map_mode "Auto For Flush" Studio re-groups at slice time.
    """
    return {
        "extruder_nozzle_stats": list(layout["extruder_nozzle_stats"]),
        "extruder_nozzle_stats_new": list(layout["extruder_nozzle_stats"]),
        "extruder_nozzle_count": list(layout["extruder_nozzle_count"]),
        "extruder_nozzle_volume_type": list(layout["extruder_nozzle_volume_type"]),
        "nozzle_volume_type": list(layout["nozzle_volume_type"]),
        "filament_map": ["1"] * n_fil,
        "filament_nozzle_map": ["0"] * n_fil,
        "filament_volume_map": ["0"] * n_fil,
    }


def write_nozzle_state(src: Path, dest: Path, state: dict) -> dict:
    """Copy src to dest replacing only the nozzle-state keys; every other archive entry byte for byte.

    Returns {key: previous value} for the report.
    """
    previous = {}
    with zipfile.ZipFile(src) as zin:
        settings = json.loads(zin.read(CFG).decode("utf-8"))
        for k in NOZZLE_STATE_KEYS:
            previous[k] = settings.get(k)
            settings[k] = state[k]
        blob = (json.dumps(settings, indent=4, ensure_ascii=False).replace("\n", "\r\n") + "\r\n").encode("utf-8")
        with zipfile.ZipFile(dest, "w") as zout:
            for info in zin.infolist():
                data = blob if info.filename == CFG else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
    return previous


def _per_filament_value(values, index: int, n_fil: int):
    if not isinstance(values, list):
        return values
    if not values:
        return None
    per = max(1, len(values) // max(1, n_fil))
    pos = index * per
    return values[pos] if pos < len(values) else values[-1]


def _apply_kept(target: dict, key: str, value) -> None:
    cur = target.get(key)
    if isinstance(cur, list):
        target[key] = [str(value)] * max(1, len(cur))
    elif isinstance(value, list):
        target[key] = [str(v) for v in value]
    else:
        target[key] = str(value)


def plan(
    source_settings: dict,
    vdir: Path,
    printer: str = "Bambu Lab H2C",
    machine: str | None = None,
    process: str | None = None,
    filaments: list[str] | None = None,
) -> dict:
    """Pick the target system presets and the project edits to keep. Pure: reads profiles only."""
    idx = presets._index(Path(vdir))
    variant = str(source_settings.get("printer_variant") or (source_settings.get("nozzle_diameter") or ["0.4"])[0])
    machine = machine or machine_preset_name(printer, variant)
    if machine not in idx:
        raise RemapError(f"machine preset {machine!r} not found")

    inherits = list(source_settings.get("inherits_group") or [])
    diffs = list(source_settings.get("different_settings_to_system") or [])
    src_fils = list(source_settings.get("filament_settings_id") or [])
    n_fil = len(src_fils)
    tag = printer.replace("Bambu Lab ", "")

    if not process:
        src_proc = (inherits[0] if inherits and inherits[0] else None) or source_settings.get("print_settings_id") or ""
        cands = [f"{_base(src_proc)} @BBL {tag}", f"{_base(src_proc)} @BBL {tag} {variant} nozzle"]
        process = next((c for c in cands if c in idx), None)
        if not process:
            raise RemapError(f"no {tag} process matches {src_proc!r}; pass `process` explicitly")
    if process not in idx:
        raise RemapError(f"process preset {process!r} not found")

    if filaments is None:
        filaments = []
        for i, name in enumerate(src_fils):
            parent = inherits[i + 1] if len(inherits) > i + 1 and inherits[i + 1] else name
            cands = [f"{_base(parent)} @BBL {tag}", f"{_base(parent)} @BBL {tag} {variant} nozzle"]
            hit = next((c for c in cands if c in idx), None)
            if not hit:
                raise RemapError(f"no {tag} filament preset for slot {i + 1} ({name!r}); pass `filaments` explicitly")
            filaments.append(hit)
    if len(filaments) != n_fil:
        raise RemapError(f"got {len(filaments)} filament presets for {n_fil} project filaments")
    for f in filaments:
        if f not in idx:
            raise RemapError(f"filament preset {f!r} not found")

    def keys(i):
        return [k for k in (diffs[i] if i < len(diffs) else "").split(";") if k]

    keep_process = {k: source_settings[k] for k in keys(0) if k in source_settings}
    keep_filaments = {}
    for i in range(n_fil):
        kv = {}
        for k in keys(i + 1):
            if k in source_settings:
                v = _per_filament_value(source_settings[k], i, n_fil)
                if v is not None:
                    kv[k] = v
        if kv:
            keep_filaments[i] = kv
    return {
        "machine": machine,
        "process": process,
        "filaments": filaments,
        "keep_process": keep_process,
        "keep_filaments": keep_filaments,
    }


def stage(work: Path, vdir: Path, chosen: dict) -> dict:
    """Write flattened target presets with the kept edits and the target's nozzle layout."""
    pdir = Path(work) / "presets"
    pdir.mkdir(parents=True, exist_ok=True)
    m = presets.resolve(vdir, chosen["machine"])
    m["from"] = "system"
    layout = nozzle_defaults(m)
    for k in ("extruder_nozzle_count", "extruder_nozzle_volume_type", "nozzle_volume_type"):
        m[k] = layout[k]
    p = presets.resolve(vdir, chosen["process"])
    p["from"] = "system"
    for k, v in chosen["keep_process"].items():
        _apply_kept(p, k, v)
    out = {"machine": pdir / "machine.json", "process": pdir / "process.json", "filaments": [], "layout": layout}
    out["machine"].write_text(json.dumps(m, indent=1))
    out["process"].write_text(json.dumps(p, indent=1))
    for i, name in enumerate(chosen["filaments"]):
        f = presets.resolve(vdir, name)
        f["from"] = "system"
        for k, v in chosen["keep_filaments"].get(i, {}).items():
            _apply_kept(f, k, v)
        fp = pdir / f"filament-{i + 1}.json"
        fp.write_text(json.dumps(f, indent=1))
        out["filaments"].append(fp)
    return out


def remap_project(
    src: Path,
    job: Path,
    printer: str = "Bambu Lab H2C",
    machine: str | None = None,
    process: str | None = None,
    filaments: list[str] | None = None,
    verify_slice: bool = True,
    binary=None,
) -> dict:
    """Remap a COPY of `src` to `printer`, save it, and check it (nozzle state + optional re-slice)."""
    src, job = Path(src), Path(job)
    src_hash = sha256_file(src)
    source_settings = studio_cli.read_project_settings(src)
    vdir = studio_cli.vendor_dir(binary)
    chosen = plan(source_settings, vdir, printer, machine, process, filaments)

    work = job / "work"
    work.mkdir(parents=True, exist_ok=True)
    staged = stage(work, vdir, chosen)
    state = target_nozzle_state(staged["layout"], len(chosen["filaments"]))
    clean = work / f"{src.stem}.nozzle-reset.3mf"
    previous = write_nozzle_state(src, clean, state)

    out_name = f"{src.stem}.{printer.replace('Bambu Lab ', '').lower()}.3mf"
    run = studio_cli.export_project([clean], staged, out_name, job / "remap", arrange=False, binary=binary)
    result = {
        "source_sha256": src_hash,
        "chosen": {k: chosen[k] for k in ("machine", "process", "filaments")},
        "kept_process_keys": sorted(chosen["keep_process"]),
        "kept_filament_keys": {str(i + 1): sorted(kv) for i, kv in chosen["keep_filaments"].items()},
        "previous_nozzle_state": previous,
        "target_nozzle_state": state,
        "exit_code": run["exit_code"],
        "error": run["result"].get("error_string"),
        "log_tail": run["log_tail"][-800:],
        "project_path": None,
        "project_sha256": None,
        "nozzle_problems": None,
        "settings_check": None,
        "reslice": None,
    }
    if not run["ok"]:
        result["ok"] = False
        result["source_unchanged"] = sha256_file(src) == src_hash
        return result

    out = Path(run["output"])
    settings = studio_cli.read_project_settings(out)
    problems = nozzle_state_problems(settings)
    if settings.get("printer_model") != printer:
        problems.append(f"printer_model is {settings.get('printer_model')!r}, expected {printer!r}")
    expected = {
        "printer_settings_id": chosen["machine"],
        "print_settings_id": chosen["process"],
        "filament_settings_id": chosen["filaments"],
        **chosen["keep_process"],
        **{k: v for k, v in state.items() if k != "extruder_nozzle_stats_new"},
    }
    cmp = studio_cli.compare(expected, out)
    result.update(
        {
            "project_path": str(out),
            "project_sha256": sha256_file(out),
            "nozzle_problems": problems,
            "settings_check": {"ok": cmp["ok"], "mismatches": cmp["mismatches"], "missing": cmp["missing"]},
            "nozzle_state": {k: settings.get(k) for k in NOZZLE_STATE_KEYS + ["extruder_max_nozzle_count"]},
        }
    )
    ok = not problems and cmp["ok"]
    if verify_slice:
        # The phase-1 failure mode: plain re-slice of the SAVED project, exactly as /slice does it.
        rs = studio_cli.slice_project(out, f"{out.stem}.gcode.3mf", job / "reslice", binary)
        nozzle_err = "No valid nozzle found" in rs["log_tail"]
        result["reslice"] = {
            "ok": rs["ok"],
            "exit_code": rs["exit_code"],
            "error": rs["result"].get("error_string"),
            "no_valid_nozzle_error": nozzle_err,
            "output_path": rs["output"],
            "estimates": rs["estimates"],
        }
        ok = ok and rs["ok"] and not nozzle_err
    result["source_unchanged"] = sha256_file(src) == src_hash
    result["ok"] = bool(ok and result["source_unchanged"])
    return result
