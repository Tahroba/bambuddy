# Phase 2: Bambu Studio Project Save Qualification vs Custom Settings Writer

## Executive Summary & Conclusion

- **Does Bambu Studio's own CLI save route preserve project-local overrides?** **No.**
  - Bambu Studio CLI (`02.09.02.62` on Windows) rejects partial override JSON files passed to `--load-settings` (`return_code: -5`, `"The input preset file is invalid and can not be parsed."`).
  - Applying edits through Studio's CLI therefore requires passing complete flattened `machine.json;process.json` and `filament-*.json` presets (`--load-settings` + `--load-filaments`).
  - When Studio loads those complete presets onto an existing saved `.3mf`, **every key present in the system preset overwrites the project's existing value**:
    - On a copy of `baseline.3mf` with planted project-local overrides (`enable_support: "1"`, `nozzle_temperature_initial_layer[filament 0]: "230"`, `brim_type: "outer_only"`), Studio's CLI route silently reset `enable_support` back to `"0"` and `nozzle_temperature_initial_layer` back to `["220", "220", "220", "245", "245", "245"]` (only `brim_type` survived because `brim_type` is absent from `process.json`).
    - On the P1S end-to-end slicing control, those clobbered defaults (`enable_support: "0"`, `nozzle_temperature_initial_layer: ["220", "220"]`) were carried straight into the sliced `.gcode.3mf`.
- **Should the custom writer stay as the fallback or become primary?** **Make the custom writer (`settings_writer.write_edits`) + mandatory Studio reopen verification (`--arrange 0 --orient 0 --export-3mf`) the PRIMARY route for editing saved projects.**
  - On `baseline.3mf` (which has zero pre-existing overrides, `different_settings_to_system: ["", "", "", ""]`), `W` (custom writer) and `S` (Studio CLI save) produce **byte-for-byte identical** `Metadata/project_settings.config` (`sha256: 7a236cbc...`), and `W-reopen` is **byte-for-byte identical** to `S` (`sha256: 0df65ca1...`) with zero settings drift on reopen.
  - Unlike Studio's save, `W` leaves all 14 other archive entries (including `3D/3dmodel.model`, `3D/Objects/object_1.model`, `Metadata/model_settings.config`, and all plate/thumbnail PNGs) byte-for-byte untouched, and **preserves 100% of project-local overrides** (process and per-filament).
  - Reserve Studio's `--load-settings` / `--load-filaments` route (`studio_cli.export_project` / `studio_cli.build_and_slice`) for building *new* projects from raw geometry (STL/mesh -> 3MF, or the H2C single-invocation `build_and_slice` workaround), never for incremental edits on saved `.3mf` projects.

---

## Test Environment & Input

| Item | Value |
| --- | --- |
| Bambu Studio binary | `C:\Program Files\Bambu Studio\bambu-studio.exe` |
| Detected version | `2.9.2.62` (source: `windows-file-version`, binary SHA-256 `caf2e7511c339481de3af64eded5a55ceae80ea391a8db9610b179708d92a76d`) |
| Profiles directory | `C:\Program Files\Bambu Studio\resources\profiles\BBL` |
| Input fixture | `C:\Workbench\baseline\projects\baseline.3mf` (copied to scratch before use; original untouched) |
| Input SHA-256 | `488d415f33207c45f60249bd93db3f9c2c48837e45fb6426013e1bd24547e661` (verified) |
| Project machine / process | `Bambu Lab H2C` / `Bambu Lab H2C 0.4 nozzle` / `0.20mm Standard @BBL H2C` |
| Project filaments | `["Bambu PLA Basic @BBL H2C", "Bambu PETG HF @BBL H2C"]` (2 filaments, 3 nozzle variants each -> 6-element per-filament arrays) |
| Pre-existing local overrides in `baseline.3mf` | None (`different_settings_to_system: ["", "", "", ""]`) |
| Reproducer script | `scripts/workbench/qualify_save.py` (all outputs and private `--datadir` isolated under `--out`) |

### Edit Set Applied

| Scope | Key | Source Value | Intended Value |
| --- | --- | --- | --- |
| Process scalar | `layer_height` | `"0.2"` | `"0.16"` |
| Process scalar | `wall_loops` | `"2"` | `"3"` |
| Process scalar | `sparse_infill_density` | `"15%"` | `"25%"` |
| Filament 0 array | `nozzle_temperature` | `["220", "220", "220", "245", "245", "245"]` | `["225", "225", "225", "245", "245", "245"]` |

---

## Exact Command Lines Recorded

All Studio invocations used an isolated `--datadir` inside `--out` (`C:\Workbench\phase2\lane-c-scratch\qualify-save-final`) so `%APPDATA%\BambuStudio` was never touched and no GUI window was opened.

### Reproducer Invocation

```powershell
$env:WORKBENCH_STUDIO_BIN = "C:\Program Files\Bambu Studio\bambu-studio.exe"
$env:WORKBENCH_STUDIO_PROFILES = "C:\Program Files\Bambu Studio\resources\profiles\BBL"
C:\Workbench\bambuddy\.venv\Scripts\python.exe scripts\workbench\qualify_save.py `
    --input C:\Workbench\baseline\projects\baseline.3mf `
    --out C:\Workbench\phase2\lane-c-scratch\qualify-save-final
```

### Artifact Generation Commands

- **W (custom writer)**: `settings_writer.write_edits(source, W.3mf, set_keys={"layer_height": "0.16", "wall_loops": "3", "sparse_infill_density": "25%"}, filament={0: {"nozzle_temperature": "225"}})` -> `sha256: 986345a6b67b481273ecd46cddc44c25e5853970055928b0f49fb954ac7b84ea`
- **S0 (Studio unchanged reopen + save)**:
  ```text
  "C:\Program Files\Bambu Studio\bambu-studio.exe" --datadir <OUT>\S0\.studio-datadir --arrange 0 --orient 0 --export-3mf S0.3mf <OUT>\source\baseline.3mf --outputdir <OUT>\S0
  ```
  Exit `0`, `result.return_code = 0`, `sha256: d6df4fd01e0a9b531dda7492c0612083b0d9e7b639ed14dcacf6e8ae69989b50`
- **S (Studio save with edits via flattened machine/process/filament JSON copies)**:
  ```text
  "C:\Program Files\Bambu Studio\bambu-studio.exe" --datadir <OUT>\S\.studio-datadir --load-settings "<OUT>\S\presets\machine.json;<OUT>\S\presets\process.json" --load-filaments "<OUT>\S\presets\filament-1.json;<OUT>\S\presets\filament-2.json" --arrange 0 --orient 0 --export-3mf S.3mf <OUT>\source\baseline.3mf --outputdir <OUT>\S
  ```
  Exit `0`, `result.return_code = 0`, `sha256: 0df65ca173af507268917858995330022ccb99623820cf9c746b48f9f7e52654`
- **W-reopen (Studio reopen + export of W)**:
  ```text
  "C:\Program Files\Bambu Studio\bambu-studio.exe" --datadir <OUT>\W-reopen\.studio-datadir --arrange 0 --orient 0 --export-3mf W-reopen.3mf <OUT>\W\W.3mf --outputdir <OUT>\W-reopen
  ```
  Exit `0`, `result.return_code = 0`, `sha256: 0df65ca173af507268917858995330022ccb99623820cf9c746b48f9f7e52654` (byte-identical to `S.3mf`)
- **Partial JSON probe (Studio `--load-settings` with only edited keys)**:
  ```text
  "C:\Program Files\Bambu Studio\bambu-studio.exe" --datadir <OUT>\probe_partial\.studio-datadir --load-settings <OUT>\probe_partial\partial_override.json --arrange 0 --orient 0 --export-3mf S-partial.3mf <OUT>\source\baseline.3mf --outputdir <OUT>\probe_partial
  ```
  Exit `4294967291` (`-5`), `result.return_code = -5`, `error_string: "The input preset file is invalid and can not be parsed."`

---

## Pairwise Comparison Tables (`baseline.3mf`)

### 1. `Metadata/project_settings.config` Comparison (636 keys in every artifact)

| Pair | Keys Only in A / B | Intended Edits Applied | Unrelated Keys Changed | Per-Filament Arrays Changed |
| --- | --- | --- | --- | --- |
| `source vs W` | `0 / 0` | Yes (`4/4` exact) | `0` | `1` (`nozzle_temperature` filament 0 only: `220->225`, filament 1 kept `245`) |
| `source vs S0` | `0 / 0` | N/A (unchanged) | `0` | `0` |
| `source vs S` | `0 / 0` | Yes (`4/4` exact) | `0` | `1` (`nozzle_temperature` filament 0 only: `220->225`, filament 1 kept `245`) |
| `W vs S` | `0 / 0` | Identical | `0` | `0` (all 636 keys and `project_settings.config` bytes identical) |
| `W vs W-reopen` | `0 / 0` | Identical | `0` | `0` (all 636 keys and `project_settings.config` bytes identical) |

> **Important nuance:** `source vs S` has `0` unrelated key diffs on `baseline.3mf` *only* because `baseline.3mf` starts with zero project-local overrides (`different_settings_to_system: ["", "", "", ""]`). See the override-preservation probe below for what happens as soon as a saved project contains local overrides.

### 2. Archive Entry Comparison (15 entries in every artifact)

| Pair | Entries Only in A / B | Byte-Identical Entries | Changed Entries |
| --- | --- | --- | --- |
| `source vs W` | `0 / 0` | `14 / 15` | `Metadata/project_settings.config` |
| `source vs S0` | `0 / 0` | `14 / 15` | `3D/3dmodel.model` |
| `source vs S` | `0 / 0` | `13 / 15` | `3D/3dmodel.model`, `Metadata/project_settings.config` |
| `W vs S` | `0 / 0` | `14 / 15` | `3D/3dmodel.model` |
| `W vs W-reopen` | `0 / 0` | `14 / 15` | `3D/3dmodel.model` |

#### Per-Entry SHA-256 Matrix Across All 5 Artifacts

| Archive Entry | Size (bytes) | `source` SHA-256 (prefix) | `W` | `S0` | `S` | `W-reopen` |
| --- | --- | --- | --- | --- | --- | --- |
| `3D/3dmodel.model` | `1500` -> `1639` | `e8c674b6d0bc` | same | `d1bec9c2fdab` | `d1bec9c2fdab` | `d1bec9c2fdab` |
| `3D/Objects/object_1.model` | `1336` | `aba0c85996f4` | same | same | same | same |
| `3D/_rels/3dmodel.model.rels` | `272` | `fdca43987492` | same | same | same | same |
| `Metadata/project_settings.config` | `73449` -> `73450` | `16788d9362bd` | `7a236cbcfe21` | same | `7a236cbcfe21` | `7a236cbcfe21` |
| `Metadata/model_settings.config` | `1605` | `190196e3564a` | same | same | same | same |
| `Metadata/cut_information.xml` | `139` | `f3d74f9df0e6` | same | same | same | same |
| `Metadata/filament_sequence.json` | `72` | `b22b4b14fba3` | same | same | same | same |
| `Metadata/slice_info.config` | `205` | `58eb63549ce5` | same | same | same | same |
| `Metadata/plate_1.png` | `3071` | `08ce726218f5` | same | same | same | same |
| `Metadata/plate_1_small.png` | `1226` | `50a6ad915bac` | same | same | same | same |
| `Metadata/plate_no_light_1.png` | `2503` | `e1375e62fa41` | same | same | same | same |
| `Metadata/top_1.png` | `1175` | `9d7b80f42517` | same | same | same | same |
| `Metadata/pick_1.png` | `1176` | `b032e2be91e7` | same | same | same | same |
| `[Content_Types].xml` | `432` | `4acce1f577c7` | same | same | same | same |
| `_rels/.rels` | `673` | `eba9728f3f54` | same | same | same | same |

#### Studio Normalization Noise in `3D/3dmodel.model` (`source vs S0` / `S` / `W-reopen`)

Every Studio CLI `--export-3mf` run rewrites `3D/3dmodel.model` identically (`1500` -> `1639` bytes), adding two thumbnail metadata tags and folding the `(10, 10, 10)` component transform into the build item transform (preserving net world coordinates `(175.00001, 160.00001, 10)`):

```diff
--- source/3D/3dmodel.model
+++ S0/3D/3dmodel.model
@@ -14,15 +14,17 @@
  <metadata name="ProfileCover"></metadata>
  <metadata name="ProfileDescription"></metadata>
  <metadata name="ProfileTitle"></metadata>
+ <metadata name="Thumbnail_Middle">/Metadata/plate_1.png</metadata>
+ <metadata name="Thumbnail_Small">/Metadata/plate_1_small.png</metadata>
  <metadata name="Title"></metadata>
  <resources>
   <object id="2" p:UUID="00000001-61cb-4c03-9d28-80fed5dfa1dc" type="model">
    <components>
-    <component p:path="/3D/Objects/object_1.model" objectid="1" p:UUID="00010000-b206-40ff-9872-83e8017abed1" transform="1 0 0 0 1 0 0 0 1 10 10 10"/>
+    <component p:path="/3D/Objects/object_1.model" objectid="1" p:UUID="00010000-b206-40ff-9872-83e8017abed1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>
    </components>
   </object>
  </resources>
  <build p:UUID="2c7c17d8-22b5-4d84-8835-1976022ea369">
-  <item objectid="2" p:UUID="00000002-b1ec-4553-aec9-835e5b724bb4" transform="1 0 0 0 1 0 0 0 1 165.00001 150.00001 0" printable="1"/>
+  <item objectid="2" p:UUID="00000002-b1ec-4553-aec9-835e5b724bb4" transform="1 0 0 0 1 0 0 0 1 175.00001 160.00001 10" printable="1"/>
  </build>
 </model>
```

---

## Project-Local Override Preservation Probe (`baseline.3mf` copy)

Starting from a copy of `baseline.3mf` with three planted project-local overrides, applying the same 4-key edit set via Studio's `--load-settings` + `--load-filaments` vs the custom writer yields:

| Key (Planted Local Override) | Before Edit | After Studio Save (`S`) | After Custom Writer (`W`) | Preserved by Studio? | Preserved by Writer? |
| --- | --- | --- | --- | --- | --- |
| `enable_support` | `"1"` | **`"0"`** (reset to system preset) | `"1"` | **No** | **Yes** |
| `nozzle_temperature_initial_layer` (fil 0) | `["230","230","230","245","245","245"]` | **`["220","220","220","245","245","245"]`** (reset to system preset) | `["230","230","230","245","245","245"]` | **No** | **Yes** |
| `brim_type` | `"outer_only"` | `"outer_only"` (absent from `process.json`) | `"outer_only"` | Accidental (key not in preset) | **Yes** |

---

## Slicing Comparison (`W` vs `S`)

### 1. Saved H2C Project Slicing (`baseline.3mf` -> `W` and `S`)

Command pattern (adapter `studio_cli.slice_project` + plate 1 check):
```text
"C:\Program Files\Bambu Studio\bambu-studio.exe" --datadir <OUT>\slice_<X>\plate<P>\.studio-datadir --slice <P> --export-3mf <X>.plate<P>.gcode.3mf <OUT>\<X>\<X>.3mf --outputdir <OUT>\slice_<X>\plate<P>
```

| Target | `--slice` | `exit_code` | `result.return_code` | `result.json` Parsed Settings | Outcome |
| --- | --- | --- | --- | --- | --- |
| `W` (`W.3mf`) | `0` | `4294967196` (`-100`) | `-100` | `layer_height=0.16`, `wall_loops=3`, `sparse_infill_density=25.0` | Failed (`Failed slicing the model...`); `output=null`, `estimates={}` |
| `W` (`W.3mf`) | `1` | `4294967196` (`-100`) | `-100` | `layer_height=0.16`, `wall_loops=3`, `sparse_infill_density=25.0` | Failed (identical `-100`) |
| `S` (`S.3mf`) | `0` | `4294967196` (`-100`) | `-100` | `layer_height=0.16`, `wall_loops=3`, `sparse_infill_density=25.0` | Failed (identical `-100`); `output=null`, `estimates={}` |
| `S` (`S.3mf`) | `1` | `4294967196` (`-100`) | `-100` | `layer_height=0.16`, `wall_loops=3`, `sparse_infill_density=25.0` | Failed (identical `-100`) |
| `source` (unmodified `baseline.3mf`) | `0` | `4294967196` (`-100`) | `-100` | `layer_height=0.20`, `wall_loops=2`, `sparse_infill_density=15.0` | Failed (identical `-100`) |
| H2C `build_and_slice` (20mm STL + staged H2C presets) | `0` | `0` | `0` | `Success.` | **Succeeded**: `prediction_s=992.0`, `weight_g=5.02`, `filament_used_g={"1": 5.02}` |

**Finding:** Bambu Studio `2.9.2.62` on Windows reproduces the same **H2C saved-project CLI re-slicing defect** documented in `studio_cli.py` for Linux `2.9.2.65`. Even unmodified `baseline.3mf` fails `--slice 0` with `return_code: -100`, while `build_and_slice` from raw STL geometry with the same H2C presets succeeds. Both `W` and `S` behave identically and prove in `result.json` that Studio parsed the edited `layer_height` (`0.16`), `wall_loops` (`3`), and `sparse_infill_density` (`25.0`) identically.

### 2. Non-H2C Saved-Project Slicing Control (`Bambu Lab P1S 0.4 nozzle`, generated 20mm cube)

To verify end-to-end saved-project slicing and compare sliced estimates + tracked settings of `W` vs `S`, `qualify_save.py` generates a 20mm cube project for `Bambu Lab P1S 0.4 nozzle` (`0.20mm Standard @BBL X1C`, `Bambu PLA Basic @BBL X1C`), plants local overrides (`enable_support="1"`, filament 0 `nozzle_temperature_initial_layer="230"`), applies the same 4-key edit set via `W` and `S`, and slices both with `studio_cli.slice_project` (`--slice 0`):

| Metric / Tracked Key | `W` Sliced Output | `S` Sliced Output | Notes |
| --- | --- | --- | --- |
| Slice status | `ok: true` (exit `0`) | `ok: true` (exit `0`) | Both sliced cleanly via `--slice 0` |
| `prediction_s` | `1047.0` | `1047.0` | Identical (20mm cube has no overhangs needing support) |
| `weight_g` / `filament_used_g["1"]` | `5.03 g` / `5.03 g` | `5.03 g` / `5.03 g` | Identical |
| `tracked_compare` vs candidate | `ok: true` (`0` mismatches, `0` missing) | `ok: true` (`0` mismatches, `0` missing) | Each sliced output matches its own candidate |
| `layer_height` | `"0.16"` | `"0.16"` | Intended edit applied |
| `wall_loops` | `"3"` | `"3"` | Intended edit applied |
| `sparse_infill_density` | `"25%"` | `"25%"` | Intended edit applied |
| `nozzle_temperature` | `["225", "225"]` | `["225", "225"]` | Intended edit applied |
| `enable_support` (planted local override) | **`"1"`** | **`"0"`** | **Preserved by `W`; clobbered by `S` into sliced output** |
| `nozzle_temperature_initial_layer` (planted local override) | **`["230", "230"]`** | **`["220", "220"]`** | **Preserved by `W`; clobbered by `S` into sliced output** |

---

## Final Recommendation

1. **Promote `settings_writer.write_edits` + Studio reopen verification (`service.write_settings(..., reopen=True)`) to PRIMARY** for modifying settings on saved `.3mf` projects.
2. **Do not use Studio CLI `--load-settings` / `--load-filaments` to edit existing saved `.3mf` projects**, because Studio rejects partial override JSONs (`return_code: -5`) and full preset reloads silently erase any project-local overrides whose keys appear in the loaded system presets.
3. **Keep `studio_cli.export_project` / `studio_cli.build_and_slice`** strictly for greenfield project creation from raw geometry (and for the H2C `build_and_slice` workaround until Bambu Studio fixes CLI re-slicing of saved H2C `.3mf` projects).
