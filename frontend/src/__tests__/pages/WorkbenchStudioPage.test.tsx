import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
import type { PreparedProject, PreparedSliceResponse, RemapResponse, SettingsWriteResponse, SliceResponse, StudioStatusResponse } from '../../api/workbenchStudio';
import { WorkbenchStudioPage } from '../../pages/WorkbenchStudioPage';

const { hasPermission } = vi.hoisted(() => ({
  hasPermission: vi.fn<(permission: string) => boolean>(),
}));

vi.mock('../../contexts/AuthContext', () => ({
  useAuth: () => ({ hasPermission }),
}));

function renderWorkbench() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <WorkbenchStudioPage />
    </QueryClientProvider>,
  );
}

function openAdvancedTools() {
  const summary = screen.getByText('Advanced tools', { selector: 'summary' });
  if (!summary.closest('details')?.open) fireEvent.click(summary);
}

const studioStatus: StudioStatusResponse = {
  found: true,
  path: 'C:\\Studio\\bambu-studio.exe',
  resolved: 'C:\\Studio\\bambu-studio.exe',
  version: '2.9.2.65',
  version_source: 'help',
  binary_sha256: null,
  error: null,
};

const preparedProject: PreparedProject = {
  project_id: '9b44e28c83ca4e289bb6daf23dae8047',
  source_name: 'mounting-plate.3mf',
  printer_model: 'Bambu Lab P1S',
  printer_preset: 'Bambu Lab P1S 0.4 nozzle',
  source_sha256: 'source-hash',
};

const verifiedSlice: PreparedSliceResponse = {
  ok: true,
  slice_ok: true,
  settings_match: true,
  source_unchanged: true,
  result_id: 'd027d30ab12c40d09501116fd4aab5ea',
  output_name: 'mounting-plate.gcode.3mf',
  estimates: { prediction_s: 960, weight_g: 4.58 },
  missing: [],
  mismatches: [],
  error: null,
  nozzle_problems: [],
};

const sourceProject = 'C:\\Workbench\\project.3mf';
const checkedProject = 'C:\\Workbench\\studio-jobs\\remap-123456789abc\\project.h2c.3mf';
const checkedProjectHash = 'project-hash';
const remapResult: RemapResponse = {
  ok: true,
  job_dir: 'C:\\Workbench\\studio-jobs\\remap-123456789abc',
  source_sha256: 'source-hash',
  source_unchanged: true,
  chosen: { machine: 'Machine A', process: 'Process A', filaments: ['PLA', 'PETG', 'Support'] },
  kept_process_keys: ['wall_loops'],
  kept_filament_keys: { '1': ['nozzle_temperature'] },
  previous_nozzle_state: { extruder_nozzle_stats: ['Standard#8'] },
  target_nozzle_state: { extruder_nozzle_stats: ['Standard#1', 'Standard#6'] },
  exit_code: 0,
  error: 'Success.',
  log_tail: '',
  project_path: checkedProject,
  project_sha256: checkedProjectHash,
  nozzle_problems: [],
  settings_check: { ok: true, mismatches: [], missing: [] },
  nozzle_state: { extruder_max_nozzle_count: ['1', '6'] },
  reslice: {
    ok: true,
    exit_code: 0,
    error: 'Success.',
    no_valid_nozzle_error: false,
    output_path: 'C:\\Workbench\\studio-jobs\\remap-123456789abc\\reslice\\project.h2c.gcode.3mf',
    estimates: { prediction_s: 900, weight_g: 23.5 },
  },
};

describe('WorkbenchStudioPage', () => {
  let fetchSpy: MockInstance<typeof fetch>;

  beforeEach(() => {
    hasPermission.mockReturnValue(true);
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '1');
    fetchSpy = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Unexpected network request'));
  });

  afterEach(() => {
    fetchSpy.mockRestore();
    vi.unstubAllEnvs();
  });

  it('carries the selected file through copy preparation and verified slicing', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '');
    fetchSpy
      .mockResolvedValueOnce(Response.json(studioStatus))
      .mockResolvedValueOnce(Response.json(preparedProject))
      .mockResolvedValueOnce(Response.json(verifiedSlice));
    const user = userEvent.setup();
    renderWorkbench();

    const file = new File(['project bytes'], 'mounting-plate.3mf', { type: 'model/3mf' });
    await user.upload(screen.getByLabelText('Project file'), file);
    expect(screen.getByRole('heading', { name: 'Prepare a copy' })).toHaveFocus();
    expect(screen.getByText(file.name)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Prepare a copy' }));
    expect(await screen.findByText(preparedProject.printer_preset!)).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Slice and verify' }));
    expect(await screen.findByText('Slice verified')).toBeVisible();
    expect(screen.getByText('4.58 g')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Download verified slice' })).toBeEnabled();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(fetchSpy.mock.calls.map(([path]) => path)).toEqual([
      '/api/v1/workbench/studio/status',
      '/api/v1/workbench/studio/prepare',
      `/api/v1/workbench/studio/prepared/${preparedProject.project_id}/slice`,
    ]);

    await user.click(screen.getByRole('button', { name: 'Start another project' }));
    expect(screen.getByRole('heading', { name: 'Choose a saved project' })).toHaveFocus();
    expect(screen.queryByText('Slice verified')).not.toBeInTheDocument();
  });

  it('rejects sliced input and hides download and estimates for a failed verification', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '');
    fetchSpy
      .mockResolvedValueOnce(Response.json(studioStatus))
      .mockResolvedValueOnce(Response.json(preparedProject))
      .mockResolvedValueOnce(Response.json({
        ...verifiedSlice,
        ok: false, settings_match: false, result_id: null, output_name: null, estimates: null,
      }));
    const user = userEvent.setup();
    renderWorkbench();

    const picker = screen.getByLabelText('Project file');
    await user.upload(picker, new File(['sliced bytes'], 'plate.gcode.3mf'));
    expect(screen.getByRole('alert')).toHaveTextContent('Choose a saved Bambu Studio .3mf project.');
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    await user.upload(picker, new File(['project bytes'], 'mounting-plate.3mf'));
    await user.click(screen.getByRole('button', { name: 'Prepare a copy' }));
    await user.click(await screen.findByRole('button', { name: 'Slice and verify' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The slice could not be verified.');
    expect(screen.queryByText('Estimated material')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Download verified slice' })).not.toBeInTheDocument();
  });

  it('labels the mock status and displays the local-only note', async () => {
    renderWorkbench();

    expect(screen.getByRole('heading', { name: 'Studio Workbench' })).toBeInTheDocument();
    expect(screen.getByText('Local Bambu Studio only - nothing is sent to a printer')).toBeInTheDocument();
    openAdvancedTools();
    const status = within(screen.getByRole('region', { name: 'Bambu Studio status' }));
    expect(await status.findByText('Mock data')).toBeVisible();
    expect(status.getAllByText(/bambu-studio\.exe/i).length).toBeGreaterThan(0);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('allows upload-only users to write settings without loading status or exposing check', () => {
    hasPermission.mockImplementation((permission) => permission === 'library:upload');
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '0');
    renderWorkbench();

    expect(screen.getByLabelText('Source project path')).toBeEnabled();
    expect(screen.queryByRole('region', { name: 'Bambu Studio status' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Check result' })).not.toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('writes settings, slices the candidate, and prefills the check from both results', async () => {
    const user = userEvent.setup();
    renderWorkbench();
    openAdvancedTools();

    await user.type(screen.getByLabelText('Source project path'), 'C:\\MOCK\\workbench\\project.3mf');
    await user.click(screen.getByRole('button', { name: 'Add setting' }));
    await user.type(screen.getByLabelText('Setting key'), 'layer_height');
    await user.type(screen.getByLabelText('Value', { exact: true }), '0.2');
    await user.click(screen.getByRole('button', { name: 'Add filament edit' }));
    const filamentIndex = screen.getByLabelText('Filament index (0-based)');
    await user.clear(filamentIndex);
    await user.type(filamentIndex, '0');
    await user.type(screen.getByLabelText('Filament key'), 'nozzle_temperature');
    await user.type(screen.getByLabelText('Filament value'), '220');
    await user.click(screen.getByRole('button', { name: 'Write settings' }));

    expect(await screen.findByText('layer_height')).toBeInTheDocument();
    expect(screen.getByText('nozzle_temperature[filament 0]')).toBeInTheDocument();
    const slice = within(screen.getByRole('region', { name: 'Slice project' }));
    const sliceProject = slice.getByLabelText<HTMLInputElement>('Project path');
    expect(sliceProject.value).toMatch(/\.candidate\.3mf$/i);
    await user.click(slice.getByRole('button', { name: 'Slice project' }));
    expect(await slice.findByText('Mock data')).toBeVisible();
    expect(slice.getAllByText(/4\.2/).length).toBeGreaterThan(0);

    const check = within(screen.getByRole('region', { name: 'Check result' }));
    expect(check.getByLabelText('Candidate path')).toHaveValue(sliceProject.value);
    expect(check.getByLabelText<HTMLInputElement>('Slice output path').value).toMatch(/\.gcode\.3mf$/i);
    expect(check.getByLabelText('Slice succeeded')).toBeChecked();
    await user.click(check.getByRole('button', { name: 'Check result' }));

    expect(await check.findByText('Mock data')).toBeVisible();
    expect(check.getByText(/settings match/i)).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('submits a live remap by default, shows progress and hands off the checked project', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '');
    let resolveRemap!: (response: Response) => void;
    const pendingRemap = new Promise<Response>((resolve) => { resolveRemap = resolve; });
    fetchSpy.mockResolvedValueOnce(Response.json(studioStatus)).mockReturnValueOnce(pendingRemap);
    const user = userEvent.setup();
    renderWorkbench();
    openAdvancedTools();

    expect(await screen.findByText('2.9.2.65')).toBeVisible();
    expect(screen.getByText('help')).toBeVisible();
    const remap = within(screen.getByRole('region', { name: 'Remap project' }));
    const remapPath = remap.getByLabelText('Project path');
    const printer = remap.getByLabelText('Target printer');
    expect(printer).toHaveValue('Bambu Lab H2C');
    expect(remap.getByLabelText('Verify by slicing')).toBeChecked();
    await user.clear(printer);
    await user.type(printer, 'Bambu Lab H3C');
    await user.type(remapPath, sourceProject);
    await user.type(remap.getByLabelText('Machine preset (optional)'), 'Machine A');
    await user.type(remap.getByLabelText('Process preset (optional)'), 'Process A');
    await user.type(remap.getByLabelText(/Filament presets/), 'PLA, PETG\nSupport');
    await user.click(remap.getByRole('button', { name: 'Remap project' }));

    expect(remapPath).toBeDisabled();
    expect(remapPath.closest('form')).toHaveAttribute('aria-busy', 'true');
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(fetchSpy).toHaveBeenNthCalledWith(2, '/api/v1/workbench/studio/remap', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({
        project_path: sourceProject,
        printer: 'Bambu Lab H3C',
        machine: 'Machine A',
        process: 'Process A',
        filaments: ['PLA', 'PETG', 'Support'],
        verify_slice: true,
      }),
    }));

    resolveRemap(Response.json(remapResult));
    expect(await remap.findByText('Machine A')).toBeVisible();
    expect(remap.getByText('wall_loops')).toBeVisible();
    expect(remap.getByText('#1')).toBeVisible();
    expect(remap.getByText('nozzle_temperature')).toBeVisible();
    expect(remap.getByText(/Standard#8/)).toBeVisible();
    expect(remap.getByText(/Standard#6/)).toBeVisible();
    expect(remap.getByText(/extruder_max_nozzle_count/)).toBeVisible();
    expect(remap.getByRole('heading', { name: 'Saved settings check' })).toBeVisible();
    expect(remap.getByRole('heading', { name: 'Verification slice' })).toBeVisible();
    expect(remap.getByText('23.5')).toBeVisible();
    expect(screen.queryByText('Mock data')).not.toBeInTheDocument();

    await user.click(remap.getByRole('button', { name: 'Use for Settings and Slice' }));
    expect(screen.getByLabelText('Source project path')).toHaveValue(checkedProject);
    const slice = within(screen.getByRole('region', { name: 'Slice project' }));
    expect(slice.getByLabelText('Project path')).toHaveValue(checkedProject);

    const settingsResult: SettingsWriteResponse = {
      ok: true,
      job_dir: 'C:\\Workbench\\studio-jobs\\settings-123456789abc',
      candidate_path: 'C:\\Workbench\\studio-jobs\\settings-123456789abc\\project.candidate.3mf',
      candidate_sha256: 'candidate-hash',
      changed: [],
      unrelated_diff: [],
      source_sha256: checkedProjectHash,
      source_unchanged: true,
      reopen: { ok: true, exit_code: 0, error: null, changed_on_reopen: [] },
    };
    fetchSpy.mockResolvedValueOnce(Response.json(settingsResult));
    const settings = within(screen.getByRole('region', { name: 'Settings write' }));
    await user.click(settings.getByRole('button', { name: 'Write settings' }));
    expect(await settings.findByText(settingsResult.candidate_path)).toBeVisible();
    expect(slice.getByLabelText('Project path')).toHaveValue(settingsResult.candidate_path);
    expect(fetchSpy).toHaveBeenNthCalledWith(3, '/api/v1/workbench/studio/settings', expect.objectContaining({
      body: JSON.stringify({ source_path: checkedProject, set_keys: {}, filament: {}, reopen: true }),
    }));
  });

  it('labels an opt-in mock remap and reports when the verification slice is skipped', async () => {
    const user = userEvent.setup();
    renderWorkbench();
    openAdvancedTools();

    const remap = within(screen.getByRole('region', { name: 'Remap project' }));
    await user.type(remap.getByLabelText('Project path'), sourceProject);
    await user.click(remap.getByLabelText('Verify by slicing'));
    await user.click(remap.getByRole('button', { name: 'Remap project' }));

    expect(await remap.findByText('Mock data')).toBeVisible();
    expect(remap.getByText('Not requested')).toBeVisible();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('offers repair instead of retrying a slice with saved nozzle problems', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '0');
    const failedSlice: SliceResponse = {
      ok: false,
      job_dir: 'C:\\Workbench\\studio-jobs\\slice-123456789abc',
      exit_code: 1,
      error: 'No valid nozzle.',
      output_path: null,
      output_sha256: null,
      estimates: {},
      nozzle_problems: ['extruder_nozzle_stats is present but empty'],
      log_tail: '',
    };
    fetchSpy.mockResolvedValueOnce(Response.json(studioStatus)).mockResolvedValueOnce(Response.json(failedSlice));
    const user = userEvent.setup();
    renderWorkbench();
    openAdvancedTools();

    expect(await screen.findByText('2.9.2.65')).toBeVisible();
    const slice = within(screen.getByRole('region', { name: 'Slice project' }));
    await user.type(slice.getByLabelText('Project path'), sourceProject);
    await user.click(slice.getByRole('button', { name: 'Slice project' }));
    expect(await slice.findByText('extruder_nozzle_stats is present but empty')).toBeVisible();
    expect(slice.queryByRole('button', { name: 'Slice project' })).not.toBeInTheDocument();

    await user.click(slice.getByRole('button', { name: 'Remap / repair' }));
    const remap = within(screen.getByRole('region', { name: 'Remap project' }));
    const remapPath = remap.getByLabelText('Project path');
    expect(remapPath).toHaveValue(sourceProject);
    expect(remapPath).toHaveFocus();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it('disables Studio actions when status reports Studio is missing', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '0');
    fetchSpy.mockResolvedValueOnce(Response.json({ ...studioStatus, found: false, error: 'Studio missing' }));
    renderWorkbench();
    openAdvancedTools();

    expect(await screen.findByText('Studio missing')).toBeVisible();
    expect(screen.getByLabelText('Source project path')).toBeDisabled();
    expect(screen.getByLabelText('Candidate path')).toBeDisabled();
    for (const name of ['Slice project', 'Remap project']) {
      expect(within(screen.getByRole('region', { name })).getByLabelText('Project path')).toBeDisabled();
    }
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });
});
