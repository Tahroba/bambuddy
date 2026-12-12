import { useRef, useState } from 'react';
import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { workbenchStudio, type CheckRequest, type SettingsWriteResponse, type SliceResponse } from '../api/workbenchStudio';
import { Button } from '../components/Button';
import { StudioDetails, StudioError, StudioPanel, StudioResult } from '../components/workbenchStudio/StudioFormParts';
import { StudioCheckPanel, StudioRemapPanel, StudioSlicePanel } from '../components/workbenchStudio/StudioProjectPanels';
import { StudioSettingsPanel } from '../components/workbenchStudio/StudioSettingsPanel';
import { WorkbenchGuidedFlow } from '../components/workbenchStudio/WorkbenchGuidedFlow';
import { useAuth } from '../contexts/AuthContext';

function StudioStatusPanel({ query }: { query: UseQueryResult<Awaited<ReturnType<typeof workbenchStudio.status>>> }) {
  const { t } = useTranslation();
  const status = query.data?.data;

  return (
    <StudioPanel title={t('workbenchStudio.statusTitle')}>
      {query.isPending && <p role="status" className="text-sm text-bambu-gray-light">{t('common.loading')}</p>}
      <StudioError message={query.error?.message} />
      {status && query.data && (
        <StudioResult ok={status.found && !status.error} mocked={query.data.mocked}>
          <StudioDetails rows={[
            [t('workbenchStudio.found'), t(status.found ? 'common.yes' : 'common.no')],
            [t('workbenchStudio.path'), status.path],
            [t('workbenchStudio.resolvedPath'), status.resolved],
            [t('workbenchStudio.version'), status.version],
            ...(status.version_source ? [[t('workbenchStudio.versionSource'), status.version_source] as [string, string]] : []),
            [t('workbenchStudio.binaryHash'), status.binary_sha256],
          ]} />
          <StudioError message={status.error} />
        </StudioResult>
      )}
    </StudioPanel>
  );
}

export function WorkbenchStudioPage() {
  const { t } = useTranslation();
  const { hasPermission } = useAuth();
  const canRead = hasPermission('library:read');
  const hasWritePermission = hasPermission('library:upload');
  const statusQuery = useQuery({ queryKey: ['workbench-studio', 'status'], queryFn: workbenchStudio.status, enabled: canRead });
  const status = statusQuery.data?.data;
  const studioReady = statusQuery.isSuccess && !!status?.found && !status.error;
  const studioUnavailable = canRead && (statusQuery.isError || status?.found === false || !!status?.error);
  const canWrite = hasWritePermission && !studioUnavailable;
  const canUseGuidedFlow = canRead && hasWritePermission;
  const [settingsPath, setSettingsPath] = useState('');
  const [slicePath, setSlicePath] = useState<{ value: string; edited: boolean; remappedSourcePath?: string }>({ value: '', edited: false });
  const [remapPath, setRemapPath] = useState('');
  const remapInputRef = useRef<HTMLInputElement>(null);
  const [checkInput, setCheckInput] = useState<CheckRequest>({ candidate_path: '', slice_ok: true });

  function handleSettingsResult(result: SettingsWriteResponse, sourcePath: string) {
    if (result.ok) {
      setSlicePath((current) => {
        if (current.edited && current.value.trim()) return current;
        // A Settings write started before the remap handoff may finish afterward.
        if (current.remappedSourcePath && current.remappedSourcePath !== sourcePath) return current;
        return { value: result.candidate_path, edited: false };
      });
    }
    setCheckInput({ candidate_path: result.candidate_path, slice_ok: true });
  }

  function handleSliceResult(projectPath: string, result: SliceResponse) {
    // Keep the slice metadata paired with the input path that produced it.
    setCheckInput({
      candidate_path: projectPath,
      slice_ok: result.ok,
      slice_output_path: result.output_path,
      estimates: result.estimates,
    });
  }

  function repairProject(projectPath: string) {
    setRemapPath(projectPath);
    remapInputRef.current?.focus();
  }

  function useRemappedProject(projectPath: string) {
    setSettingsPath(projectPath);
    setSlicePath({ value: projectPath, edited: false, remappedSourcePath: projectPath });
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-4 sm:p-6">
      <header className="space-y-1.5">
        <h1 className="text-2xl font-bold text-white">{t('workbenchStudio.title')}</h1>
        <p className="text-bambu-gray-light">{t('workbenchStudio.guidedIntro')}</p>
        <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.localOnly')}</p>
        {!canRead && <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.readPermission')}</p>}
        {!hasWritePermission && <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.writePermission')}</p>}
      </header>
      {canRead && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="status" className={`text-sm ${studioReady ? 'text-bambu-green' : 'text-bambu-gray-light'}`}>
            {t(studioReady ? 'workbenchStudio.studioReady'
              : statusQuery.isPending ? 'workbenchStudio.studioChecking'
              : status?.found === false ? 'workbenchStudio.studioUnavailable' : 'workbenchStudio.studioStatusFailed')}
          </p>
          {studioUnavailable && (
            <Button type="button" size="sm" variant="secondary" disabled={statusQuery.isFetching} onClick={() => void statusQuery.refetch()}>
              {t('common.retry')}
            </Button>
          )}
          {statusQuery.data?.mocked && <span className="text-xs text-amber-300">{t('workbenchStudio.mockData')}</span>}
        </div>
      )}
      {canUseGuidedFlow && <WorkbenchGuidedFlow studioReady={studioReady} />}
      <details open={canUseGuidedFlow ? undefined : true} className="space-y-4 rounded-xl border border-bambu-dark-tertiary p-4">
        <summary className="cursor-pointer font-medium text-white">{t('workbenchStudio.advancedTools')}</summary>
        {canRead && <StudioStatusPanel query={statusQuery} />}
        <StudioSettingsPanel canWrite={canWrite} sourcePath={settingsPath} onPathChange={setSettingsPath} onResult={handleSettingsResult} />
        <div className={`grid items-start gap-5 ${canRead ? 'lg:grid-cols-2' : ''}`}>
          <StudioSlicePanel
            canWrite={canWrite}
            projectPath={slicePath.value}
            onPathChange={(value) => setSlicePath({ value, edited: true })}
            onResult={handleSliceResult}
            onRepair={repairProject}
          />
          {canRead && <StudioCheckPanel canCheck={!studioUnavailable} input={checkInput} onInputChange={setCheckInput} />}
        </div>
        <StudioRemapPanel
          canWrite={canWrite}
          projectPath={remapPath}
          projectInputRef={remapInputRef}
          onPathChange={setRemapPath}
          onUseProject={useRemappedProject}
        />
      </details>
    </div>
  );
}
