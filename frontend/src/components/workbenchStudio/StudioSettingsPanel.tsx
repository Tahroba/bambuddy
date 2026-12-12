import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Button } from '../Button';
import { workbenchStudio, type SettingsWriteRequest, type SettingsWriteResponse } from '../../api/workbenchStudio';
import { StudioCheckbox, StudioDetails, StudioError, StudioInput, StudioList, StudioPanel, StudioResult } from './StudioFormParts';

type EditRow = { id: number; index: string | null; key: string; value: string };

export function StudioSettingsPanel({ canWrite, sourcePath, onPathChange, onResult }: {
  canWrite: boolean;
  sourcePath: string;
  onPathChange: (path: string) => void;
  onResult: (result: SettingsWriteResponse, sourcePath: string) => void;
}) {
  const { t } = useTranslation();
  const [reopen, setReopen] = useState(true);
  const [rows, setRows] = useState<EditRow[]>([]);
  const [formError, setFormError] = useState('');
  const nextRowId = useRef(0);
  const mutation = useMutation({
    mutationFn: workbenchStudio.writeSettings,
    onSuccess: ({ data }, request) => onResult(data, request.source_path),
  });

  function addRow(filament: boolean) {
    const row = { id: nextRowId.current++, index: filament ? '0' : null, key: '', value: '' };
    setRows((current) => [...current, row]);
    setFormError('');
  }

  function updateRow(id: number, change: Partial<Pick<EditRow, 'index' | 'key' | 'value'>>) {
    setRows((current) => current.map((row) => row.id === id ? { ...row, ...change } : row));
    setFormError('');
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canWrite || mutation.isPending || !sourcePath.trim()) return;

    const settings = new Map<string, string>();
    const filaments = new Map<number, Map<string, string>>();
    for (const row of rows) {
      const key = row.key.trim();
      if (!key) {
        setFormError(t('workbenchStudio.keyRequired'));
        return;
      }

      let target = settings;
      if (row.index !== null) {
        const index = Number(row.index);
        if (!row.index.trim() || !Number.isSafeInteger(index) || index < 0) {
          setFormError(t('workbenchStudio.invalidIndex'));
          return;
        }
        target = filaments.get(index) ?? new Map<string, string>();
        filaments.set(index, target);
      }

      if (target.has(key)) {
        setFormError(t('workbenchStudio.duplicateKey', { key }));
        return;
      }
      target.set(key, row.value);
    }

    const request: SettingsWriteRequest = {
      source_path: sourcePath.trim(),
      set_keys: Object.fromEntries(settings),
      filament: Object.fromEntries(Array.from(filaments, ([index, edits]) => [index, Object.fromEntries(edits)])),
      reopen,
    };
    mutation.mutate(request);
  }

  function renderRows(filament: boolean) {
    return rows.filter((row) => (row.index !== null) === filament).map((row) => (
      <div key={row.id} className={`grid items-end gap-2 ${filament ? 'sm:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)_auto]' : 'sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]'}`}>
        {row.index !== null && (
          <StudioInput label={t('workbenchStudio.filamentIndex')} type="number" min="0" step="1" required value={row.index} onChange={(event) => updateRow(row.id, { index: event.target.value })} />
        )}
        <StudioInput label={t(filament ? 'workbenchStudio.filamentKey' : 'workbenchStudio.settingKey')} required value={row.key} onChange={(event) => updateRow(row.id, { key: event.target.value })} />
        <StudioInput label={t(filament ? 'workbenchStudio.filamentValue' : 'workbenchStudio.value')} value={row.value} onChange={(event) => updateRow(row.id, { value: event.target.value })} />
        <Button type="button" size="sm" variant="ghost" onClick={() => {
          setRows((current) => current.filter(({ id }) => id !== row.id));
          setFormError('');
        }}>{t('common.remove')}</Button>
      </div>
    ));
  }

  const result = mutation.data?.data;
  const reopenResult = result?.reopen;
  const yesNo = (value: boolean) => t(value ? 'common.yes' : 'common.no');
  const reopenDetails: [string, ReactNode][] = reopenResult ? [
    [t('workbenchStudio.exitCode'), reopenResult.exit_code],
    [t('workbenchStudio.changedOnReopen'), reopenResult.changed_on_reopen ? <StudioList values={reopenResult.changed_on_reopen} /> : null],
  ] : [];

  return (
    <StudioPanel title={t('workbenchStudio.settingsTitle')}>
      <form onSubmit={submit} aria-busy={mutation.isPending}>
        <fieldset className="min-w-0 space-y-4" disabled={!canWrite || mutation.isPending}>
          <StudioInput label={t('workbenchStudio.sourcePath')} value={sourcePath} required onChange={(event) => onPathChange(event.target.value)} />
          <div className="space-y-2">
            {renderRows(false)}
            <Button type="button" size="sm" variant="secondary" onClick={() => addRow(false)}>{t('workbenchStudio.addSetting')}</Button>
          </div>
          <div className="space-y-2">
            {renderRows(true)}
            <Button type="button" size="sm" variant="secondary" onClick={() => addRow(true)}>{t('workbenchStudio.addFilamentEdit')}</Button>
          </div>
          <StudioCheckbox label={t('workbenchStudio.reopen')} checked={reopen} onChange={(event) => setReopen(event.target.checked)} />
          <Button type="submit" disabled={!sourcePath.trim()}>{t(mutation.isPending ? 'common.loading' : 'workbenchStudio.writeSettings')}</Button>
        </fieldset>
      </form>
      <StudioError message={formError || mutation.error?.message} />
      {result && mutation.data && (
        <StudioResult ok={result.ok} mocked={mutation.data.mocked}>
          <StudioDetails rows={[
            [t('workbenchStudio.candidatePath'), result.candidate_path],
            [t('workbenchStudio.candidateHash'), result.candidate_sha256],
            [t('workbenchStudio.sourceHash'), result.source_sha256],
            [t('workbenchStudio.jobDirectory'), result.job_dir],
            [t('workbenchStudio.changedKeys'), <StudioList values={result.changed} />],
            [t('workbenchStudio.unrelatedDiffs'), <StudioList values={result.unrelated_diff} />],
            [t('workbenchStudio.sourceUnchanged'), yesNo(result.source_unchanged)],
            [t('workbenchStudio.reopenResult'), reopenResult ? t(reopenResult.ok ? 'common.success' : 'workbenchStudio.unsuccessful') : t('workbenchStudio.notRequested')],
            ...reopenDetails,
          ]} />
          <StudioError message={reopenResult?.error} />
        </StudioResult>
      )}
    </StudioPanel>
  );
}
