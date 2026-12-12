import { ApiError, getAuthToken, request } from './client';
import { mockWorkbenchStudio } from './workbenchStudio.mock';

export interface StudioStatusResponse {
  found: boolean;
  path: string | null;
  resolved: string | null;
  version: string | null;
  version_source?: string | null;
  binary_sha256: string | null;
  error: string | null;
}

export interface SettingsWriteRequest {
  source_path: string;
  set_keys: Record<string, string>;
  filament: Record<number, Record<string, string>>;
  reopen: boolean;
}

export interface SettingsWriteResponse {
  ok: boolean;
  job_dir: string;
  candidate_path: string;
  candidate_sha256: string;
  changed: string[];
  unrelated_diff: string[];
  source_sha256: string;
  source_unchanged: boolean;
  reopen: {
    ok: boolean;
    exit_code: number;
    error: string | null;
    changed_on_reopen: string[] | null;
  } | null;
}

export interface StudioEstimates {
  prediction_s?: number;
  weight_g?: number;
  client_version?: string | null;
  filament_used_g?: Record<string, number>;
}

export interface SliceRequest {
  project_path: string;
}

export interface SliceResponse {
  ok: boolean;
  job_dir: string;
  exit_code: number;
  error: string | null;
  output_path: string | null;
  output_sha256: string | null;
  estimates: StudioEstimates;
  nozzle_problems?: string[];
  log_tail: string;
}

export interface CheckRequest {
  candidate_path: string;
  slice_ok: boolean;
  slice_output_path?: string | null;
  estimates?: StudioEstimates | null;
}

export interface StudioMismatch {
  key: string;
  expected: unknown;
  actual: unknown;
}

export interface PreparedProject {
  project_id: string;
  source_name: string;
  printer_model: string | null;
  printer_preset: string | null;
  source_sha256: string;
}

export interface PreparedSliceResponse {
  ok: boolean;
  slice_ok: boolean;
  settings_match: boolean | null;
  source_unchanged: boolean;
  result_id: string | null;
  output_name: string | null;
  estimates: StudioEstimates | null;
  missing: string[];
  mismatches: StudioMismatch[];
  error: string | null;
  nozzle_problems: string[];
}

export interface CheckResponse {
  ok: boolean;
  kind: 'slice' | 'failed_slice';
  settings_match?: boolean;
  mismatches?: StudioMismatch[];
  missing?: string[];
  estimates?: StudioEstimates;
  no_estimates?: boolean;
  no_output?: boolean;
  error?: string;
}

export const DEFAULT_REMAP_PRINTER = 'Bambu Lab H2C';

export interface RemapRequest {
  project_path: string;
  printer?: string;
  machine?: string | null;
  process?: string | null;
  filaments?: string[] | null;
  verify_slice?: boolean;
}

export interface RemapResponse {
  ok: boolean;
  job_dir: string;
  source_sha256: string;
  source_unchanged: boolean;
  chosen: {
    machine: string;
    process: string;
    filaments: string[];
  };
  kept_process_keys: string[];
  kept_filament_keys: Record<string, string[]>;
  previous_nozzle_state: Record<string, unknown>;
  target_nozzle_state: Record<string, unknown>;
  exit_code: number;
  error: string | null;
  log_tail: string;
  project_path: string | null;
  project_sha256: string | null;
  nozzle_problems: string[];
  settings_check: {
    ok: boolean;
    mismatches: StudioMismatch[];
    missing: string[];
  } | null;
  nozzle_state: Record<string, unknown> | null;
  reslice: {
    ok: boolean;
    exit_code: number;
    error: string | null;
    no_valid_nozzle_error: boolean;
    output_path: string | null;
    estimates: StudioEstimates;
  } | null;
}

interface StudioResult<T> {
  data: T;
  mocked: boolean;
}

export interface WorkbenchStudioClient {
  status(): Promise<StudioResult<StudioStatusResponse>>;
  prepare(file: File): Promise<StudioResult<PreparedProject>>;
  slicePrepared(projectId: string): Promise<StudioResult<PreparedSliceResponse>>;
  downloadPreparedResult(projectId: string, resultId: string): Promise<StudioResult<Blob>>;
  writeSettings(input: SettingsWriteRequest): Promise<StudioResult<SettingsWriteResponse>>;
  slice(input: SliceRequest): Promise<StudioResult<SliceResponse>>;
  check(input: CheckRequest): Promise<StudioResult<CheckResponse>>;
  remap(input: RemapRequest): Promise<StudioResult<RemapResponse>>;
}

const studioPath = '/workbench/studio';

async function studioRequest<T>(endpoint: string, options?: RequestInit): Promise<StudioResult<T>> {
  return { data: await request<T>(`${studioPath}${endpoint}`, options), mocked: false };
}

function studioPost<T>(endpoint: string, input: object): Promise<StudioResult<T>> {
  return studioRequest(endpoint, { method: 'POST', body: JSON.stringify(input) });
}

// File requests use the browser's multipart boundary or consume the response as a blob.
async function studioFileResponse(endpoint: string, options?: RequestInit): Promise<Response> {
  const headers = new Headers(options?.headers);
  const authToken = getAuthToken();
  if (authToken) headers.set('Authorization', `Bearer ${authToken}`);
  const response = await fetch(`/api/v1${studioPath}${endpoint}`, {
    ...options,
    credentials: 'include',
    cache: 'no-store',
    headers,
  });
  if (response.ok) return response;

  const error = await response.json().catch(() => null);
  const detail = error?.detail;
  const structured = detail && typeof detail === 'object' && !Array.isArray(detail) ? detail : null;
  const message = typeof detail === 'string' ? detail : structured?.message;
  throw new ApiError(
    typeof message === 'string' ? message : `HTTP ${response.status}`,
    response.status,
    typeof structured?.code === 'string' ? structured.code : null,
    structured,
  );
}

const liveWorkbenchStudio: WorkbenchStudioClient = {
  status: () => studioRequest('/status'),
  prepare: async (file) => {
    const body = new FormData();
    body.append('file', file);
    const response = await studioFileResponse('/prepare', { method: 'POST', body });
    return { data: await response.json(), mocked: false };
  },
  slicePrepared: (projectId) => studioRequest(`/prepared/${encodeURIComponent(projectId)}/slice`, { method: 'POST' }),
  downloadPreparedResult: async (projectId, resultId) => {
    const response = await studioFileResponse(`/prepared/${encodeURIComponent(projectId)}/results/${encodeURIComponent(resultId)}`);
    return { data: await response.blob(), mocked: false };
  },
  writeSettings: (input) => studioPost('/settings', input),
  slice: (input) => studioPost('/slice', input),
  check: (input) => studioPost('/check', input),
  remap: (input) => studioPost('/remap', input),
};

function selectedClient(): WorkbenchStudioClient {
  return import.meta.env.VITE_WORKBENCH_STUDIO_MOCK === '1' ? mockWorkbenchStudio : liveWorkbenchStudio;
}

export const workbenchStudio: WorkbenchStudioClient = {
  status: () => selectedClient().status(),
  prepare: (file) => selectedClient().prepare(file),
  slicePrepared: (projectId) => selectedClient().slicePrepared(projectId),
  downloadPreparedResult: (projectId, resultId) => selectedClient().downloadPreparedResult(projectId, resultId),
  writeSettings: (input) => selectedClient().writeSettings(input),
  slice: (input) => selectedClient().slice(input),
  check: (input) => selectedClient().check(input),
  remap: (input) => selectedClient().remap(input),
};
