import { useCallback, useEffect, useMemo, useSyncExternalStore, useRef, useState, type ReactNode } from 'react'
import { ApiError } from './api'
import { useI18n } from './i18n'
import type { Severity } from './types'

/** Isolate IDs, numbers and coordinates inside mixed-direction text. */
export function Id({ children }: { children: ReactNode }) {
  return (
    <bdi className="mono" dir="ltr">
      {children}
    </bdi>
  )
}

/** User-submitted text: direction detected from content. */
export function UserText({ text, as = 'p' }: { text: string | null | undefined; as?: 'p' | 'span' }) {
  const Tag = as
  return (
    <Tag dir="auto" className="user-text">
      {text || '—'}
    </Tag>
  )
}

export function SeverityBadge({ severity, reviewed = true }: { severity: Severity | null | undefined; reviewed?: boolean }) {
  const { t } = useI18n()
  if (!severity) return <span className="badge badge-muted">{t('sev.unreviewed')}</span>
  return (
    <span className={`badge sev-${severity}`}>
      {t(`sev.${severity}`)}
      {!reviewed && <small> ({t('sev.reported')})</small>}
    </span>
  )
}

export function StateBadge({ state }: { state: string }) {
  const { t } = useI18n()
  return <span className={`badge state-${state.toLowerCase()}`}>{t(`state.${state}`, state)}</span>
}

export function Flag({ kind }: { kind: 'review' | 'reconcile' | 'stale' | 'cancel' }) {
  const { t } = useI18n()
  return <span className={`badge flag flag-${kind}`}>⚑ {t(`flag.${kind}`)}</span>
}

export function Loading() {
  const { t } = useI18n()
  return (
    <p className="muted" role="status" aria-live="polite">
      {t('common.loading')}
    </p>
  )
}

export function Empty({ text }: { text?: string }) {
  const { t } = useI18n()
  return <p className="empty">{text ?? t('common.empty')}</p>
}

export function ErrorBox({ error, onRetry, onReload }: { error: unknown; onRetry?: () => void; onReload?: () => void }) {
  const { t } = useI18n()
  if (!error) return null
  const e = error instanceof ApiError ? error : null
  let msg = t('common.error')
  if (e?.isNetwork) msg = t('common.offline')
  else if (e?.code === 'version_conflict') msg = t('common.conflict')
  else if (e?.code === 'plan_outdated') msg = t('plan.outdated')
  else if (e) msg = e.message
  return (
    <div className={`alert ${e?.isConflict ? 'alert-warn' : 'alert-error'}`} role="alert">
      <p>{msg}</p>
      {e?.fieldErrors && (
        <ul>
          {Object.entries(e.fieldErrors).map(([k, v]) => (
            <li key={k}>
              <Id>{k}</Id>: {v}
            </li>
          ))}
        </ul>
      )}
      {e?.correlationId && (
        <small className="muted">
          ID <Id>{e.correlationId}</Id>
        </small>
      )}
      <div className="row">
        {onRetry && (
          <button type="button" onClick={onRetry}>
            {t('common.retry')}
          </button>
        )}
        {onReload && e?.isConflict && (
          <button type="button" onClick={onReload}>
            {t('common.reload')}
          </button>
        )}
      </div>
    </div>
  )
}

/** Load data, optionally polling. Keeps the last good data visible while refreshing. */
export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>, deps: unknown[], pollMs?: number) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const loadRef = useRef(load)
  loadRef.current = load
  const ctl = useRef<AbortController | null>(null)

  const reload = useCallback(async () => {
    ctl.current?.abort()
    const c = new AbortController()
    ctl.current = c
    setLoading(true)
    try {
      const d = await loadRef.current(c.signal)
      if (!c.signal.aborted) {
        setData(d)
        setError(null)
        setUpdatedAt(new Date())
      }
    } catch (e) {
      if ((e as Error).name === 'AbortError' || c.signal.aborted) return
      if (e instanceof ApiError && [401, 403].includes(e.status)) {
        setData(null)
        setUpdatedAt(null)
      }
      setError(e)
    } finally {
      if (!c.signal.aborted) setLoading(false)
    }
  }, [])

  useEffect(() => {
    reload()
    if (!pollMs) return () => ctl.current?.abort()
    const id = window.setInterval(() => {
      if (document.visibilityState === 'visible') reload()
    }, pollMs)
    return () => {
      window.clearInterval(id)
      ctl.current?.abort()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, pollMs, reload])

  return { data, error, loading, reload, updatedAt, setData }
}

function subscribeToHash(onChange: () => void) {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

// An auth change may render before the browser delivers its hashchange event.
export function useHashRoute(): [string, URLSearchParams] {
  const hash = useSyncExternalStore(subscribeToHash, () => window.location.hash)
  return useMemo(() => {
    const [path, query] = (hash.slice(1) || '/').split('?')
    return [path, new URLSearchParams(query)]
  }, [hash])
}

export function navigate(path: string, params?: Record<string, string | undefined>) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) if (v) q.set(k, v)
  const s = q.toString()
  window.location.hash = s ? `${path}?${s}` : path
}

export function useAreaName() {
  const { lang } = useI18n()
  return useCallback((a: { name: string; name_ar?: string | null } | null | undefined) =>
    a ? (lang === 'ar' && a.name_ar ? a.name_ar : a.name) : '—', [lang])
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  )
}
