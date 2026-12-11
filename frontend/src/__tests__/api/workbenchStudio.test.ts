import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
import { ApiError } from '../../api/client';
import {
  workbenchStudio,
  type CheckResponse,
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
// PROVISIONAL: lane A contract pending (#156)
const remapInput = {
  project_path: projectPath,
  target_printer: 'H2C' as const,
  machine_preset: 'H2C 0.4 nozzle',
  process_preset: '0.20 mm Standard',
  filament_presets: ['Generic PLA'],
};

const endpoints = [
  {
    path: '/status',
    call: () => workbenchStudio.status(),
    body: undefined,
    response: {
      found: false, path: null, resolved: null, version: null, binary_sha256: null, error: 'Studio missing',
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
];

describe('Workbench Studio API', () => {
  let fetchMock: MockInstance<typeof fetch>;

  beforeEach(() => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', undefined);
    vi.stubEnv('VITE_WORKBENCH_STUDIO_REMAP_LIVE', undefined);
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

  it('uses the remap mock by default', async () => {
    await expect(workbenchStudio.remap(remapInput)).resolves.toMatchObject({
      mocked: true,
      data: { nozzle_info: { extruder_nozzle_count: ['1', '1'] }, check: { ok: true } },
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('posts to remap after explicit live opt-in', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_REMAP_LIVE', '1');
    // PROVISIONAL: lane A contract pending (#156)
    const response = {
      ok: true, job_dir: jobDir, output_path: outputPath, output_sha256: 'e'.repeat(64),
      nozzle_info: { diameter: ['0.4', '0.4'] }, check: { ok: true },
    };
    fetchMock.mockResolvedValueOnce(Response.json(response));

    await expect(workbenchStudio.remap(remapInput)).resolves.toEqual({ data: response, mocked: false });
    // PROVISIONAL: lane A contract pending (#156)
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith('/api/v1/workbench/studio/remap', expect.objectContaining({
      method: 'POST', body: JSON.stringify(remapInput),
    }));
  });

  it('surfaces the 400 detail from live remap', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_REMAP_LIVE', '1');
    const detail = 'unknown H2C preset';
    fetchMock.mockResolvedValueOnce(Response.json({ detail }, { status: 400 }));

    await expect(workbenchStudio.remap(remapInput)).rejects.toMatchObject({ message: detail, status: 400 });
  });

  it('keeps all calls mocked when the global mock flag is set', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '1');
    vi.stubEnv('VITE_WORKBENCH_STUDIO_REMAP_LIVE', '1');

    const responses = await Promise.all([...endpoints.map(({ call }) => call()), workbenchStudio.remap(remapInput)]);
    expect(responses.map(({ mocked }) => mocked)).toEqual([true, true, true, true, true]);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
