import type { FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { workbenchStudio, type CheckRequest, type RemapRequest, type SliceResponse } from '../../api/workbenchStudio';
import { Button } from '../Button';
import {
  StudioCheckbox, StudioCode, StudioDetails, StudioError, StudioEstimateDetails, StudioInput, StudioList, StudioPanel, StudioResult,
} from './StudioFormParts';

export function StudioSlicePanel({ canWrite, projectPath, onPathChange, onResult }: {
  canWrite: boolean;
  projectPath: string;
  onPathChange: (path: string) => void;
  onResult: (projectPath: string, result: SliceResponse) => void;
}) {
  const { t } = useTranslation();
  const mutation = useMutation({
    mutationFn: workbenchStudio.slice,
    onSuccess: ({ data }, request) => onResult(request.project_path, data),
  });
  const result = mutation.data?.data;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canWrite || mutation.isPending || !projectPath.trim()) return;
    mutation.mutate({ project_path: projectPath.trim() });
  }

  return (
    <StudioPanel title={t('workbenchStudio.sliceTitle')}>
      <form onSubmit={submit}>
        <fieldset className="min-w-0 space-y-4" disabled={!canWrite || mutation.isPending}>
          <StudioInput label={t('workbenchStudio.projectPath')} required value={projectPath} onChange={(event) => onPathChange(event.target.value)} />
          <Button type="submit" disabled={!projectPath.trim()}>{t(mutation.isPending ? 'common.loading' : 'workbenchStudio.sliceTitle')}</Button>
        </fieldset>
      </form>
      <StudioError message={mutation.error?.message} />
      {result && mutation.data && (
        <StudioResult ok={result.ok} mocked={mutation.data.mocked}>
          <StudioDetails rows={[
            [t('workbenchStudio.projectPath'), mutation.variables?.project_path],
            [t('workbenchStudio.exitCode'), result.exit_code],
            [t('workbenchStudio.jobDirectory'), result.job_dir],
            [t('workbenchStudio.outputPath'), result.output_path],
            [t('workbenchStudio.outputHash'), result.output_sha256],
          ]} />
          <StudioError message={result.error} />
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.estimates')}</h3>
          <StudioEstimateDetails estimates={result.estimates} />
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.logTail')}</h3>
          {result.log_tail ? <StudioCode value={result.log_tail} /> : <p className="text-sm text-bambu-gray-light">{t('common.none')}</p>}
        </StudioResult>
      )}
    </StudioPanel>
  );
}

export function StudioCheckPanel({ input, onInputChange }: {
  input: CheckRequest;
  onInputChange: (input: CheckRequest) => void;
}) {
  const { t } = useTranslation();
  const mutation = useMutation({ mutationFn: workbenchStudio.check });
  const request = {
    ...input,
    candidate_path: input.candidate_path.trim(),
    slice_output_path: input.slice_output_path?.trim() || undefined,
  };
  const submitted = mutation.variables;
  const currentResult = submitted?.candidate_path === request.candidate_path
    && submitted.slice_output_path === request.slice_output_path
    && submitted.slice_ok === request.slice_ok
    && submitted.estimates === request.estimates;
  const result = currentResult ? mutation.data?.data : undefined;
  const yesNo = (value?: boolean) => value === undefined ? null : t(value ? 'common.yes' : 'common.no');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!request.candidate_path || mutation.isPending) return;
    mutation.mutate(request);
  }

  return (
    <StudioPanel title={t('workbenchStudio.checkTitle')}>
      <form onSubmit={submit}>
        <fieldset className="min-w-0 space-y-4" disabled={mutation.isPending}>
          <StudioInput label={t('workbenchStudio.candidatePath')} required value={input.candidate_path} onChange={(event) => onInputChange({ ...input, candidate_path: event.target.value, estimates: undefined })} />
          <StudioInput label={t('workbenchStudio.sliceOutputPath')} value={input.slice_output_path ?? ''} onChange={(event) => onInputChange({ ...input, slice_output_path: event.target.value, estimates: undefined })} />
          <StudioCheckbox label={t('workbenchStudio.sliceSucceeded')} checked={input.slice_ok} onChange={(event) => onInputChange({ ...input, slice_ok: event.target.checked })} />
          <Button type="submit" disabled={!request.candidate_path}>{t(mutation.isPending ? 'common.loading' : 'workbenchStudio.checkTitle')}</Button>
        </fieldset>
      </form>
      <StudioError message={currentResult ? mutation.error?.message : undefined} />
      {result && mutation.data && (
        <StudioResult ok={result.ok} mocked={mutation.data.mocked}>
          <StudioError message={result.error} />
          {result.kind === 'failed_slice' ? (
            <StudioDetails rows={[
              [t('workbenchStudio.checkKind'), t('workbenchStudio.failedSlice')],
              [t('workbenchStudio.noEstimates'), yesNo(result.no_estimates)],
              [t('workbenchStudio.noOutput'), yesNo(result.no_output)],
            ]} />
          ) : result.settings_match !== undefined && (
            <>
              <StudioDetails rows={[
                [t('workbenchStudio.settingsMatch'), yesNo(result.settings_match)],
                [t('workbenchStudio.missing'), <StudioList values={result.missing ?? []} />],
              ]} />
              <h3 className="text-sm font-medium text-white">{t('workbenchStudio.mismatches')}</h3>
              {result.mismatches?.length ? (
                <ul className="space-y-2">
                  {result.mismatches.map(({ key, expected, actual }) => (
                    <li key={key} className="space-y-2 rounded-lg border border-bambu-dark-tertiary p-3">
                      <p className="break-words font-mono text-sm text-white">{key}</p>
                      <StudioDetails rows={[
                        [t('workbenchStudio.expected'), <StudioCode value={expected} />],
                        [t('workbenchStudio.actual'), <StudioCode value={actual} />],
                      ]} />
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-bambu-gray-light">{t('common.none')}</p>}
              <h3 className="text-sm font-medium text-white">{t('workbenchStudio.estimates')}</h3>
              <StudioEstimateDetails estimates={result.estimates} />
            </>
          )}
        </StudioResult>
      )}
    </StudioPanel>
  );
}

// PROVISIONAL: lane A contract pending (#156)
export function StudioRemapPanel({ canWrite }: { canWrite: boolean }) {
  const { t } = useTranslation();
  const mutation = useMutation({ mutationFn: workbenchStudio.remap });
  const result = mutation.data?.data;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canWrite || mutation.isPending) return;
    const form = new FormData(event.currentTarget);
    const getText = (name: string) => String(form.get(name) ?? '').trim();
    const projectPath = getText('projectPath');
    if (!projectPath) return;
    const filamentPresets = getText('filamentPresets').split('\n').map((value) => value.trim()).filter(Boolean);
    // PROVISIONAL: lane A contract pending (#156)
    const request: RemapRequest = {
      project_path: projectPath,
      target_printer: 'H2C',
      machine_preset: getText('machinePreset') || undefined,
      process_preset: getText('processPreset') || undefined,
      filament_presets: filamentPresets.length ? filamentPresets : undefined,
    };
    mutation.mutate(request);
  }

  return (
    <StudioPanel title={t('workbenchStudio.remapTitle')}>
      <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.provisional')}</p>
      <form onSubmit={submit}>
        <fieldset className="min-w-0 space-y-4" disabled={!canWrite || mutation.isPending}>
          <StudioInput label={t('workbenchStudio.projectPath')} name="projectPath" required />
          <div className="grid gap-4 sm:grid-cols-2">
            <StudioInput label={t('workbenchStudio.machinePreset')} name="machinePreset" />
            <StudioInput label={t('workbenchStudio.processPreset')} name="processPreset" />
          </div>
          <label className="block space-y-1.5 text-sm text-bambu-gray-light">
            <span>{t('workbenchStudio.filamentPresets')}</span>
            <textarea name="filamentPresets" rows={3} className="block w-full rounded-lg border border-bambu-dark-tertiary bg-bambu-dark px-3 py-2 text-white focus:border-bambu-green focus:outline-none focus:ring-1 focus:ring-bambu-green" />
          </label>
          <Button type="submit">{t(mutation.isPending ? 'common.loading' : 'workbenchStudio.remapTitle')}</Button>
        </fieldset>
      </form>
      <StudioError message={mutation.error?.message} />
      {result && mutation.data && (
        <StudioResult ok={result.ok} mocked={mutation.data.mocked}>
          <StudioDetails rows={[
            [t('workbenchStudio.jobDirectory'), result.job_dir],
            [t('workbenchStudio.outputPath'), result.output_path],
            [t('workbenchStudio.outputHash'), result.output_sha256],
            [t('workbenchStudio.nozzleInfo'), result.nozzle_info == null ? null : <StudioCode value={result.nozzle_info} />],
            [t('workbenchStudio.remapCheck'), result.check == null ? null : <StudioCode value={result.check} />],
          ]} />
        </StudioResult>
      )}
    </StudioPanel>
  );
}
