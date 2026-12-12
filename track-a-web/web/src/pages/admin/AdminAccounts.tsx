import { useMemo, useState } from 'react'
import {
  Check,
  Eye,
  Power,
  Search,
  Shield,
  ShieldOff,
  UserPlus,
  Users,
} from 'lucide-react'
import { api } from '../../api'
import { ErrorBox, Field, Id } from '../../components'
import { useI18n } from '../../i18n'
import type { Org } from '../../types'
import {
  AdminDrawer,
  ConfirmDialog,
  EmptyState,
  PageHeader,
  StatusBadge,
  TableSkeleton,
} from './AdminUi'
import type { AdminAccount, AdminMembership } from './types'

type AccountFilter = 'all' | 'active' | 'disabled' | 'admins'

type AccountAction =
  | { kind: 'toggleStatus'; account: AdminAccount; nextActive: boolean }
  | { kind: 'toggleAdmin'; account: AdminAccount; nextAdmin: boolean }
  | { kind: 'approveMembership'; account: AdminAccount; membership: AdminMembership }
  | { kind: 'revokeMembership'; account: AdminAccount; membership: AdminMembership; orgId: string }

export default function AdminAccounts({
  userId,
  accounts,
  orgs,
  loading,
  onMutate,
}: {
  userId: string
  accounts: AdminAccount[]
  orgs: Org[]
  loading: boolean
  onMutate: (message: string) => void
}) {
  const { t } = useI18n()
  const [filter, setFilter] = useState<AccountFilter>('all')
  const [search, setSearch] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [pendingAction, setPendingAction] = useState<AccountAction | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)

  const orgByName = useMemo(() => new Map(orgs.map((o) => [o.name, o.id])), [orgs])
  const approvedOrgs = useMemo(() => orgs.filter((o) => o.approved), [orgs])

  const counts = useMemo(() => {
    let active = 0
    let disabled = 0
    let admins = 0
    for (const a of accounts) {
      if (a.status === 'active') active += 1
      else disabled += 1
      if (a.is_admin) admins += 1
    }
    return { all: accounts.length, active, disabled, admins }
  }, [accounts])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return accounts.filter((a) => {
      if (filter === 'active' && a.status !== 'active') return false
      if (filter === 'disabled' && a.status === 'active') return false
      if (filter === 'admins' && !a.is_admin) return false
      if (!q) return true
      return `${a.display_name} ${a.login}`.toLowerCase().includes(q)
    })
  }, [accounts, filter, search])

  const selectedAccount = selectedId ? accounts.find((a) => a.id === selectedId) ?? null : null

  async function runAction() {
    if (!pendingAction) return
    setBusy(true)
    setErr(null)
    try {
      if (pendingAction.kind === 'toggleStatus') {
        await api.post(`/admin/accounts/${pendingAction.account.id}/access`, {
          active: pendingAction.nextActive,
          administrator: pendingAction.account.is_admin,
        })
        onMutate(
          (pendingAction.nextActive ? t('admin.acc.enabledToast') : t('admin.acc.disabledToast')).replace(
            '{name}',
            pendingAction.account.display_name,
          ),
        )
      } else if (pendingAction.kind === 'toggleAdmin') {
        await api.post(`/admin/accounts/${pendingAction.account.id}/access`, {
          active: pendingAction.account.status === 'active',
          administrator: pendingAction.nextAdmin,
        })
        onMutate(
          (pendingAction.nextAdmin ? t('admin.acc.promotedToast') : t('admin.acc.demotedToast')).replace(
            '{name}',
            pendingAction.account.display_name,
          ),
        )
      } else if (pendingAction.kind === 'approveMembership') {
        await api.post(`/admin/memberships/${pendingAction.membership.id}/approve`)
        onMutate(
          t('admin.mem.approvedToast')
            .replace('{name}', pendingAction.account.display_name)
            .replace('{org}', pendingAction.membership.org),
        )
      } else if (pendingAction.kind === 'revokeMembership') {
        await api.post(`/organizations/${pendingAction.orgId}/members/${pendingAction.membership.id}/revoke`)
        onMutate(
          t('admin.mem.revokedToast')
            .replace('{name}', pendingAction.account.display_name)
            .replace('{org}', pendingAction.membership.org),
        )
      }
      setPendingAction(null)
    } catch (error) {
      setErr(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="adm-view">
      <PageHeader title={t('admin.acc.title')} subtitle={t('admin.acc.subtitle')} />

      <ErrorBox error={err} />

      <div className="adm-toolbar">
        <div className="adm-search">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            dir="auto"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('admin.acc.searchPlaceholder')}
            aria-label={t('admin.find')}
          />
        </div>
        <div className="adm-pills" role="tablist" aria-label={t('admin.ui.filterStatus')}>
          {(
            [
              ['all', t('inbox.filter.all'), counts.all],
              ['active', t('admin.acc.active'), counts.active],
              ['disabled', t('admin.acc.disabled'), counts.disabled],
              ['admins', t('admin.acc.adminsOnly'), counts.admins],
            ] as const
          ).map(([key, label, count]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={filter === key}
              className={`adm-pill ${filter === key ? 'active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {label}
              <span className="adm-pill-count">{count}</span>
            </button>
          ))}
        </div>
      </div>

      <section className="adm-panel adm-panel-table">
        {loading && accounts.length === 0 ? (
          <TableSkeleton rows={6} cols={5} />
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={Users}
            title={search || filter !== 'all' ? t('admin.ui.noMatches') : t('admin.acc.emptyTitle')}
            description={search || filter !== 'all' ? t('admin.ui.adjustFilters') : t('admin.acc.emptyDesc')}
            action={
              (search || filter !== 'all') && (
                <button
                  type="button"
                  className="adm-btn adm-btn-secondary"
                  onClick={() => {
                    setSearch('')
                    setFilter('all')
                  }}
                >
                  {t('admin.ui.clearFilters')}
                </button>
              )
            }
          />
        ) : (
          <div className="adm-table-wrap">
            <table className="adm-table">
              <thead>
                <tr>
                  <th>{t('admin.acc.user')}</th>
                  <th>{t('admin.acc.platformAccess')}</th>
                  <th>{t('admin.ui.status')}</th>
                  <th>{t('admin.acc.memberships')}</th>
                  <th className="adm-col-actions">{t('admin.ui.action')}</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((a) => {
                  const isSelf = a.id === userId
                  const isActive = a.status === 'active'
                  const pendingCount = a.memberships.filter((m) => m.status === 'pending').length
                  return (
                    <tr key={a.id}>
                      <td>
                        <div className="adm-cell-stack">
                          <div className="adm-cell-row">
                            <strong className="adm-cell-primary">
                              <bdi>{a.display_name}</bdi>
                            </strong>
                            {isSelf && <StatusBadge tone="info">{t('admin.acc.you')}</StatusBadge>}
                          </div>
                          <span className="adm-muted-code">
                            <Id>@{a.login}</Id>
                          </span>
                        </div>
                      </td>
                      <td>
                        {a.is_admin ? (
                          <StatusBadge tone="info">{t('admin.role')}</StatusBadge>
                        ) : (
                          <span className="adm-cell-muted">{t('admin.acc.standardUser')}</span>
                        )}
                      </td>
                      <td>
                        <StatusBadge tone={isActive ? 'ok' : 'danger'}>
                          {isActive ? t('admin.acc.active') : t('admin.acc.disabled')}
                        </StatusBadge>
                      </td>
                      <td>
                        {a.memberships.length === 0 ? (
                          <span className="adm-cell-muted">{t('admin.acc.noMemberships')}</span>
                        ) : (
                          <div className="adm-chip-list">
                            {a.memberships.slice(0, 2).map((m) => (
                              <span key={m.id} className="adm-mini-chip">
                                <bdi>{m.org}</bdi> · {t('perm.' + m.role, m.role)}
                              </span>
                            ))}
                            {a.memberships.length > 2 && (
                              <span className="adm-mini-chip">+{a.memberships.length - 2}</span>
                            )}
                            {pendingCount > 0 && (
                              <StatusBadge tone="warn">
                                {pendingCount} {t('admin.pending').toLowerCase()}
                              </StatusBadge>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="adm-col-actions">
                        <div className="adm-row-actions">
                          <button
                            type="button"
                            className="adm-btn adm-btn-sm adm-btn-ghost"
                            onClick={() => setSelectedId(a.id)}
                          >
                            <Eye size={14} aria-hidden="true" />
                            {t('admin.ui.details')}
                          </button>
                          {!isSelf && (
                            <button
                              type="button"
                              className={`adm-btn adm-btn-sm ${isActive ? 'adm-btn-danger-ghost' : 'adm-btn-primary'}`}
                              onClick={() =>
                                setPendingAction({
                                  kind: 'toggleStatus',
                                  account: a,
                                  nextActive: !isActive,
                                })
                              }
                            >
                              <Power size={14} aria-hidden="true" />
                              {isActive ? t('admin.acc.disable') : t('admin.acc.enable')}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <AccountDetailDrawer
        account={selectedAccount}
        isSelf={selectedAccount?.id === userId}
        approvedOrgs={approvedOrgs}
        orgByName={orgByName}
        onClose={() => setSelectedId(null)}
        onAction={(action) => setPendingAction(action)}
        onAssigned={(msg) => onMutate(msg)}
      />

      <ConfirmDialog
        open={pendingAction !== null}
        title={
          pendingAction?.kind === 'toggleStatus'
            ? pendingAction.nextActive
              ? t('admin.acc.confirmEnableTitle')
              : t('admin.acc.confirmDisableTitle')
            : pendingAction?.kind === 'toggleAdmin'
              ? pendingAction.nextAdmin
                ? t('admin.acc.confirmGrantAdminTitle')
                : t('admin.acc.confirmRevokeAdminTitle')
              : pendingAction?.kind === 'approveMembership'
                ? t('admin.mem.confirmApproveTitle')
                : t('admin.mem.confirmRevokeTitle')
        }
        description={
          pendingAction?.kind === 'toggleStatus'
            ? (pendingAction.nextActive
                ? t('admin.acc.confirmEnableDesc')
                : t('admin.acc.confirmDisableDesc')
              ).replace('{name}', pendingAction.account.display_name)
            : pendingAction?.kind === 'toggleAdmin'
              ? (pendingAction.nextAdmin
                  ? t('admin.acc.confirmGrantAdminDesc')
                  : t('admin.acc.confirmRevokeAdminDesc')
                ).replace('{name}', pendingAction.account.display_name)
              : pendingAction?.kind === 'approveMembership'
                ? t('admin.mem.confirmApproveDesc')
                    .replace('{name}', pendingAction.account.display_name)
                    .replace('{org}', pendingAction.membership.org)
                : pendingAction?.kind === 'revokeMembership'
                  ? t('admin.mem.confirmRevokeDesc')
                      .replace('{name}', pendingAction.account.display_name)
                      .replace('{org}', pendingAction.membership.org)
                  : ''
        }
        warning={
          pendingAction?.kind === 'toggleStatus' && !pendingAction.nextActive
            ? t('admin.acc.disableSessionWarning')
            : pendingAction?.kind === 'toggleStatus' || pendingAction?.kind === 'toggleAdmin'
              ? t('admin.acc.accessSessionWarning')
              : undefined
        }
        confirmLabel={
          pendingAction?.kind === 'toggleStatus'
            ? pendingAction.nextActive
              ? t('admin.acc.enable')
              : t('admin.acc.disable')
            : pendingAction?.kind === 'toggleAdmin'
              ? pendingAction.nextAdmin
                ? t('admin.acc.grantAdmin')
                : t('admin.acc.revokeAdmin')
              : pendingAction?.kind === 'approveMembership'
                ? t('admin.approve')
                : t('perm.revoke')
        }
        tone={
          (pendingAction?.kind === 'toggleStatus' && !pendingAction.nextActive) ||
          (pendingAction?.kind === 'toggleAdmin' && !pendingAction.nextAdmin) ||
          pendingAction?.kind === 'revokeMembership'
            ? 'danger'
            : 'primary'
        }
        busy={busy}
        onConfirm={() => void runAction()}
        onClose={() => setPendingAction(null)}
      />
    </div>
  )
}

function AccountDetailDrawer({
  account,
  isSelf,
  approvedOrgs,
  orgByName,
  onClose,
  onAction,
  onAssigned,
}: {
  account: AdminAccount | null
  isSelf: boolean
  approvedOrgs: Org[]
  orgByName: Map<string, string>
  onClose: () => void
  onAction: (action: AccountAction) => void
  onAssigned: (message: string) => void
}) {
  const { t } = useI18n()
  const [orgId, setOrgId] = useState('')
  const [role, setRole] = useState<'volunteer' | 'coordinator' | 'warehouse_manager'>('volunteer')
  const [assigning, setAssigning] = useState(false)
  const [assignErr, setAssignErr] = useState<unknown>(null)

  async function assignRole(e: React.FormEvent) {
    e.preventDefault()
    if (!account || !orgId) return
    setAssigning(true)
    setAssignErr(null)
    try {
      await api.post(`/admin/accounts/${account.id}/membership`, { org_id: orgId, role })
      const orgName = approvedOrgs.find((o) => o.id === orgId)?.name ?? ''
      setOrgId('')
      onAssigned(
        t('admin.acc.assignedToast')
          .replace('{name}', account.display_name)
          .replace('{org}', orgName),
      )
    } catch (error) {
      setAssignErr(error)
    } finally {
      setAssigning(false)
    }
  }

  const isActive = account?.status === 'active'

  return (
    <AdminDrawer
      open={account !== null}
      title={account?.display_name ?? ''}
      subtitle={
        account && (
          <div className="adm-cell-row">
            <span className="adm-muted-code">
              <Id>@{account.login}</Id>
            </span>
            <StatusBadge tone={isActive ? 'ok' : 'danger'}>
              {isActive ? t('admin.acc.active') : t('admin.acc.disabled')}
            </StatusBadge>
            {account.is_admin && <StatusBadge tone="info">{t('admin.role')}</StatusBadge>}
          </div>
        )
      }
      onClose={onClose}
    >
      {account && (
        <div className="adm-drawer-stack">
          <section className="adm-drawer-section">
            <h3>{t('admin.acc.accessControl')}</h3>
            {isSelf ? (
              <p className="adm-panel-sub">{t('admin.acc.selfGuard')}</p>
            ) : (
              <>
                <p className="adm-panel-sub">{t('admin.acc.accessSessionWarning')}</p>
                <div className="adm-drawer-actions">
                  <button
                    type="button"
                    className={`adm-btn ${isActive ? 'adm-btn-danger-ghost' : 'adm-btn-primary'}`}
                    onClick={() =>
                      onAction({ kind: 'toggleStatus', account, nextActive: !isActive })
                    }
                  >
                    <Power size={15} aria-hidden="true" />
                    {isActive ? t('admin.acc.disable') : t('admin.acc.enable')}
                  </button>
                  <button
                    type="button"
                    className="adm-btn adm-btn-secondary"
                    onClick={() =>
                      onAction({ kind: 'toggleAdmin', account, nextAdmin: !account.is_admin })
                    }
                  >
                    {account.is_admin ? (
                      <ShieldOff size={15} aria-hidden="true" />
                    ) : (
                      <Shield size={15} aria-hidden="true" />
                    )}
                    {account.is_admin ? t('admin.acc.revokeAdmin') : t('admin.acc.grantAdmin')}
                  </button>
                </div>
              </>
            )}
          </section>

          <section className="adm-drawer-section">
            <h3>{t('admin.acc.memberships')}</h3>
            {account.memberships.length === 0 ? (
              <p className="adm-panel-sub">{t('admin.acc.noMembershipsDesc')}</p>
            ) : (
              <ul className="adm-list">
                {account.memberships.map((m) => {
                  const matchedOrgId = orgByName.get(m.org)
                  return (
                    <li key={m.id} className="adm-list-row">
                      <div className="adm-list-main">
                        <div className="adm-list-title">
                          <bdi>{m.org}</bdi>
                          <StatusBadge
                            tone={
                              m.status === 'approved' ? 'ok' : m.status === 'pending' ? 'warn' : 'danger'
                            }
                          >
                            {t('admin.' + m.status, m.status)}
                          </StatusBadge>
                        </div>
                        <span className="adm-list-meta">{t('perm.' + m.role, m.role)}</span>
                      </div>
                      {!isSelf && (
                        <div className="adm-list-actions">
                          {m.status !== 'approved' && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-primary"
                              onClick={() =>
                                onAction({ kind: 'approveMembership', account, membership: m })
                              }
                            >
                              <Check size={14} aria-hidden="true" />
                              {t('admin.approve')}
                            </button>
                          )}
                          {m.status === 'approved' && matchedOrgId && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-danger-ghost"
                              onClick={() =>
                                onAction({
                                  kind: 'revokeMembership',
                                  account,
                                  membership: m,
                                  orgId: matchedOrgId,
                                })
                              }
                            >
                              {t('perm.revoke')}
                            </button>
                          )}
                        </div>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
          </section>

          {!isSelf && (
            <section className="adm-drawer-section">
              <div className="adm-section-title">
                <UserPlus size={16} aria-hidden="true" />
                <h3>{t('perm.assign')}</h3>
              </div>
              <p className="adm-panel-sub">{t('admin.acc.assignSub')}</p>
              <ErrorBox error={assignErr} />
              <form className="adm-form" onSubmit={assignRole}>
                <Field label={t('admin.orgs')}>
                  <select required value={orgId} onChange={(e) => setOrgId(e.target.value)}>
                    <option value="">—</option>
                    {approvedOrgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label={t('perm.role')}>
                  <select
                    value={role}
                    onChange={(e) =>
                      setRole(e.target.value as 'volunteer' | 'coordinator' | 'warehouse_manager')
                    }
                  >
                    <option value="volunteer">{t('perm.volunteer')}</option>
                    <option value="coordinator">{t('perm.coordinator')}</option>
                    <option value="warehouse_manager">{t('perm.warehouse_manager')}</option>
                  </select>
                </Field>
                <button
                  type="submit"
                  className="adm-btn adm-btn-primary"
                  disabled={assigning || !orgId}
                >
                  {assigning ? t('common.loading') : t('perm.assign')}
                </button>
              </form>
            </section>
          )}
        </div>
      )}
    </AdminDrawer>
  )
}
