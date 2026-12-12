import type { FormEvent, Ref } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { DEFAULT_REMAP_PRINTER, workbenchStudio, type CheckRequest, type RemapRequest, type SliceResponse } from '../../api/workbenchStudio';
import { Button } from '../Button';
import {
  StudioCheckbox, StudioCode, StudioDetails, StudioError, StudioEstimateDetails, StudioInput, StudioList, StudioMismatches,
  StudioPanel, StudioResult,
} from './StudioFormParts';

export function StudioSlicePanel({ canWrite, projectPath, onPathChange, onResult, onRepair }: {
  canWrite: boolean;
  projectPath: string;
  onPathChange: (path: string) => void;
  onResult: (projectPath: string, result: SliceResponse) => void;
  onRepair: (projectPath: string) => void;
}) {
  const { t } = useTranslation();
  const mutation = useMutation({
    mutationFn: workbenchStudio.slice,
    onSuccess: ({ data }, request) => onResult(request.project_path, data),
  });
  const result = mutation.data?.data;
  const nozzleProblems = result?.nozzle_problems ?? [];
  const submittedPath = mutation.variables?.project_path;
  const needsRepair = nozzleProblems.length > 0 && submittedPath === projectPath.trim();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canWrite || mutation.isPending || !projectPath.trim() || needsRepair) return;
    mutation.mutate({ project_path: projectPath.trim() });
  }

  return (
    <StudioPanel title={t('workbenchStudio.sliceTitle')}>
      <form onSubmit={submit} aria-busy={mutation.isPending}>
        <fieldset className="min-w-0 space-y-4" disabled={!canWrite || mutation.isPending}>
          <StudioInput label={t('workbenchStudio.projectPath')} required value={projectPath} onChange={(event) => onPathChange(event.target.value)} />
          {!needsRepair && (
            <Button type="submit" disabled={!projectPath.trim()}>{t(mutation.isPending ? 'common.loading' : 'workbenchStudio.sliceTitle')}</Button>
          )}
        </fieldset>
      </form>
      <StudioError message={mutation.error?.message} />
      {result && mutation.data && (
        <StudioResult ok={result.ok} mocked={mutation.data.mocked}>
          <StudioDetails rows={[
            [t('workbenchStudio.projectPath'), submittedPath],
            [t('workbenchStudio.exitCode'), result.exit_code],
            [t('workbenchStudio.jobDirectory'), result.job_dir],
            [t('workbenchStudio.outputPath'), result.output_path],
            [t('workbenchStudio.outputHash'), result.output_sha256],
          ]} />
          <StudioError message={result.error} />
          {nozzleProblems.length > 0 && (
            <div className="space-y-2 text-sm text-white">
              <h3 className="font-medium">{t('workbenchStudio.nozzleProblems')}</h3>
              <StudioList values={nozzleProblems} />
              {submittedPath && (
                <Button type="button" variant="secondary" disabled={!canWrite} onClick={() => onRepair(submittedPath)}>
                  {t('workbenchStudio.repair')}
                </Button>
              )}
            </div>
          )}
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.estimates')}</h3>
          <StudioEstimateDetails estimates={result.estimates} />
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.logTail')}</h3>
          {result.log_tail ? <StudioCode value={result.log_tail} /> : <p className="text-sm text-bambu-gray-light">{t('common.none')}</p>}
        </StudioResult>
      )}
    </StudioPanel>
  );
}

export function StudioCheckPanel({ canCheck, input, onInputChange }: {
  canCheck: boolean;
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
    if (!canCheck || !request.candidate_path || mutation.isPending) return;
    mutation.mutate(request);
  }

  return (
    <StudioPanel title={t('workbenchStudio.checkTitle')}>
      <form onSubmit={submit} aria-busy={mutation.isPending}>
        <fieldset className="min-w-0 space-y-4" disabled={!canCheck || mutation.isPending}>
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
              <StudioMismatches mismatches={result.mismatches} />
              <h3 className="text-sm font-medium text-white">{t('workbenchStudio.estimates')}</h3>
              <StudioEstimateDetails estimates={result.estimates} />
            </>
          )}
        </StudioResult>
      )}
    </StudioPanel>
  );
}

export function StudioRemapPanel({ canWrite, projectPath, projectInputRef, onPathChange, onUseProject }: {
  canWrite: boolean;
  projectPath: string;
  projectInputRef: Ref<HTMLInputElement>;
  onPathChange: (path: string) => void;
  onUseProject: (path: string) => void;
}) {
  const { t } = useTranslation();
  const mutation = useMutation({ mutationFn: workbenchStudio.remap });
  const result = mutation.data?.data;
  const checkedPath = result?.ok ? result.project_path : null;
  const yesNo = (value: boolean) => t(value ? 'common.yes' : 'common.no');
  const success = (ok: boolean) => t(ok ? 'common.success' : 'workbenchStudio.unsuccessful');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canWrite || mutation.isPending || !projectPath.trim()) return;
    const form = new FormData(event.currentTarget);
    const getText = (name: string) => String(form.get(name) ?? '').trim();
    const filaments = getText('filamentPresets').split(/[,\n]/).map((value) => value.trim()).filter(Boolean);
    const request: RemapRequest = {
      project_path: projectPath.trim(),
      printer: getText('printer') || DEFAULT_REMAP_PRINTER,
      machine: getText('machinePreset') || undefined,
      process: getText('processPreset') || undefined,
      filaments: filaments.length ? filaments : undefined,
      verify_slice: form.has('verifySlice'),
    };
    mutation.mutate(request);
  }

  return (
    <StudioPanel title={t('workbenchStudio.remapTitle')}>
      <form onSubmit={submit} aria-busy={mutation.isPending}>
        <fieldset className="min-w-0 space-y-4" disabled={!canWrite || mutation.isPending}>
          <StudioInput label={t('workbenchStudio.projectPath')} ref={projectInputRef} required value={projectPath} onChange={(event) => onPathChange(event.target.value)} />
          <StudioInput label={t('workbenchStudio.printer')} name="printer" defaultValue={DEFAULT_REMAP_PRINTER} />
          <div className="grid gap-4 sm:grid-cols-2">
            <StudioInput label={t('workbenchStudio.machinePreset')} name="machinePreset" />
            <StudioInput label={t('workbenchStudio.processPreset')} name="processPreset" />
          </div>
          <label className="block space-y-1.5 text-sm text-bambu-gray-light">
            <span>{t('workbenchStudio.filamentPresets')}</span>
            <textarea name="filamentPresets" rows={3} className="block w-full rounded-lg border border-bambu-dark-tertiary bg-bambu-dark px-3 py-2 text-white focus:border-bambu-green focus:outline-none focus:ring-1 focus:ring-bambu-green" />
          </label>
          <StudioCheckbox label={t('workbenchStudio.verifySlice')} name="verifySlice" defaultChecked />
          <Button type="submit" disabled={!projectPath.trim()}>{t(mutation.isPending ? 'common.loading' : 'workbenchStudio.remapTitle')}</Button>
        </fieldset>
      </form>
      <StudioError message={mutation.error?.message} />
      {result && mutation.data && (
        <StudioResult ok={result.ok} mocked={mutation.data.mocked}>
          <StudioDetails rows={[
            [t('workbenchStudio.projectPath'), mutation.variables?.project_path],
            [t('workbenchStudio.jobDirectory'), result.job_dir],
            [t('workbenchStudio.sourceHash'), result.source_sha256],
            [t('workbenchStudio.sourceUnchanged'), yesNo(result.source_unchanged)],
            [t('workbenchStudio.exitCode'), result.exit_code],
            [t('workbenchStudio.checkedProjectPath'), result.project_path],
            [t('workbenchStudio.outputHash'), result.project_sha256],
          ]} />
          <StudioError message={result.ok ? null : result.error} />
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.chosenPresets')}</h3>
          <StudioDetails rows={[
            [t('workbenchStudio.chosenMachine'), result.chosen.machine],
            [t('workbenchStudio.chosenProcess'), result.chosen.process],
            [t('workbenchStudio.chosenFilaments'), <StudioList values={result.chosen.filaments} />],
            [t('workbenchStudio.keptProcessKeys'), <StudioList values={result.kept_process_keys} />],
            [t('workbenchStudio.keptFilamentKeys'), Object.keys(result.kept_filament_keys).length ? (
              <dl>
                {Object.entries(result.kept_filament_keys).map(([slot, keys]) => (
                  <div key={slot}>
                    <dt>#{slot}</dt>
                    <dd><StudioList values={keys} /></dd>
                  </div>
                ))}
              </dl>
            ) : null],
          ]} />
          <StudioDetails rows={[
            [t('workbenchStudio.previousNozzleState'), <StudioCode value={result.previous_nozzle_state} />],
            [t('workbenchStudio.targetNozzleState'), <StudioCode value={result.target_nozzle_state} />],
            [t('workbenchStudio.savedNozzleState'), result.nozzle_state && <StudioCode value={result.nozzle_state} />],
            [t('workbenchStudio.nozzleProblems'), <StudioList values={result.nozzle_problems ?? []} />],
          ]} />
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.remapCheck')}</h3>
          {result.settings_check ? (
            <>
              <p className="text-sm text-white">{success(result.settings_check.ok)}</p>
              <StudioDetails rows={[[t('workbenchStudio.missing'), <StudioList values={result.settings_check.missing} />]]} />
              <StudioMismatches mismatches={result.settings_check.mismatches} />
            </>
          ) : <p className="text-sm text-bambu-gray-light">{t('common.none')}</p>}
          <h3 className="text-sm font-medium text-white">{t('workbenchStudio.reslice')}</h3>
          {result.reslice ? (
            <>
              <p className="text-sm text-white">{success(result.reslice.ok)}</p>
              <StudioDetails rows={[
                [t('workbenchStudio.exitCode'), result.reslice.exit_code],
                [t('workbenchStudio.noValidNozzleError'), yesNo(result.reslice.no_valid_nozzle_error)],
                [t('workbenchStudio.sliceOutputPath'), result.reslice.output_path],
              ]} />
              <StudioError message={result.reslice.ok ? null : result.reslice.error} />
              <h3 className="text-sm font-medium text-white">{t('workbenchStudio.estimates')}</h3>
              <StudioEstimateDetails estimates={result.reslice.estimates} />
            </>
          ) : <p className="text-sm text-bambu-gray-light">{t(mutation.variables?.verify_slice === false ? 'workbenchStudio.notRequested' : 'common.none')}</p>}
          {result.log_tail && (
            <>
              <h3 className="text-sm font-medium text-white">{t('workbenchStudio.logTail')}</h3>
              <StudioCode value={result.log_tail} />
            </>
          )}
          {checkedPath && (
            <Button type="button" variant="secondary" disabled={!canWrite} onClick={() => onUseProject(checkedPath)}>
              {t('workbenchStudio.useCheckedProject')}
            </Button>
          )}
        </StudioResult>
      )}
    </StudioPanel>
  );
}
