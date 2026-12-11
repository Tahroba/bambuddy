import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';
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

describe('WorkbenchStudioPage', () => {
  let fetchSpy: MockInstance<typeof fetch>;

  beforeEach(() => {
    hasPermission.mockReturnValue(true);
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '1');
    vi.stubEnv('VITE_WORKBENCH_STUDIO_REMAP_LIVE', '0');
    fetchSpy = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Unexpected network request'));
  });

  afterEach(() => {
    fetchSpy.mockRestore();
    vi.unstubAllEnvs();
  });

  it('labels the mock status and displays the local-only note', async () => {
    renderWorkbench();

    expect(screen.getByRole('heading', { name: 'Studio Workbench' })).toBeInTheDocument();
    expect(screen.getByText('Local Bambu Studio only - nothing is sent to a printer')).toBeInTheDocument();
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

  it('labels the default remap as mock alongside a live status result', async () => {
    vi.stubEnv('VITE_WORKBENCH_STUDIO_MOCK', '0');
    fetchSpy.mockResolvedValueOnce(Response.json({
      found: true,
      path: 'C:\\Studio\\bambu-studio.exe',
      resolved: 'C:\\Studio\\bambu-studio.exe',
      version: '2.9.2.65',
      binary_sha256: null,
      error: null,
    }));
    const user = userEvent.setup();
    renderWorkbench();

    expect(await screen.findByText('2.9.2.65')).toBeVisible();
    expect(screen.queryByText('Mock data')).not.toBeInTheDocument();
    const remap = within(screen.getByRole('region', { name: 'Remap to H2C' }));
    await user.type(remap.getByLabelText('Project path'), 'C:\\MOCK\\workbench\\project.3mf');
    await user.click(remap.getByRole('button', { name: 'Remap to H2C' }));

    expect(await remap.findByText('Mock data')).toBeVisible();
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy).toHaveBeenCalledWith('/api/v1/workbench/studio/status', expect.any(Object));
  });
});
