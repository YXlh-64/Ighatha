import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Info, X, type LucideIcon } from 'lucide-react'
import { useI18n } from '../../i18n'

export type BadgeTone = 'ok' | 'warn' | 'danger' | 'info' | 'neutral'

export function StatusBadge({ tone, children }: { tone: BadgeTone; children: ReactNode }) {
  return (
    <span className={`adm-badge adm-badge-${tone}`}>
      <span className="adm-badge-dot" aria-hidden="true" />
      {children}
    </span>
  )
}

export function ToastBanner({
  tone,
  message,
  onDismiss,
}: {
  tone: 'ok' | 'error' | 'info'
  message: string
  onDismiss: () => void
}) {
  const { t } = useI18n()
  const Icon = tone === 'ok' ? CheckCircle2 : tone === 'error' ? AlertTriangle : Info
  return (
    <div className={`adm-toast adm-toast-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      <Icon size={18} aria-hidden="true" />
      <span>{message}</span>
      <button type="button" className="adm-icon-btn" aria-label={t('admin.ui.close')} onClick={onDismiss}>
        <X size={16} />
      </button>
    </div>
  )
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: LucideIcon
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="adm-empty">
      <div className="adm-empty-icon" aria-hidden="true">
        <Icon size={24} />
      </div>
      <h3>{title}</h3>
      {description && <p>{description}</p>}
      {action && <div className="adm-empty-action">{action}</div>}
    </div>
  )
}

export function StatSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="adm-stats" aria-busy="true">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="adm-stat adm-skeleton-card">
          <div className="adm-skel adm-skel-sm" />
          <div className="adm-skel adm-skel-lg" />
          <div className="adm-skel adm-skel-md" />
        </div>
      ))}
    </div>
  )
}

export function TableSkeleton({ rows = 5, cols = 4 }: { rows?: number; cols?: number }) {
  return (
    <div className="adm-table-skeleton" aria-busy="true">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="adm-skel-row">
          {Array.from({ length: cols }).map((__, c) => (
            <div key={c} className="adm-skel adm-skel-cell" />
          ))}
        </div>
      ))}
    </div>
  )
}

export interface ConfirmDialogProps {
  open: boolean
  title: string
  description: string
  warning?: string
  confirmLabel: string
  tone?: 'primary' | 'danger'
  requireReason?: boolean
  reasonLabel?: string
  reasonPlaceholder?: string
  busy?: boolean
  onConfirm: (reason: string) => void
  onClose: () => void
}

export function ConfirmDialog({
  open,
  title,
  description,
  warning,
  confirmLabel,
  tone = 'primary',
  requireReason = false,
  reasonLabel,
  reasonPlaceholder,
  busy = false,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  const { t } = useI18n()
  const ref = useRef<HTMLDialogElement>(null)
  const [reason, setReason] = useState('')

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open) {
      setReason('')
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [open])

  if (!open) return <dialog ref={ref} className="adm-modal" />

  const disabled = busy || (requireReason && !reason.trim())

  return (
    <dialog
      ref={ref}
      className="adm-modal"
      aria-labelledby="adm-confirm-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) onClose()
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose()
      }}
    >
      <div className="adm-modal-panel">
        <div className="adm-modal-head">
          <h2 id="adm-confirm-title">{title}</h2>
          <button type="button" className="adm-icon-btn" aria-label={t('admin.ui.close')} disabled={busy} onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="adm-modal-body">
          <p>{description}</p>
          {warning && (
            <div className="adm-callout adm-callout-warn">
              <AlertTriangle size={17} aria-hidden="true" />
              <span>{warning}</span>
            </div>
          )}
          {requireReason && (
            <label className="field">
              <span className="field-label">{reasonLabel ?? t('common.reason')}</span>
              <textarea
                rows={3}
                maxLength={300}
                value={reason}
                placeholder={reasonPlaceholder}
                onChange={(e) => setReason(e.target.value)}
                required
              />
              <span className="field-hint">{reason.trim().length}/300</span>
            </label>
          )}
        </div>
        <div className="adm-modal-foot">
          <button type="button" className="adm-btn adm-btn-ghost" disabled={busy} onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className={`adm-btn ${tone === 'danger' ? 'adm-btn-danger' : 'adm-btn-primary'}`}
            disabled={disabled}
            onClick={() => onConfirm(reason.trim())}
          >
            {busy ? t('common.loading') : confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  )
}

export function AdminDrawer({
  open,
  title,
  subtitle,
  onClose,
  children,
}: {
  open: boolean
  title: string
  subtitle?: ReactNode
  onClose: () => void
  children: ReactNode
}) {
  const { t } = useI18n()
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open) {
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [open])

  if (!open) return <dialog ref={ref} className="adm-drawer" />

  return (
    <dialog
      ref={ref}
      className="adm-drawer"
      aria-labelledby="adm-drawer-title"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="adm-drawer-panel">
        <header className="adm-drawer-head">
          <div>
            <h2 id="adm-drawer-title">{title}</h2>
            {subtitle && <div className="adm-drawer-sub">{subtitle}</div>}
          </div>
          <button type="button" className="adm-icon-btn" aria-label={t('admin.ui.close')} onClick={onClose}>
            <X size={18} />
          </button>
        </header>
        <div className="adm-drawer-body">{children}</div>
      </div>
    </dialog>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string
  subtitle: string
  actions?: ReactNode
}) {
  return (
    <header className="adm-page-head">
      <div className="adm-page-head-text">
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {actions && <div className="adm-page-actions">{actions}</div>}
    </header>
  )
}
