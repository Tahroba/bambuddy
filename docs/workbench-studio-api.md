# Print Workbench: Studio API contract (phase 2, lane A backend)

Status: draft for the UI lane (lane B, Codex on the PC). Branch `cap/phase2-backend`, based on
`grok-build/bambuddy-workbench-port` (Bambuddy v1.3.2 `b7d894b5` + Goblin's port `09ecf2b5`).
Job: Tahroba/ai-coordination#156.

All routes sit under Bambuddy's API prefix: **`/api/v1/workbench/studio`**.

## Ground rules the UI can rely on

- Every call runs the **locally installed Bambu Studio** on **copies**. Source projects are never
  modified; responses report `source_unchanged` / hashes where relevant.
- Nothing here talks to a printer. There is no "send to printer" route.
- Paths are **server-side absolute paths**. Inputs must sit under one of the storage roots
  (`WORKBENCH_STORAGE_ROOTS`, `:`-separated; default `<DATA_DIR>/workbench`). Outputs go to a new
  job folder under `<DATA_DIR>/workbench/studio-jobs/<kind>-<12 hex>/`, which is itself inside the
  default root, so an output path can be passed straight into the next call.
- Calls are synchronous and slow: a real multicolour project takes 30-90 s per Studio run, and
  `/remap` runs Studio twice. Use a long client timeout (at least 15 minutes) and show progress.
- Auth: same as the rest of Bambuddy. When auth is on, `GET /status` and `POST /check` need
  `library:read`; `POST /settings`, `/slice`, `/remap` need `library:upload`.
- Errors: `400 {"detail": "<message>"}` for policy/input problems (path outside the roots, file
  missing, unknown settings key, no matching preset). `422` is FastAPI's standard validation
  error for a malformed body. A Studio failure is **not** an HTTP error: it is `200` with
  `"ok": false` and the Studio message in `error`.
- Responses are JSON objects; every job response has `ok: bool`. Extra fields may be added later;
  the UI should ignore fields it does not know.

## Guided upload, slice, and download

Use these endpoints for the guided workflow. Requests and responses use opaque project and result IDs.
The original filename is presentation metadata and does not affect where the server stores files.

- `POST /prepare` takes multipart field `file`, an unsliced Bambu Studio project `.3mf` with embedded
  printer model and preset. It returns `project_id`, `source_name`, `printer_model`, `printer_preset`,
  and `source_sha256`. The file limit is 128 MiB. Unpacked ZIP entries and project metadata have
  separate bounds. A malformed project returns `400` and an oversized upload returns `413`.
- `POST /prepared/{project_id}/slice` takes no body. It slices a private copy and verifies that the
  upload hash is unchanged, every tracked setting in the upload exists with the same value in the
  output, and Studio produced a valid time estimate. It returns `ok`, `slice_ok`, `settings_match`,
  `source_unchanged`, `result_id`, `output_name`, `estimates`, `missing`, `mismatches`, `error`, and
  `nozzle_problems`. Before successful verification, `result_id`, `output_name`, and `estimates`
  are null. A full Studio job limit returns `429` so the client can retry later.
- `GET /prepared/{project_id}/results/{result_id}` downloads the verified `.gcode.3mf` as an
  attachment. An absent result or a project owned by another caller returns `404`.

With auth off, the request must come from a loopback peer with a loopback Host. Use the local
frontend at the same origin. With auth on, prepare and slice require both `library:read` and
`library:upload` and downloads require `library:read`. All three endpoints are scoped to the
owning user. The server stores prepared projects and verified downloads under
`<DATA_DIR>/workbench-prepared`. The older path-based Studio endpoints cannot read this directory.

## GET /status

Find Bambu Studio and report its version (runs `--help` only).

Response `200`:

```json
{
  "found": true,
  "path": "/home/box/apps/slicers/bin/bambu-studio",
  "resolved": "/home/box/apps/slicers/bin/bambu-studio",
  "version": "2.9.2.65",
  "binary_sha256": "4c00…",
  "error": null
}
```

`found: false` (with `error`) when no Studio is installed; set `WORKBENCH_STUDIO_BIN` on the server.

## POST /settings

Write only the named project settings into a copy of a saved project, then (by default) reopen the
copy in Studio and fail if any tracked value moved.

Request:

```json
{
  "source_path": "/abs/path/project.3mf",
  "set_keys": {"wall_loops": "3", "layer_height": "0.16"},
  "filament": {"0": {"nozzle_temperature": "225"}},
  "reopen": true
}
```

- `set_keys`: scalar keys only (strings). Unknown or list-valued keys are a `400`.
- `filament`: per-filament edits by **0-based** filament index; every nozzle variant of that
  filament gets the value.

Response `200`:

```json
{
  "ok": true,
  "job_dir": "…/studio-jobs/settings-…",
  "candidate_path": "…/project.candidate.3mf",
  "candidate_sha256": "…",
  "changed": ["wall_loops", "nozzle_temperature[filament 0]"],
  "unrelated_diff": [],
  "source_sha256": "…",
  "source_unchanged": true,
  "reopen": {"ok": true, "exit_code": 0, "error": "Success.", "changed_on_reopen": []}
}
```

`ok` is false if anything other than the named keys changed, the source changed, or the reopen
check failed. `reopen` is `null` when `reopen: false`.

## POST /slice

Slice a copy of a saved project (all plates).

Request: `{"project_path": "/abs/path/project.3mf"}`

Response `200`:

```json
{
  "ok": true,
  "job_dir": "…/studio-jobs/slice-…",
  "exit_code": 0,
  "error": "Success.",
  "output_path": "…/out/project.gcode.3mf",
  "output_sha256": "…",
  "estimates": {"prediction_s": 85830.0, "weight_g": 551.66, "client_version": "02.09.02.65",
                "filament_used_g": {"1": 80.1, "2": 60.2}},
  "nozzle_problems": [],
  "log_tail": "…last ~800 chars of Studio output…"
}
```

On failure: `ok: false`, `output_path: null`, `output_sha256: null`, `estimates: {}`, Studio's
message in `error`. **New in lane A:** `nozzle_problems` lists known saved-project nozzle-state
faults in the *input* (for example `"extruder_nozzle_stats is present but empty …"`). When it is
non-empty the UI should offer **Remap / repair** (`POST /remap`) instead of a plain retry.

## POST /check

Check a slice result against the candidate it came from.

Request (successful slice):

```json
{"candidate_path": "/abs/candidate.3mf", "slice_ok": true, "slice_output_path": "/abs/out.gcode.3mf"}
```

Response:

```json
{"ok": true, "kind": "slice", "settings_match": true, "mismatches": [], "missing": [],
 "estimates": {"prediction_s": 85830.0, "weight_g": 551.66, "client_version": "02.09.02.65",
               "filament_used_g": {"1": 80.1}}}
```

`mismatches` items: `{"key": "layer_height", "expected": "0.16", "actual": "0.2"}`. The tracked keys
are the phase-1 `TRACKED_KEYS` (printer, nozzle, bed, process and filament ids, temperatures, layer
height, walls, infill, supports, plate temperatures).

Request (failed slice, to prove nothing leaked):

```json
{"candidate_path": "/abs/candidate.3mf", "slice_ok": false, "estimates": {}, "slice_output_path": null}
```

Response: `{"ok": true, "kind": "failed_slice", "no_estimates": true, "no_output": true}`. `ok` is
false if a failed slice still carries estimates or an output path.

## POST /remap (lane A, new)

Switch a copy of a saved project to another printer's system profiles (default **H2C**), write
that printer's nozzle layout, save it with Studio, and check the saved file by re-slicing it.

Request:

```json
{
  "project_path": "/abs/path/project.3mf",
  "printer": "Bambu Lab H2C",
  "machine": null,
  "process": null,
  "filaments": null,
  "verify_slice": true
}
```

- `machine` default: `"<printer> <source nozzle diameter> nozzle"`, e.g. `Bambu Lab H2C 0.4 nozzle`.
- `process` default: the source process's base name on the new printer, e.g.
  `0.20mm Standard @BBL H3C` → `0.20mm Standard @BBL H2C`.
- `filaments` default: one per project filament, by base name of the filament (or of its system
  parent for user presets), e.g. `Support - Bambu PETG` (parent `Bambu PETG HF @BBL H3C`) →
  `Bambu PETG HF @BBL H2C`. If any slot has no match the call is a `400` asking for an explicit
  `filaments` list (same length as the project's filaments).
- The project's own edits are kept the way Studio's process switch keeps them: the keys listed in
  `different_settings_to_system` (process slot and each filament slot).

Response `200`:

```json
{
  "ok": true,
  "job_dir": "…/studio-jobs/remap-…",
  "source_sha256": "32c1…",
  "source_unchanged": true,
  "chosen": {"machine": "Bambu Lab H2C 0.4 nozzle", "process": "0.20mm Standard @BBL H2C",
             "filaments": ["Bambu PLA Matte @BBL H2C", "…", "Bambu PETG HF @BBL H2C"]},
  "kept_process_keys": ["enable_support", "sparse_infill_density", "…"],
  "kept_filament_keys": {"7": ["nozzle_temperature_initial_layer", "…"]},
  "previous_nozzle_state": {"extruder_nozzle_stats": ["Standard#8"], "filament_map": ["1", "…"], "…": "…"},
  "target_nozzle_state": {"extruder_nozzle_stats": ["Standard#1", "Standard#6"],
                          "extruder_nozzle_stats_new": ["Standard#1", "Standard#6"],
                          "extruder_nozzle_count": ["1", "6"],
                          "extruder_nozzle_volume_type": ["Standard", "…7 entries"],
                          "nozzle_volume_type": ["Standard", "Standard"],
                          "filament_map": ["1", "…"], "filament_nozzle_map": ["0", "…"],
                          "filament_volume_map": ["0", "…"]},
  "exit_code": 0,
  "error": "Success.",
  "log_tail": "",
  "project_path": "…/remap/project.h2c.3mf",
  "project_sha256": "…",
  "nozzle_problems": [],
  "settings_check": {"ok": true, "mismatches": [], "missing": []},
  "nozzle_state": {"extruder_nozzle_stats": ["Standard#1", "Standard#6"], "…": "…",
                   "extruder_max_nozzle_count": ["1", "6"]},
  "reslice": {"ok": true, "exit_code": 0, "error": "Success.", "no_valid_nozzle_error": false,
              "output_path": "…/reslice/project.h2c.gcode.3mf",
              "estimates": {"prediction_s": 191913.0, "weight_g": 920.43, "…": "…"}}
}
```

`ok` is true only if Studio saved the project, the saved project's nozzle state has no problems,
the chosen presets and kept edits are what Studio wrote (`settings_check`), the saved project
re-slices without error (unless `verify_slice: false`, then `reslice` is `null`), and the source is
unchanged. On a Studio failure `project_path` and the check fields are `null`.

`project_path` is the **checked project** to hand to `/settings`, `/slice` and `/check` next.

## Suggested UI flow

1. `GET /status` on load; block Studio actions if `found` is false.
2. Pick a project → optional `POST /remap` (printer picker; default H2C) → show `chosen`, kept
   edits and the re-slice estimates.
3. Optional edits → `POST /settings` on the remapped (or original) project.
4. `POST /slice` on the candidate → `POST /check` with the result → show estimates and any
   `mismatches`. If a slice fails with `nozzle_problems`, offer step 2.
