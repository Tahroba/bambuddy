"""Service layer for the Workbench Studio endpoints.

Composes the ported harness modules. Path policy: inputs must sit under one of the
WORKBENCH_STORAGE_ROOTS (os.pathsep-separated; default <DATA_DIR>/workbench), and every
output is written to a fresh job directory under <DATA_DIR>/workbench/studio-jobs. Sources are
never modified. Only a locally installed Bambu Studio is invoked; nothing is sent to a printer.
"""

import os
import shutil
import uuid
from pathlib import Path

from backend.app.core.config import settings as app_settings

from . import remap, settings_writer, studio, studio_cli
from .hashing import sha256_file


class PathPolicyError(Exception):
    pass


def workbench_dir() -> Path:
    return Path(app_settings.base_dir) / "workbench"


def prepared_dir() -> Path:
    return Path(app_settings.base_dir) / "workbench-prepared"


def storage_roots() -> list[Path]:
    env = os.environ.get("WORKBENCH_STORAGE_ROOTS")
    roots = [Path(p) for p in env.split(os.pathsep) if p] if env else [workbench_dir()]
    return [r.resolve() for r in roots]


def checked_input(path: str) -> Path:
    p = Path(path).resolve()
    if p.is_relative_to(prepared_dir().resolve()):
        raise PathPolicyError("prepared projects must be accessed by project ID")
    if not any(p == r or r in p.parents for r in storage_roots()):
        raise PathPolicyError("path is outside the configured Workbench storage roots")
    if not p.is_file():
        raise PathPolicyError("file not found")
    return p


def new_job_dir(kind: str) -> Path:
    d = workbench_dir() / "studio-jobs" / f"{kind}-{uuid.uuid4().hex[:12]}"
    d.mkdir(parents=True)
    return d


def discover() -> dict:
    return studio.discover()


def write_settings(source: str, set_keys: dict, filament: dict, reopen: bool) -> dict:
    """Port of the harness `settings-write` tool: edit named keys in a copy, optionally reopen in Studio."""
    src = checked_input(source)
    src_hash = sha256_file(src)
    job = new_job_dir("settings")
    dest = job / f"{src.stem}.candidate.3mf"
    changed = settings_writer.write_edits(src, dest, set_keys, {int(k): v for k, v in filament.items()})
    after = studio_cli.read_project_settings(dest)
    before = studio_cli.read_project_settings(src)
    edited_keys = set(set_keys) | {k for kv in filament.values() for k in kv}
    unrelated = sorted(k for k in set(before) | set(after) if k not in edited_keys and before.get(k) != after.get(k))
    out = {"job_dir": str(job), "candidate_path": str(dest), "candidate_sha256": sha256_file(dest),
           "changed": changed, "unrelated_diff": unrelated, "source_sha256": src_hash,
           "source_unchanged": sha256_file(src) == src_hash, "reopen": None}
    if reopen:
        rdir = job / "reopen"
        # Same reopen call and exact tracked-settings equality as the harness settings-write tool.
        run = studio_cli._run(["--arrange", "0", "--orient", "0", "--export-3mf", "reopened.3mf", str(dest)], rdir)
        reopened = rdir / "reopened.3mf"
        ok = run["exit_code"] == 0 and run["result"].get("return_code") == 0 and reopened.is_file()
        want = studio_cli.tracked(dest)
        got = studio_cli.tracked(reopened) if ok else {}
        changed_on_reopen = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k)) if ok else None
        out["reopen"] = {"ok": bool(ok and not changed_on_reopen), "exit_code": run["exit_code"],
                         "error": run["result"].get("error_string"), "changed_on_reopen": changed_on_reopen}
    out["ok"] = not unrelated and out["source_unchanged"] and (out["reopen"] is None or out["reopen"]["ok"])
    return out


def slice_project(project: str) -> dict:
    """Port of the harness saved-project slice: slice a COPY with local Studio, return estimates."""
    src = checked_input(project)
    job = new_job_dir("slice")
    work = job / src.name
    shutil.copy2(src, work)
    run = studio_cli.slice_project(work, f"{src.stem}.gcode.3mf", job / "out")
    # Lane A addition: name the known saved-project nozzle-state faults (e.g. the H2C
    # "No valid nozzle found" cause) so a failed slice says why and points at /remap.
    nozzle_problems = remap.nozzle_state_problems(studio_cli.read_project_settings(src))
    return {"job_dir": str(job), "ok": run["ok"], "exit_code": run["exit_code"], "nozzle_problems": nozzle_problems,
            "error": run["result"].get("error_string"), "output_path": run["output"],
            "output_sha256": sha256_file(run["output"]) if run["output"] else None,
            "estimates": run["estimates"], "log_tail": run["log_tail"][-800:]}


def check_result(candidate: str, slice_output: str | None, slice_ok: bool, estimates: dict | None) -> dict:
    """Port of the harness result checks.

    - a successful slice must carry the candidate's tracked settings (equality gate);
    - a failed slice must expose no estimates and no output (nothing promoted).
    """
    cand = checked_input(candidate)
    if not slice_ok:
        clean = not estimates and not slice_output
        return {"ok": clean, "kind": "failed_slice", "no_estimates": not estimates, "no_output": not slice_output}
    out = checked_input(slice_output) if slice_output else None
    if out is None:
        return {"ok": False, "kind": "slice", "error": "slice_ok but no output"}
    cmp = studio_cli.compare(studio_cli.tracked(cand), out)
    est = studio_cli.read_estimates(out)
    return {"ok": cmp["ok"] and est["prediction_s"] > 0, "kind": "slice", "settings_match": cmp["ok"],
            "mismatches": cmp["mismatches"], "missing": cmp["missing"], "estimates": est}


def remap_project(project: str, printer: str, machine: str | None, process: str | None,
                  filaments: list[str] | None, verify_slice: bool) -> dict:
    """Lane A: switch a COPY of a saved project to another printer's profiles and save a checked project."""
    src = checked_input(project)
    job = new_job_dir("remap")
    out = remap.remap_project(src, job, printer=printer, machine=machine, process=process,
                              filaments=filaments, verify_slice=verify_slice)
    return {"job_dir": str(job), **out}
