import type { WorkbenchStudioClient } from './workbenchStudio';

// MOCK data only. These synthetic paths, hashes and estimates describe no files or installed software.
const mockBinary = String.raw`C:\MOCK\Bambu Studio\bambu-studio.exe`;
const mockJobs = String.raw`C:\MOCK\workbench\studio-jobs`;
const mockEstimates = {
  prediction_s: 125,
  weight_g: 4.2,
  client_version: '2.9.2.65',
  filament_used_g: { '1': 4.2 },
};
const mockProjectId = 'example-project';
const mockResultId = 'example-result';

function mockResult<T>(data: T): Promise<{ data: T; mocked: boolean }> {
  return Promise.resolve({ data, mocked: true });
}

export const mockWorkbenchStudio: WorkbenchStudioClient = {
  status: () => mockResult({
    found: true,
    path: mockBinary,
    resolved: mockBinary,
    version: '2.9.2.65',
    binary_sha256: 'a'.repeat(64),
    error: null,
  }),
  prepare: (file) => mockResult({
    project_id: mockProjectId,
    source_name: file.name,
    printer_model: 'Bambu Lab P1S',
    printer_preset: 'Bambu Lab P1S 0.4 nozzle',
    source_sha256: 'c'.repeat(64),
  }),
  slicePrepared: () => mockResult({
    ok: true,
    slice_ok: true,
    settings_match: true,
    source_unchanged: true,
    result_id: mockResultId,
    output_name: 'example.gcode.3mf',
    estimates: mockEstimates,
    missing: [],
    mismatches: [],
    error: null,
    nozzle_problems: [],
  }),
  downloadPreparedResult: () => mockResult(new Blob(['Studio Workbench sample result.'], { type: 'text/plain' })),
  writeSettings: (input) => {
    const jobDir = `${mockJobs}\\settings-example`;
    const filamentKeys = Object.entries(input.filament).flatMap(([index, settings]) =>
      Object.keys(settings).map((key) => `${key}[filament ${index}]`),
    );
    return mockResult({
      ok: true,
      job_dir: jobDir,
      candidate_path: `${jobDir}\\project.candidate.3mf`,
      candidate_sha256: 'b'.repeat(64),
      changed: [...Object.keys(input.set_keys), ...filamentKeys],
      unrelated_diff: [],
      source_sha256: 'c'.repeat(64),
      source_unchanged: true,
      reopen: input.reopen ? { ok: true, exit_code: 0, error: null, changed_on_reopen: [] } : null,
    });
  },
  slice: () => {
    const jobDir = `${mockJobs}\\slice-example`;
    return mockResult({
      ok: true,
      job_dir: jobDir,
      exit_code: 0,
      error: null,
      output_path: `${jobDir}\\project.gcode.3mf`,
      output_sha256: 'd'.repeat(64),
      estimates: mockEstimates,
      nozzle_problems: [],
      log_tail: 'MOCK: Plate 1 sliced. Exported project.gcode.3mf.',
    });
  },
  check: (input) => {
    if (!input.slice_ok) {
      const noEstimates = Object.keys(input.estimates ?? {}).length === 0;
      const noOutput = !input.slice_output_path;
      return mockResult({
        ok: noEstimates && noOutput,
        kind: 'failed_slice',
        no_estimates: noEstimates,
        no_output: noOutput,
      });
    }
    if (!input.slice_output_path) {
      return mockResult({ ok: false, kind: 'slice', error: 'slice_ok but no output' });
    }
    return mockResult({
      ok: true,
      kind: 'slice',
      settings_match: true,
      mismatches: [],
      missing: [],
      estimates: mockEstimates,
    });
  },
  remap: (input) => {
    const jobDir = `${mockJobs}\\remap-example`;
    const printer = input.printer ?? 'Bambu Lab H2C';
    const targetNozzleState = {
      extruder_nozzle_stats: ['Standard#1', 'Standard#6'],
      extruder_nozzle_count: ['1', '6'],
    };
    return mockResult({
      ok: true,
      job_dir: jobDir,
      source_sha256: 'c'.repeat(64),
      source_unchanged: true,
      chosen: {
        machine: `MOCK: ${input.machine ?? `${printer} 0.4 nozzle`}`,
        process: `MOCK: ${input.process ?? `0.20mm Standard for ${printer}`}`,
        filaments: (input.filaments ?? ['Generic PLA', 'Generic PETG']).map((preset) => `MOCK: ${preset}`),
      },
      kept_process_keys: ['layer_height'],
      kept_filament_keys: { '1': ['nozzle_temperature_initial_layer'] },
      previous_nozzle_state: { extruder_nozzle_stats: ['Standard#8'], extruder_nozzle_count: ['8'] },
      target_nozzle_state: targetNozzleState,
      exit_code: 0,
      error: null,
      log_tail: 'MOCK: Saved the remapped project.',
      project_path: `${jobDir}\\project.remapped.3mf`,
      project_sha256: 'e'.repeat(64),
      nozzle_problems: [],
      settings_check: { ok: true, mismatches: [], missing: [] },
      nozzle_state: { ...targetNozzleState, extruder_max_nozzle_count: ['1', '6'] },
      reslice: input.verify_slice === false ? null : {
        ok: true,
        exit_code: 0,
        error: null,
        no_valid_nozzle_error: false,
        output_path: `${jobDir}\\reslice\\project.remapped.gcode.3mf`,
        estimates: mockEstimates,
      },
    });
  },
};
