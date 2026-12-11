import { useId, type ComponentPropsWithRef, type InputHTMLAttributes, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import type { StudioEstimates, StudioMismatch } from '../../api/workbenchStudio';

export function StudioPanel({ title, children }: { title: string; children: ReactNode }) {
  const headingId = useId();

  return (
    <section aria-labelledby={headingId} className="min-w-0 space-y-4 rounded-xl border border-bambu-dark-tertiary bg-bambu-dark-secondary p-4 sm:p-6">
      <h2 id={headingId} className="text-lg font-semibold text-white">{title}</h2>
      {children}
    </section>
  );
}

export function StudioInput({ label, ...props }: ComponentPropsWithRef<'input'> & { label: string }) {
  return (
    <label className="block min-w-0 space-y-1.5 text-sm">
      <span className="text-bambu-gray-light">{label}</span>
      <input
        {...props}
        className="block w-full rounded-lg border border-bambu-dark-tertiary bg-bambu-dark px-3 py-2 text-white focus:border-bambu-green focus:outline-none focus:ring-1 focus:ring-bambu-green disabled:opacity-60"
      />
    </label>
  );
}

export function StudioCheckbox({ label, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <label className="flex w-fit items-center gap-2 text-sm text-bambu-gray-light">
      <input {...props} className="h-4 w-4 accent-bambu-green" type="checkbox" />
      {label}
    </label>
  );
}

export function StudioError({ message }: { message?: string | null }) {
  return message ? <p role="alert" className="break-words text-sm text-red-400">{message}</p> : null;
}

export function StudioResult({ ok, mocked, children }: { ok: boolean; mocked: boolean; children: ReactNode }) {
  const { t } = useTranslation();

  return (
    <div className="space-y-3 border-t border-bambu-dark-tertiary pt-4">
      <div className="flex flex-wrap items-center gap-2">
        <span role="status" className={`text-sm font-medium ${ok ? 'text-bambu-green' : 'text-amber-400'}`}>
          {t(ok ? 'common.success' : 'workbenchStudio.unsuccessful')}
        </span>
        {mocked && (
          <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-300">
            {t('workbenchStudio.mockData')}
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

export function StudioDetails({ rows }: { rows: [string, ReactNode][] }) {
  const { t } = useTranslation();

  return (
    <dl className="space-y-2 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="grid gap-x-3 gap-y-0.5 sm:grid-cols-[10rem_minmax(0,1fr)]">
          <dt className="text-bambu-gray-light">{label}</dt>
          <dd className="min-w-0 break-words text-white">{value ?? t('common.none')}</dd>
        </div>
      ))}
    </dl>
  );
}

export function StudioList({ values }: { values: string[] }) {
  const { t } = useTranslation();

  if (!values.length) return <>{t('common.none')}</>;

  return <ul className="list-inside list-disc">{values.map((value, index) => <li key={`${index}:${value}`}>{value}</li>)}</ul>;
}

export function StudioCode({ value }: { value: unknown }) {
  return (
    <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-bambu-dark p-3 font-mono text-xs text-bambu-gray-light">
      {typeof value === 'string' ? value : JSON.stringify(value, null, 2)}
    </pre>
  );
}

export function StudioMismatches({ mismatches = [] }: { mismatches?: StudioMismatch[] }) {
  const { t } = useTranslation();

  return (
    <>
      <h3 className="text-sm font-medium text-white">{t('workbenchStudio.mismatches')}</h3>
      {mismatches.length ? (
        <ul className="space-y-2">
          {mismatches.map(({ key, expected, actual }) => (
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
    </>
  );
}

export function StudioEstimateDetails({ estimates }: { estimates?: StudioEstimates | null }) {
  const { t } = useTranslation();

  if (!estimates || !Object.keys(estimates).length) {
    return <p className="text-sm text-bambu-gray-light">{t('workbenchStudio.noEstimates')}</p>;
  }

  const filamentUsed = Object.entries(estimates.filament_used_g ?? {});

  return (
    <StudioDetails rows={[
      [t('workbenchStudio.prediction'), estimates.prediction_s],
      [t('workbenchStudio.weight'), estimates.weight_g],
      [t('workbenchStudio.version'), estimates.client_version],
      [t('workbenchStudio.filamentUsed'), filamentUsed.length ? (
        <ul>
          {filamentUsed.map(([id, grams]) => (
            <li key={id}>{t('workbenchStudio.filamentGrams', { id, grams })}</li>
          ))}
        </ul>
      ) : null],
    ]} />
  );
}
