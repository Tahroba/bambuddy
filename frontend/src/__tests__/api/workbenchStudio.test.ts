import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
import { ApiError } from '../../api/client';
import {
  workbenchStudio,
  type CheckResponse,
  type RemapResponse,
  type SettingsWriteResponse,
  type SliceResponse,
  type StudioStatusResponse,
} from '../../api/workbenchStudio';

const projectPath = String.raw`C:\test\project.3mf`;
const candidatePath = String.raw`C:\test\project.candidate.3mf`;
const outputPath = String.raw`C:\test\project.gcode.3mf`;
const jobDir = String.raw`C:\test`;
const settingsInput = {
  source_path: projectPath,
  set_keys: { layer_height: '0.2' },
  filament: { 0: { nozzle_temperature: '215' } },
  reopen: true,
};
const sliceInput = { project_path: candidatePath };
const checkInput = { candidate_path: candidatePath, slice_ok: true, slice_output_path: outputPath };
const remapInput = {
  project_path: projectPath,
  printer: 'Bambu Lab H2C',
  machine: 'Bambu Lab H2C 0.4 nozzle',
  process: null,
  filaments: ['Generic PLA @BBL H2C'],
  verify_slice: true,
};
const nozzleState = { extruder_nozzle_stats: ['Standard#1', 'Standard#6'] };
const remapResponse = {
  ok: true,
  job_dir: jobDir,
  source_sha256: 'c'.repeat(64),
  source_unchanged: true,
  chosen: {
    machine: 'Bambu Lab H2C 0.4 nozzle',
    process: '0.20mm Standard @BBL H2C',
    filaments: ['Generic PLA @BBL H2C'],
  },
  kept_process_keys: ['layer_height'],
  kept_filament_keys: { '1': ['nozzle_temperature'] },
  previous_nozzle_state: { extruder_nozzle_stats: ['Standard#8'] },
  target_nozzle_state: nozzleState,
  exit_code: 0,
  error: 'Success.',
  log_tail: '',
  project_path: candidatePath,
  project_sha256: 'e'.repeat(64),
  nozzle_problems: [],
  settings_check: { ok: true, mismatches: [], missing: [] },
  nozzle_state: nozzleState,
  reslice: {
    ok: true,
    exit_code: 0,
    error: 'Success.',
    no_valid_nozzle_error: false,
    output_path: outputPath,
    estimates: { prediction_s: 125 },
  },
} satisfies RemapResponse;

const endpoints = [
  {
    path: '/status',
    call: () => workbenchStudio.status(),
    body: undefined,
    response: {
      found: false, path: null, resolved: null, version: null, version_source: null,
      binary_sha256: null, error: 'Studio missing',
    } satisfies StudioStatusResponse,
  },
  {
    path: '/settings',
    call: () => workbenchStudio.writeSettings(settingsInput),
    body: settingsInput,
    response: {
      ok: true,
      job_dir: jobDir,
      candidate_path: candidatePath,
      candidate_sha256: 'b'.repeat(64),
      changed: ['layer_height', 'nozzle_temperature[filament 0]'],
      unrelated_diff: [],
      source_sha256: 'c'.repeat(64),
      source_unchanged: true,
      reopen: { ok: true, exit_code: 0, error: null, changed_on_reopen: [] },
    } satisfies SettingsWriteResponse,
  },
  {
    path: '/slice',
    call: () => workbenchStudio.slice(sliceInput),
    body: sliceInput,
    response: {
      ok: true,
      job_dir: jobDir,
      exit_code: 0,
      error: null,
      output_path: outputPath,
      output_sha256: 'd'.repeat(64),
      estimates: { prediction_s: 125 },
      log_tail: 'Finished slicing.',
    } satisfies SliceResponse,
  },
  {
    path: '/check',
    call: () => workbenchStudio.check(checkInput),
    body: checkInput,
    response: {
      ok: false,
      kind: 'slice',
      settings_match: false,
      mismatches: [{ key: 'layer_height', expected: '0.2', actual: '0.16' }],
      missing: ['enable_support'],
    } satisfies CheckResponse,
  },
  {
    path: '/remap',
    call: () => workbenchStudio.remap(remapInput),
    body: remapInput,
    response: { ...remapResponse, future_field: 'extra data' },
  },
];

describe('Workbench Studio API', () => {
  let fetchMock: MockInstance<typeof fetch>;

  beforeEach(() => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', undefined);
    fetchMock = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Unexpected fetch'));
  });

  afterEach(() => {
    fetchMock.mockRestore();
    vi.unstubAllEnvs();
  });

  it.each(endpoints)('calls $path using the shared API client by default', async ({ path, call, body, response }) => {
    fetchMock.mockResolvedValueOnce(Response.json(response));

    await expect(call()).resolves.toEqual({ data: response, mocked: false });
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(`/api/v1/workbench/studio${path}`, expect.objectContaining({
      credentials: 'include',
      cache: 'no-store',
      headers: expect.objectContaining({ 'Content-Type': 'application/json' }),
    }));
    const options = fetchMock.mock.calls[0][1];
    expect(options?.method ?? 'GET').toBe(body ? 'POST' : 'GET');
    expect(options?.body).toBe(body ? JSON.stringify(body) : undefined);
  });

  it.each(endpoints)('surfaces the 400 detail from $path', async ({ call }) => {
    const detail = 'path is outside the configured Workbench storage roots';
    fetchMock.mockResolvedValueOnce(Response.json({ detail }, { status: 400 }));
    const result = call();

    await expect(result).rejects.toBeInstanceOf(ApiError);
    await expect(result).rejects.toMatchObject({ message: detail, status: 400 });
  });

  it('returns nozzle problems from a failed slice without throwing', async () => {
    const response = {
      ok: false,
      job_dir: jobDir,
      exit_code: 1,
      error: 'No valid nozzle found',
      output_path: null,
      output_sha256: null,
      estimates: {},
      nozzle_problems: ['extruder_nozzle_stats is present but empty'],
      log_tail: 'No valid nozzle found',
    } satisfies SliceResponse;
    fetchMock.mockResolvedValueOnce(Response.json(response));

    await expect(workbenchStudio.slice(sliceInput)).resolves.toEqual({ data: response, mocked: false });
  });

  it('keeps all calls mocked when the global mock flag is set', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '1');

    const responses = await Promise.all(endpoints.map(({ call }) => call()));
    expect(responses.map(({ mocked }) => mocked)).toEqual([true, true, true, true, true]);
    await expect(workbenchStudio.remap({ project_path: projectPath, verify_slice: false })).resolves.toMatchObject({
      mocked: true,
      data: {
        project_path: expect.stringContaining('MOCK'),
        chosen: { machine: 'MOCK: Bambu Lab H2C 0.4 nozzle' },
        settings_check: { ok: true },
        reslice: null,
      },
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
