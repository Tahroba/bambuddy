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
  // PROVISIONAL: lane A contract pending (#156)
  remap: () => {
    const jobDir = `${mockJobs}\\remap-example`;
    return mockResult({
      ok: true,
      job_dir: jobDir,
      output_path: `${jobDir}\\project.h2c.3mf`,
      output_sha256: 'e'.repeat(64),
      nozzle_info: { nozzle_diameter: ['0.4', '0.4'], extruder_nozzle_count: ['1', '1'] },
      check: { ok: true, settings_match: true },
    });
  },
};
