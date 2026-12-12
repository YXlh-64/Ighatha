import { useState } from 'react'
import { api } from '../api'
import { ErrorBox, navigate, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Org, Page } from '../types'
import AdminAccounts from './admin/AdminAccounts'
import AdminAssociations from './admin/AdminAssociations'
import AdminAudit from './admin/AdminAudit'
import AdminMemberships from './admin/AdminMemberships'
import AdminOverview from './admin/AdminOverview'
import { ConfirmDialog, ToastBanner } from './admin/AdminUi'
import type { AdminAccount, AdminOverviewData, AdminSection, AuditRow } from './admin/types'

function resolveSection(raw: string | null): AdminSection {
  switch (raw) {
    case 'associations':
    case 'applications':
    case 'permissions':
      return 'associations'
    case 'accounts':
      return 'accounts'
    case 'memberships':
      return 'memberships'
    case 'audit':
      return 'audit'
    default:
      return 'overview'
  }
}

type QuickConfirm =
  | { kind: 'org'; org: Org }
  | { kind: 'membership'; id: string; label: string }

export default function Admin({ userId, params }: { userId: string; params: URLSearchParams }) {
  const { t } = useI18n()
  const section = resolveSection(params.get('section'))
  const filterParam = params.get('filter') ?? undefined

  const orgs = useLoad((s) => api.get<Org[]>('/admin/organizations', undefined, s), [])
  const accounts = useLoad((s) => api.get<AdminAccount[]>('/admin/accounts', undefined, s), [])
  const overview = useLoad((s) => api.get<AdminOverviewData>('/admin/overview', undefined, s), [])
  const recentAudit = useLoad((s) => api.get<Page<AuditRow>>('/admin/audit', { limit: 10, offset: 0 }, s), [])

  const [toast, setToast] = useState<{ tone: 'ok' | 'error' | 'info'; message: string } | null>(null)
  const [quickConfirm, setQuickConfirm] = useState<QuickConfirm | null>(null)
  const [quickBusy, setQuickBusy] = useState(false)
  const [quickErr, setQuickErr] = useState<unknown>(null)

  const refreshAll = () => {
    orgs.reload()
    accounts.reload()
    overview.reload()
    recentAudit.reload()
  }

  const handleMutate = (message: string) => {
    setToast({ tone: 'ok', message })
    refreshAll()
  }

  const goTo = (nextSection: string, filter?: string) => {
    if (nextSection === 'overview') {
      navigate('/admin')
    } else {
      navigate('/admin', { section: nextSection, filter })
    }
  }

  async function runQuickConfirm() {
    if (!quickConfirm) return
    setQuickBusy(true)
    setQuickErr(null)
    try {
      if (quickConfirm.kind === 'org') {
        await api.post(`/admin/organizations/${quickConfirm.org.id}/approve`)
        handleMutate(t('admin.org.approvedToast').replace('{name}', quickConfirm.org.name))
      } else {
        await api.post(`/admin/memberships/${quickConfirm.id}/approve`)
        handleMutate(t('admin.mem.approvedSimpleToast').replace('{label}', quickConfirm.label))
      }
      setQuickConfirm(null)
    } catch (e) {
      setQuickErr(e)
    } finally {
      setQuickBusy(false)
    }
  }

  const topError = quickErr || orgs.error || accounts.error || overview.error || recentAudit.error
  const loading = orgs.loading || accounts.loading || overview.loading

  return (
    <section className="administration adm-root">
      {toast && (
        <ToastBanner tone={toast.tone} message={toast.message} onDismiss={() => setToast(null)} />
      )}
      <ErrorBox error={topError} onRetry={refreshAll} />

      {section === 'overview' && (
        <AdminOverview
          userId={userId}
          orgs={orgs.data ?? []}
          accounts={accounts.data ?? []}
          overview={overview.data}
          auditItems={recentAudit.data?.items ?? []}
          loading={loading}
          onRefresh={refreshAll}
          onNavigate={goTo}
          onQuickApproveOrg={(org) => setQuickConfirm({ kind: 'org', org })}
          onQuickApproveMembership={(id, label) => setQuickConfirm({ kind: 'membership', id, label })}
        />
      )}

      {section === 'associations' && (
        <AdminAssociations
          userId={userId}
          orgs={orgs.data ?? []}
          loading={orgs.loading}
          initialFilter={filterParam}
          onMutate={handleMutate}
        />
      )}

      {section === 'accounts' && (
        <AdminAccounts
          userId={userId}
          accounts={accounts.data ?? []}
          orgs={orgs.data ?? []}
          loading={accounts.loading}
          onMutate={handleMutate}
        />
      )}

      {section === 'memberships' && (
        <AdminMemberships
          userId={userId}
          accounts={accounts.data ?? []}
          orgs={orgs.data ?? []}
          loading={accounts.loading}
          initialFilter={filterParam}
          onMutate={handleMutate}
        />
      )}

      {section === 'audit' && <AdminAudit />}

      <ConfirmDialog
        open={quickConfirm !== null}
        title={
          quickConfirm?.kind === 'org' ? t('org.approve') : t('admin.mem.confirmApproveTitle')
        }
        description={
          quickConfirm?.kind === 'org'
            ? t('admin.org.confirmApproveDesc').replace('{name}', quickConfirm.org.name)
            : quickConfirm
              ? t('admin.mem.confirmApproveSimple').replace('{label}', quickConfirm.label)
              : ''
        }
        confirmLabel={t('admin.approve')}
        tone="primary"
        busy={quickBusy}
        onConfirm={() => void runQuickConfirm()}
        onClose={() => setQuickConfirm(null)}
      />
    </section>
  )
}
