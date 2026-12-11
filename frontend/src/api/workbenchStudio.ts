import { request } from './client';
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

const liveWorkbenchStudio: WorkbenchStudioClient = {
  status: () => studioRequest('/status'),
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
  writeSettings: (input) => selectedClient().writeSettings(input),
  slice: (input) => selectedClient().slice(input),
  check: (input) => selectedClient().check(input),
  remap: (input) => selectedClient().remap(input),
};
