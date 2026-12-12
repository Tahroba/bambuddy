import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
import { ApiError, setAuthToken } from '../../api/client';
import {
  workbenchStudio,
  type CheckResponse,
  type PreparedProject,
  type PreparedSliceResponse,
  type RemapResponse,
  type SettingsWriteResponse,
  type SliceResponse,
  type StudioStatusResponse,
} from '../../api/workbenchStudio';

const projectPath = String.raw`C:\test\project.3mf`;
const candidatePath = String.raw`C:\test\project.candidate.3mf`;
const outputPath = String.raw`C:\test\project.gcode.3mf`;
const jobDir = String.raw`C:\test`;
const preparedProject = {
  project_id: 'project-id',
  source_name: 'project.3mf',
  printer_model: 'Bambu Lab P1S',
  printer_preset: 'Bambu Lab P1S 0.4 nozzle',
  source_sha256: 'c'.repeat(64),
} satisfies PreparedProject;
const preparedSlice = {
  ok: true,
  slice_ok: true,
  settings_match: true,
  source_unchanged: true,
  result_id: 'result-id',
  output_name: 'project.gcode.3mf',
  estimates: { prediction_s: 125 },
  missing: [],
  mismatches: [],
  error: null,
  nozzle_problems: [],
} satisfies PreparedSliceResponse;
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
    setAuthToken(null);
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

  it('uploads the selected project as multipart data with auth and a browser-generated boundary', async () => {
    setAuthToken('example-token');
    const file = new File(['example'], 'project.3mf');
    fetchMock.mockResolvedValueOnce(Response.json(preparedProject));

    await expect(workbenchStudio.prepare(file)).resolves.toEqual({ data: preparedProject, mocked: false });
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith('/api/v1/workbench/studio/prepare', expect.objectContaining({
      method: 'POST',
      credentials: 'include',
      cache: 'no-store',
    }));
    const options = fetchMock.mock.calls[0][1];
    expect((options?.body as FormData).get('file')).toBe(file);
    const headers = new Headers(options?.headers);
    expect(headers.get('Authorization')).toBe('Bearer example-token');
    expect(headers.has('Content-Type')).toBe(false);
  });

  it('slices with no request body and downloads the verified result as a blob', async () => {
    setAuthToken('example-token');
    fetchMock.mockResolvedValueOnce(Response.json(preparedSlice));
    fetchMock.mockResolvedValueOnce(new Response('example result', {
      headers: { 'Content-Type': 'application/octet-stream' },
    }));

    await expect(workbenchStudio.slicePrepared(preparedProject.project_id)).resolves.toEqual({ data: preparedSlice, mocked: false });
    expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/v1/workbench/studio/prepared/project-id/slice', expect.objectContaining({
      method: 'POST',
      headers: expect.objectContaining({ Authorization: 'Bearer example-token' }),
    }));
    expect(fetchMock.mock.calls[0][1]?.body).toBeUndefined();

    const result = await workbenchStudio.downloadPreparedResult(preparedProject.project_id, preparedSlice.result_id);
    expect(result.mocked).toBe(false);
    expect(result.data.type).toBe('application/octet-stream');
    expect(result.data.size).toBe('example result'.length);
    expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/v1/workbench/studio/prepared/project-id/results/result-id', expect.objectContaining({
      credentials: 'include',
      cache: 'no-store',
    }));
    expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get('Authorization')).toBe('Bearer example-token');
  });

  it('preserves structured API errors when a file request is rejected', async () => {
    const detail = { code: 'example_failure', message: 'Result not available' };
    fetchMock.mockResolvedValueOnce(Response.json({ detail }, { status: 404 }));

    await expect(workbenchStudio.downloadPreparedResult('project-id', 'result-id')).rejects.toMatchObject({
      name: 'ApiError', status: 404, code: detail.code, message: detail.message, detail,
    });
  });

  it('keeps estimates and the output absent when the prepared slice fails verification', async () => {
    const response = {
      ...preparedSlice,
      ok: false,
      settings_match: false,
      result_id: null,
      output_name: null,
      estimates: null,
    } satisfies PreparedSliceResponse;
    fetchMock.mockResolvedValueOnce(Response.json(response));

    await expect(workbenchStudio.slicePrepared(preparedProject.project_id)).resolves.toEqual({ data: response, mocked: false });
  });

  it('uses mock data for the prepared project flow when opted in', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '1');

    const project = await workbenchStudio.prepare(new File(['example'], 'project.3mf'));
    expect(project).toMatchObject({ mocked: true, data: { project_id: 'example-project', source_name: 'project.3mf' } });
    const slice = await workbenchStudio.slicePrepared(project.data.project_id);
    expect(slice).toMatchObject({ mocked: true, data: { settings_match: true, result_id: 'example-result' } });
    const result = await workbenchStudio.downloadPreparedResult(project.data.project_id, 'example-result');
    expect(result).toMatchObject({ mocked: true, data: { type: 'text/plain' } });
    expect(result.data.size).toBeGreaterThan(0);
    expect(fetchMock).not.toHaveBeenCalled();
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
