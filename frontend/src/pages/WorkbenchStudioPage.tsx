import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { workbenchStudio, type CheckRequest, type SettingsWriteResponse, type SliceResponse } from '../api/workbenchStudio';
import { StudioDetails, StudioError, StudioPanel, StudioResult } from '../components/workbenchStudio/StudioFormParts';
import { StudioCheckPanel, StudioRemapPanel, StudioSlicePanel } from '../components/workbenchStudio/StudioProjectPanels';
import { StudioSettingsPanel } from '../components/workbenchStudio/StudioSettingsPanel';
import { useAuth } from '../contexts/AuthContext';

function StudioStatusPanel() {
  const { t } = useTranslation();
  const query = useQuery({ queryKey: ['workbench-studio', 'status'], queryFn: workbenchStudio.status });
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
  const canWrite = hasPermission('library:upload');
  const [slicePath, setSlicePath] = useState({ value: '', edited: false });
  const [checkInput, setCheckInput] = useState<CheckRequest>({ candidate_path: '', slice_ok: true });

  function handleSettingsResult(result: SettingsWriteResponse) {
    if (result.ok) {
      setSlicePath((current) => current.edited && current.value.trim()
        ? current
        : { value: result.candidate_path, edited: false });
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

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-4 sm:p-6">
      <header className="space-y-1.5">
        <h1 className="text-2xl font-bold text-white">{t('workbenchStudio.title')}</h1>
        <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.localOnly')}</p>
        {!canRead && <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.readPermission')}</p>}
        {!canWrite && <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.writePermission')}</p>}
      </header>
      {canRead && <StudioStatusPanel />}
      <StudioSettingsPanel canWrite={canWrite} onResult={handleSettingsResult} />
      <div className={`grid items-start gap-5 ${canRead ? 'lg:grid-cols-2' : ''}`}>
        <StudioSlicePanel
          canWrite={canWrite}
          projectPath={slicePath.value}
          onPathChange={(value) => setSlicePath({ value, edited: true })}
          onResult={handleSliceResult}
        />
        {canRead && <StudioCheckPanel input={checkInput} onInputChange={setCheckInput} />}
      </div>
      <StudioRemapPanel canWrite={canWrite} />
    </div>
  );
}
