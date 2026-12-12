import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Clock,
  History,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  Users,
} from 'lucide-react'
import { Id } from '../../components'
import { useI18n } from '../../i18n'
import type { Org } from '../../types'
import { EmptyState, PageHeader, StatSkeleton, StatusBadge } from './AdminUi'
import {
  flattenMemberships,
  orgStatus,
  type AdminAccount,
  type AdminOverviewData,
  type AuditRow,
} from './types'

export default function AdminOverview({
  userId,
  orgs,
  accounts,
  overview,
  auditItems,
  loading,
  onRefresh,
  onNavigate,
  onQuickApproveOrg,
  onQuickApproveMembership,
}: {
  userId: string
  orgs: Org[]
  accounts: AdminAccount[]
  overview: AdminOverviewData | null
  auditItems: AuditRow[]
  loading: boolean
  onRefresh: () => void
  onNavigate: (section: string, filter?: string) => void
  onQuickApproveOrg: (org: Org) => void
  onQuickApproveMembership: (membershipId: string, label: string) => void
}) {
  const { t, fmtTime } = useI18n()

  const approvedOrgs = orgs.filter((o) => o.approved)
  const pendingOrgs = orgs.filter((o) => orgStatus(o) === 'pending')
  const suspendedOrgs = orgs.filter((o) => orgStatus(o) === 'suspended' || orgStatus(o) === 'rejected')

  const activeAccounts = accounts.filter((a) => a.status === 'active')
  const disabledAccounts = accounts.filter((a) => a.status !== 'active')
  const adminAccounts = accounts.filter((a) => a.is_admin)

  const memberships = flattenMemberships(accounts, orgs)
  const pendingMemberships = memberships.filter((m) => m.status === 'pending')

  const pendingTotal = pendingOrgs.length + pendingMemberships.length

  const sortedOrgs = [...orgs].sort((a, b) => {
    const score = (o: Org) => (orgStatus(o) === 'pending' ? 0 : o.approved ? 1 : 2)
    return score(a) - score(b) || a.name.localeCompare(b.name)
  })

  return (
    <div className="adm-view">
      <PageHeader
        title={t('admin.ov.title')}
        subtitle={t('admin.ov.subtitle')}
        actions={
          <button type="button" className="adm-btn adm-btn-secondary" onClick={onRefresh} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'adm-spin' : undefined} aria-hidden="true" />
            {t('common.refresh')}
          </button>
        }
      />

      {loading && orgs.length === 0 && accounts.length === 0 ? (
        <StatSkeleton count={4} />
      ) : (
        <section className="adm-stats" aria-label={t('admin.ov.metricsLabel')}>
          <button type="button" className="adm-stat" onClick={() => onNavigate('associations')}>
            <div className="adm-stat-top">
              <span className="adm-stat-label">{t('admin.ov.totalAssociations')}</span>
              <Building2 size={17} className="adm-stat-icon" aria-hidden="true" />
            </div>
            <strong className="adm-stat-value">{orgs.length}</strong>
            <span className="adm-stat-meta">
              {approvedOrgs.length} {t('admin.approved').toLowerCase()}
              {suspendedOrgs.length > 0 ? ` · ${suspendedOrgs.length} ${t('admin.ov.inactive')}` : ''}
            </span>
          </button>

          <button
            type="button"
            className={`adm-stat ${pendingOrgs.length > 0 ? 'adm-stat-attention' : ''}`}
            onClick={() => onNavigate('associations', 'pending')}
          >
            <div className="adm-stat-top">
              <span className="adm-stat-label">{t('admin.ov.pendingAssociations')}</span>
              <Clock size={17} className="adm-stat-icon" aria-hidden="true" />
            </div>
            <strong className="adm-stat-value">{pendingOrgs.length}</strong>
            <span className="adm-stat-meta">
              {pendingOrgs.length > 0 ? t('admin.ov.needsReview') : t('admin.ov.allReviewed')}
            </span>
          </button>

          <button type="button" className="adm-stat" onClick={() => onNavigate('accounts')}>
            <div className="adm-stat-top">
              <span className="adm-stat-label">{t('admin.ov.totalAccounts')}</span>
              <Users size={17} className="adm-stat-icon" aria-hidden="true" />
            </div>
            <strong className="adm-stat-value">{accounts.length}</strong>
            <span className="adm-stat-meta">
              {activeAccounts.length} {t('admin.acc.active').toLowerCase()} · {disabledAccounts.length}{' '}
              {t('admin.acc.disabled').toLowerCase()}
              {adminAccounts.length > 0 ? ` · ${adminAccounts.length} ${t('admin.ov.adminsShort')}` : ''}
            </span>
          </button>

          <button
            type="button"
            className={`adm-stat ${pendingMemberships.length > 0 ? 'adm-stat-attention' : ''}`}
            onClick={() => onNavigate('memberships', 'pending')}
          >
            <div className="adm-stat-top">
              <span className="adm-stat-label">{t('admin.ov.pendingMemberships')}</span>
              <UserCheck size={17} className="adm-stat-icon" aria-hidden="true" />
            </div>
            <strong className="adm-stat-value">{pendingMemberships.length}</strong>
            <span className="adm-stat-meta">
              {pendingMemberships.length > 0 ? t('admin.ov.awaitingApproval') : t('admin.ov.queueClear')}
            </span>
          </button>
        </section>
      )}

      {overview && (
        <div className="adm-pulse" aria-label={t('admin.ov.platformPulse')}>
          <span className="adm-pulse-title">{t('admin.ov.platformPulse')}</span>
          <div className="adm-pulse-items">
            <span>
              {t('admin.households')}: <b>{overview.households ?? 0}</b>
            </span>
            <span>
              {t('admin.active_cases')}: <b>{overview.active_cases ?? 0}</b>
            </span>
            <span>
              {t('admin.completed_tasks')}: <b>{overview.completed_tasks ?? 0}</b>
            </span>
          </div>
        </div>
      )}

      <div className="adm-ov-grid">
        <section className="adm-panel">
          <div className="adm-panel-head">
            <div>
              <h2>{t('admin.ov.attentionTitle')}</h2>
              <p className="adm-panel-sub">
                {pendingTotal > 0
                  ? t('admin.ov.attentionCount').replace('{n}', String(pendingTotal))
                  : t('admin.ov.attentionEmptySub')}
              </p>
            </div>
            {pendingTotal > 0 && <StatusBadge tone="warn">{pendingTotal}</StatusBadge>}
          </div>

          {pendingTotal === 0 ? (
            <EmptyState
              icon={CheckCircle2}
              title={t('admin.ov.caughtUp')}
              description={t('admin.ov.caughtUpDesc')}
            />
          ) : (
            <ul className="adm-list">
              {pendingOrgs.slice(0, 5).map((org) => (
                <li key={`org-${org.id}`} className="adm-list-row">
                  <div className="adm-list-main">
                    <div className="adm-list-title">
                      <Building2 size={15} aria-hidden="true" />
                      <bdi>{org.name}</bdi>
                      <StatusBadge tone="warn">{t('org.pending')}</StatusBadge>
                    </div>
                    <span className="adm-list-meta">{t('admin.ov.associationApplication')}</span>
                  </div>
                  <div className="adm-list-actions">
                    <button
                      type="button"
                      className="adm-btn adm-btn-sm adm-btn-primary"
                      onClick={() => onQuickApproveOrg(org)}
                    >
                      {t('admin.approve')}
                    </button>
                    <button
                      type="button"
                      className="adm-btn adm-btn-sm adm-btn-ghost"
                      onClick={() => onNavigate('associations', 'pending')}
                    >
                      {t('admin.ui.review')}
                    </button>
                  </div>
                </li>
              ))}
              {pendingMemberships.slice(0, 6).map((m) => (
                <li key={`mem-${m.id}`} className="adm-list-row">
                  <div className="adm-list-main">
                    <div className="adm-list-title">
                      <UserCheck size={15} aria-hidden="true" />
                      <bdi>{m.userName}</bdi>
                      <span className="adm-muted-code">
                        <Id>@{m.userLogin}</Id>
                      </span>
                    </div>
                    <span className="adm-list-meta">
                      <bdi>{m.orgName}</bdi> · {t('perm.' + m.role, m.role)}
                    </span>
                  </div>
                  <div className="adm-list-actions">
                    {m.userId !== userId && (
                      <button
                        type="button"
                        className="adm-btn adm-btn-sm adm-btn-primary"
                        onClick={() => onQuickApproveMembership(m.id, `${m.userName} (${m.orgName})`)}
                      >
                        {t('admin.approve')}
                      </button>
                    )}
                    <button
                      type="button"
                      className="adm-btn adm-btn-sm adm-btn-ghost"
                      onClick={() => onNavigate('memberships', 'pending')}
                    >
                      {t('admin.ui.review')}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="adm-panel">
          <div className="adm-panel-head">
            <div>
              <h2>{t('admin.ov.recentActivity')}</h2>
              <p className="adm-panel-sub">{t('admin.ov.recentActivitySub')}</p>
            </div>
            <button type="button" className="adm-link-btn" onClick={() => onNavigate('audit')}>
              {t('admin.ov.viewAllAudit')}
              <ArrowRight size={14} className="forward" aria-hidden="true" />
            </button>
          </div>

          {auditItems.length === 0 ? (
            <EmptyState
              icon={History}
              title={t('admin.audit.emptyTitle')}
              description={t('admin.audit.emptyDesc')}
            />
          ) : (
            <ol className="adm-activity">
              {auditItems.slice(0, 7).map((row, idx) => (
                <li key={`${row.at}-${row.action}-${idx}`} className="adm-activity-item">
                  <span className="adm-activity-dot" aria-hidden="true" />
                  <div className="adm-activity-body">
                    <div className="adm-activity-line">
                      <strong className="adm-activity-actor">
                        <Id>{row.actor}</Id>
                      </strong>
                      <span className="adm-activity-action">{t('admin.act.' + row.action, row.action)}</span>
                    </div>
                    <div className="adm-activity-meta">
                      <Id>
                        {row.object_type}
                        {row.object_id ? ` · ${row.object_id.slice(0, 8)}` : ''}
                      </Id>
                      <span>·</span>
                      <time>{fmtTime(row.at)}</time>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      <section className="adm-panel">
        <div className="adm-panel-head">
          <div>
            <h2>{t('admin.ov.associationsSnapshot')}</h2>
            <p className="adm-panel-sub">{t('admin.ov.associationsSnapshotSub')}</p>
          </div>
          <button type="button" className="adm-link-btn" onClick={() => onNavigate('associations')}>
            {t('admin.ov.manageAssociations')}
            <ArrowRight size={14} className="forward" aria-hidden="true" />
          </button>
        </div>

        {sortedOrgs.length === 0 ? (
          <EmptyState
            icon={ShieldAlert}
            title={t('admin.org.emptyTitle')}
            description={t('admin.org.emptyDesc')}
          />
        ) : (
          <div className="adm-table-wrap">
            <table className="adm-table">
              <thead>
                <tr>
                  <th>{t('org.name')}</th>
                  <th>{t('admin.ui.status')}</th>
                  <th>{t('admin.ui.type')}</th>
                  <th className="adm-col-actions">{t('admin.ui.action')}</th>
                </tr>
              </thead>
              <tbody>
                {sortedOrgs.slice(0, 6).map((org) => {
                  const st = orgStatus(org)
                  return (
                    <tr key={org.id}>
                      <td>
                        <strong className="adm-cell-primary">
                          <bdi>{org.name}</bdi>
                        </strong>
                      </td>
                      <td>
                        <StatusBadge tone={st === 'approved' ? 'ok' : st === 'pending' ? 'warn' : 'danger'}>
                          {t('org.' + st, st)}
                        </StatusBadge>
                      </td>
                      <td className="adm-cell-muted">
                        {org.is_default_intake ? t('admin.org.defaultIntake') : t('admin.org.partnerAssociation')}
                      </td>
                      <td className="adm-col-actions">
                        <button
                          type="button"
                          className="adm-btn adm-btn-sm adm-btn-ghost"
                          onClick={() => onNavigate('associations')}
                        >
                          {t('admin.ui.inspect')}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
