import { useEffect, useId, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Check, Download, FileBox, Loader2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { workbenchStudio } from '../../api/workbenchStudio';
import { formatDuration } from '../../utils/date';
import { Button } from '../Button';
import { StudioDetails, StudioError, StudioList, StudioMismatches } from './StudioFormParts';

const stepKeys = ['workbenchStudio.chooseProject', 'workbenchStudio.prepareCopy', 'workbenchStudio.sliceVerify'] as const;

function saveDownload(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function WorkbenchGuidedFlow({ studioReady }: { studioReady: boolean }) {
  const { t, i18n } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const [invalidFile, setInvalidFile] = useState(false);
  const headingId = useId();
  const stepHeading = useRef<HTMLHeadingElement>(null);
  const prepare = useMutation({ mutationFn: workbenchStudio.prepare });
  const slice = useMutation({ mutationFn: workbenchStudio.slicePrepared });
  const download = useMutation({
    mutationFn: async ({ projectId, resultId, name }: { projectId: string; resultId: string; name: string }) => {
      const { data } = await workbenchStudio.downloadPreparedResult(projectId, resultId);
      saveDownload(data, name);
    },
  });

  const project = prepare.data?.data;
  const result = slice.data?.data;
  const activeStep = project ? 2 : file ? 1 : 0;
  const previousStep = useRef(activeStep);
  const busy = prepare.isPending || slice.isPending || download.isPending;
  const mocked = Boolean(prepare.data?.mocked || slice.data?.mocked);
  const verified = Boolean(result?.ok && result.slice_ok && result.settings_match && result.source_unchanged);
  const resultId = result?.result_id;
  const outputName = result?.output_name;

  useEffect(() => {
    if (previousStep.current !== activeStep) {
      previousStep.current = activeStep;
      stepHeading.current?.focus();
    }
  }, [activeStep]);

  function resetProject() {
    setFile(null);
    setInvalidFile(false);
    prepare.reset();
    slice.reset();
    download.reset();
  }

  function pickProject(input: HTMLInputElement) {
    const selected = input.files?.[0];
    if (!selected) return;
    const name = selected.name.toLowerCase();
    if (!name.endsWith('.3mf') || name.endsWith('.gcode.3mf')) {
      setInvalidFile(true);
      input.value = '';
      return;
    }
    setInvalidFile(false);
    setFile(selected);
  }

  const grams = result?.estimates?.weight_g;
  const material = grams == null ? null : new Intl.NumberFormat(i18n.resolvedLanguage ?? i18n.language, {
    style: 'unit', unit: 'gram', unitDisplay: 'short', maximumFractionDigits: 2,
  }).format(grams);

  return (
    <section aria-labelledby={headingId} className="space-y-5 rounded-xl border border-bambu-dark-tertiary bg-bambu-dark-secondary p-4 sm:p-6">
      <ol aria-label={t('workbenchStudio.title')} className="flex flex-wrap gap-2 border-b border-bambu-dark-tertiary pb-4">
        {stepKeys.map((label, index) => (
          <li
            key={label}
            aria-current={index === activeStep ? 'step' : undefined}
            className={index === activeStep
              ? 'rounded-lg bg-bambu-green/15 px-3 py-2 text-sm font-medium text-bambu-green'
              : 'rounded-lg px-3 py-2 text-sm text-bambu-gray-light'}
          >
            {t(label)}
          </li>
        ))}
      </ol>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(13rem,19rem)]">
        <div className="min-w-0 space-y-4" aria-busy={busy}>
          <h2 id={headingId} ref={stepHeading} tabIndex={-1} className="text-xl font-semibold text-white">{t(stepKeys[activeStep])}</h2>
          {activeStep === 0 && (
            <>
              <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.chooseProjectHint')}</p>
              <label className="block max-w-lg space-y-2 text-sm font-medium text-white">
                <span>{t('workbenchStudio.chooseProjectFile')}</span>
                <input
                  type="file"
                  accept=".3mf,model/3mf"
                  disabled={busy}
                  onChange={(event) => pickProject(event.currentTarget)}
                  className="block w-full max-w-full rounded-lg border border-bambu-dark-tertiary bg-bambu-dark p-2 text-sm text-bambu-gray-light file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-bambu-dark-tertiary file:px-3 file:py-2 file:font-medium file:text-white focus-visible:outline-2 focus-visible:outline-bambu-green"
                />
              </label>
              {invalidFile && <StudioError message={t('workbenchStudio.notSavedProject')} />}
            </>
          )}

          {activeStep === 1 && file && (
            <>
              <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.prepareCopyHint')}</p>
              <StudioError message={prepare.error?.message} />
              <div className="flex flex-wrap items-center gap-2">
                <Button type="button" disabled={busy} onClick={() => prepare.mutate(file)}>
                  {prepare.isPending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                  {t(prepare.isPending ? 'workbenchStudio.preparingCopy' : 'workbenchStudio.prepareCopy')}
                </Button>
                <Button type="button" variant="ghost" disabled={busy} onClick={resetProject}>
                  {t('workbenchStudio.startAnother')}
                </Button>
              </div>
            </>
          )}

          {project && (
            <>
              <StudioError message={slice.error?.message} />
              {result && !verified && (
                <div className="space-y-3">
                  <p role="alert" className="text-sm font-medium text-red-400">{t('workbenchStudio.verificationFailed')}</p>
                  {result.error && <p className="break-words text-sm text-bambu-gray-light">{result.error}</p>}
                  {Boolean(result.nozzle_problems.length || result.missing.length || result.mismatches.length) && (
                    <details className="space-y-3 rounded-lg border border-bambu-dark-tertiary p-3 text-sm text-bambu-gray-light">
                      <summary className="cursor-pointer font-medium text-white">{t('workbenchStudio.outputDetails')}</summary>
                      <StudioDetails rows={[
                        [t('workbenchStudio.nozzleProblems'), <StudioList values={result.nozzle_problems} />],
                        [t('workbenchStudio.missing'), <StudioList values={result.missing} />],
                      ]} />
                      <StudioMismatches mismatches={result.mismatches} />
                    </details>
                  )}
                </div>
              )}
              {result && verified && (
                <div className="space-y-4">
                  <div role="status" className="flex items-center gap-2 rounded-lg bg-bambu-green/10 p-3 text-sm font-semibold text-bambu-green">
                    <Check className="h-4 w-4" aria-hidden="true" />
                    {t('workbenchStudio.verifiedResult')}
                  </div>
                  <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="rounded-lg border border-bambu-dark-tertiary p-3">
                      <dt className="text-sm text-bambu-gray-light">{t('workbenchStudio.estimatedTime')}</dt>
                      <dd className="mt-1 text-lg font-semibold text-white">{formatDuration(result.estimates?.prediction_s)}</dd>
                    </div>
                    <div className="rounded-lg border border-bambu-dark-tertiary p-3">
                      <dt className="text-sm text-bambu-gray-light">{t('workbenchStudio.estimatedMaterial')}</dt>
                      <dd className="mt-1 text-lg font-semibold text-white">{material ?? t('common.none')}</dd>
                    </div>
                  </dl>
                  <details className="space-y-3 text-sm text-bambu-gray-light">
                    <summary className="cursor-pointer font-medium text-white">{t('workbenchStudio.outputDetails')}</summary>
                    <StudioDetails rows={[
                      [t('workbenchStudio.chooseProjectFile'), result.output_name],
                      [t('workbenchStudio.settingsMatch'), t('common.yes')],
                      [t('workbenchStudio.sourceUnchanged'), t('common.yes')],
                    ]} />
                  </details>
                </div>
              )}
              <StudioError message={download.error?.message} />
              <div className="flex flex-wrap items-center gap-2">
                {!verified && (
                  <Button type="button" disabled={!studioReady || busy} onClick={() => {
                    download.reset();
                    slice.mutate(project.project_id);
                  }}>
                    {slice.isPending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                    {t(slice.isPending ? 'workbenchStudio.slicingVerify' : 'workbenchStudio.sliceVerify')}
                  </Button>
                )}
                {verified && resultId && outputName && (
                  <Button type="button" disabled={busy} onClick={() => {
                    download.mutate({ projectId: project.project_id, resultId, name: outputName });
                  }}>
                    {download.isPending
                      ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      : <Download className="h-4 w-4" aria-hidden="true" />}
                    {t(download.isPending ? 'workbenchStudio.downloadingVerified' : 'workbenchStudio.downloadVerified')}
                  </Button>
                )}
                <Button type="button" variant="ghost" disabled={busy} onClick={resetProject}>{t('workbenchStudio.startAnother')}</Button>
              </div>
            </>
          )}
        </div>

        {file && (
          <aside className="min-w-0 space-y-3 rounded-lg bg-bambu-dark p-4 text-sm">
            <div className="flex items-start gap-2">
              <FileBox className="mt-0.5 h-4 w-4 shrink-0 text-bambu-green" aria-hidden="true" />
              <span className="min-w-0 break-words font-medium text-white">{project?.source_name ?? file.name}</span>
            </div>
            {project && (project.printer_preset || project.printer_model) && (
              <StudioDetails rows={[[t('workbenchStudio.printer'), project.printer_preset ?? project.printer_model]]} />
            )}
            {mocked && (
              <span className="inline-block rounded-md bg-amber-500/15 px-2 py-1 text-xs text-amber-300">{t('workbenchStudio.mockData')}</span>
            )}
          </aside>
        )}
      </div>
    </section>
  );
}
