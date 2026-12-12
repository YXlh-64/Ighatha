import { useEffect, useMemo, useState } from 'react'
import { Check, Eye, Search, UserCheck } from 'lucide-react'
import { api } from '../../api'
import { ErrorBox, Id } from '../../components'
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
import { flattenMemberships, type AdminAccount, type FlattenedMembership } from './types'

type MemFilter = 'pending' | 'approved' | 'revoked' | 'all'

type MemAction =
  | { kind: 'approve'; item: FlattenedMembership }
  | { kind: 'revoke'; item: FlattenedMembership }

export default function AdminMemberships({
  userId,
  accounts,
  orgs,
  loading,
  initialFilter,
  onMutate,
}: {
  userId: string
  accounts: AdminAccount[]
  orgs: Org[]
  loading: boolean
  initialFilter?: string
  onMutate: (message: string) => void
}) {
  const { t } = useI18n()
  const [filter, setFilter] = useState<MemFilter>(() =>
    initialFilter === 'all' ||
    initialFilter === 'approved' ||
    initialFilter === 'revoked' ||
    initialFilter === 'pending'
      ? initialFilter
      : 'pending',
  )
  const [roleFilter, setRoleFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<FlattenedMembership | null>(null)
  const [pendingAction, setPendingAction] = useState<MemAction | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)

  useEffect(() => {
    if (
      initialFilter === 'pending' ||
      initialFilter === 'approved' ||
      initialFilter === 'revoked' ||
      initialFilter === 'all'
    ) {
      setFilter(initialFilter)
    }
  }, [initialFilter])

  const all = useMemo(() => flattenMemberships(accounts, orgs), [accounts, orgs])

  const counts = useMemo(() => {
    const c = { all: all.length, pending: 0, approved: 0, revoked: 0 }
    for (const m of all) {
      if (m.status === 'pending') c.pending += 1
      else if (m.status === 'approved') c.approved += 1
      else if (m.status === 'revoked') c.revoked += 1
    }
    return c
  }, [all])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return all.filter((m) => {
      if (filter !== 'all' && m.status !== filter) return false
      if (roleFilter !== 'all' && m.role !== roleFilter) return false
      if (!q) return true
      return `${m.userName} ${m.userLogin} ${m.orgName}`.toLowerCase().includes(q)
    })
  }, [all, filter, roleFilter, search])

  const selectedCurrent = selected ? all.find((m) => m.id === selected.id) ?? selected : null
  const selectedAccount = selectedCurrent
    ? accounts.find((a) => a.id === selectedCurrent.userId) ?? null
    : null

  async function runAction() {
    if (!pendingAction) return
    setBusy(true)
    setErr(null)
    try {
      if (pendingAction.kind === 'approve') {
        await api.post(`/admin/memberships/${pendingAction.item.id}/approve`)
        onMutate(
          t('admin.mem.approvedToast')
            .replace('{name}', pendingAction.item.userName)
            .replace('{org}', pendingAction.item.orgName),
        )
      } else if (pendingAction.kind === 'revoke' && pendingAction.item.orgId) {
        await api.post(
          `/organizations/${pendingAction.item.orgId}/members/${pendingAction.item.id}/revoke`,
        )
        onMutate(
          t('admin.mem.revokedToast')
            .replace('{name}', pendingAction.item.userName)
            .replace('{org}', pendingAction.item.orgName),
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
      <PageHeader title={t('admin.mem.title')} subtitle={t('admin.mem.subtitle')} />

      <ErrorBox error={err} />

      <div className="adm-toolbar">
        <div className="adm-search">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            dir="auto"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('admin.mem.searchPlaceholder')}
            aria-label={t('admin.mem.searchPlaceholder')}
          />
        </div>
        <select
          className="adm-select"
          aria-label={t('perm.role')}
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
        >
          <option value="all">{t('admin.mem.allRoles')}</option>
          <option value="coordinator">{t('perm.coordinator')}</option>
          <option value="warehouse_manager">{t('perm.warehouse_manager')}</option>
          <option value="volunteer">{t('perm.volunteer')}</option>
        </select>
        <div className="adm-pills" role="tablist" aria-label={t('admin.ui.filterStatus')}>
          {(
            [
              ['pending', t('admin.pending'), counts.pending],
              ['approved', t('admin.approved'), counts.approved],
              ['revoked', t('admin.revoked'), counts.revoked],
              ['all', t('inbox.filter.all'), counts.all],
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
          <TableSkeleton rows={5} cols={5} />
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={UserCheck}
            title={
              filter === 'pending' && !search && roleFilter === 'all'
                ? t('admin.mem.noPendingTitle')
                : t('admin.ui.noMatches')
            }
            description={
              filter === 'pending' && !search && roleFilter === 'all'
                ? t('admin.mem.noPendingDesc')
                : t('admin.ui.adjustFilters')
            }
            action={
              filter === 'pending' && counts.all > 0 && !search && roleFilter === 'all' ? (
                <button type="button" className="adm-btn adm-btn-secondary" onClick={() => setFilter('all')}>
                  {t('admin.mem.viewAllMemberships')}
                </button>
              ) : (
                (search || roleFilter !== 'all' || filter !== 'all') && (
                  <button
                    type="button"
                    className="adm-btn adm-btn-secondary"
                    onClick={() => {
                      setSearch('')
                      setRoleFilter('all')
                      setFilter('all')
                    }}
                  >
                    {t('admin.ui.clearFilters')}
                  </button>
                )
              )
            }
          />
        ) : (
          <div className="adm-table-wrap">
            <table className="adm-table">
              <thead>
                <tr>
                  <th>{t('admin.acc.user')}</th>
                  <th>{t('space.org')}</th>
                  <th>{t('perm.role')}</th>
                  <th>{t('admin.ui.status')}</th>
                  <th className="adm-col-actions">{t('admin.ui.action')}</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((m) => {
                  const isSelf = m.userId === userId
                  return (
                    <tr key={m.id} className={m.status === 'pending' ? 'adm-row-pending' : undefined}>
                      <td>
                        <div className="adm-cell-stack">
                          <div className="adm-cell-row">
                            <strong className="adm-cell-primary">
                              <bdi>{m.userName}</bdi>
                            </strong>
                            {m.userStatus !== 'active' && (
                              <StatusBadge tone="danger">{t('admin.acc.disabled')}</StatusBadge>
                            )}
                          </div>
                          <span className="adm-muted-code">
                            <Id>@{m.userLogin}</Id>
                          </span>
                        </div>
                      </td>
                      <td>
                        <bdi>{m.orgName}</bdi>
                      </td>
                      <td>{t('perm.' + m.role, m.role)}</td>
                      <td>
                        <StatusBadge
                          tone={
                            m.status === 'approved' ? 'ok' : m.status === 'pending' ? 'warn' : 'danger'
                          }
                        >
                          {t('admin.' + m.status, m.status)}
                        </StatusBadge>
                      </td>
                      <td className="adm-col-actions">
                        <div className="adm-row-actions">
                          <button
                            type="button"
                            className="adm-btn adm-btn-sm adm-btn-ghost"
                            onClick={() => setSelected(m)}
                          >
                            <Eye size={14} aria-hidden="true" />
                            {t('admin.ui.details')}
                          </button>
                          {!isSelf && m.status !== 'approved' && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-primary"
                              onClick={() => setPendingAction({ kind: 'approve', item: m })}
                            >
                              <Check size={14} aria-hidden="true" />
                              {t('admin.approve')}
                            </button>
                          )}
                          {!isSelf && m.status === 'approved' && m.orgId && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-danger-ghost"
                              onClick={() => setPendingAction({ kind: 'revoke', item: m })}
                            >
                              {t('perm.revoke')}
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

      <AdminDrawer
        open={selectedCurrent !== null}
        title={selectedCurrent?.userName ?? ''}
        subtitle={
          selectedCurrent && (
            <div className="adm-cell-row">
              <span className="adm-muted-code">
                <Id>@{selectedCurrent.userLogin}</Id>
              </span>
              <StatusBadge
                tone={
                  selectedCurrent.status === 'approved'
                    ? 'ok'
                    : selectedCurrent.status === 'pending'
                      ? 'warn'
                      : 'danger'
                }
              >
                {t('admin.' + selectedCurrent.status, selectedCurrent.status)}
              </StatusBadge>
            </div>
          )
        }
        onClose={() => setSelected(null)}
      >
        {selectedCurrent && (
          <div className="adm-drawer-stack">
            <dl className="adm-dl">
              <div>
                <dt>{t('space.org')}</dt>
                <dd>
                  <bdi>{selectedCurrent.orgName}</bdi>
                </dd>
              </div>
              <div>
                <dt>{t('perm.role')}</dt>
                <dd>{t('perm.' + selectedCurrent.role, selectedCurrent.role)}</dd>
              </div>
              <div>
                <dt>{t('admin.acc.accountStatus')}</dt>
                <dd>
                  <StatusBadge tone={selectedCurrent.userStatus === 'active' ? 'ok' : 'danger'}>
                    {selectedCurrent.userStatus === 'active'
                      ? t('admin.acc.active')
                      : t('admin.acc.disabled')}
                  </StatusBadge>
                </dd>
              </div>
              <div>
                <dt>{t('admin.ui.recordId')}</dt>
                <dd>
                  <Id>{selectedCurrent.id}</Id>
                </dd>
              </div>
            </dl>

            {selectedCurrent.userId !== userId && (
              <div className="adm-drawer-actions">
                {selectedCurrent.status !== 'approved' && (
                  <button
                    type="button"
                    className="adm-btn adm-btn-primary"
                    onClick={() => setPendingAction({ kind: 'approve', item: selectedCurrent })}
                  >
                    <Check size={15} aria-hidden="true" />
                    {t('admin.approve')}
                  </button>
                )}
                {selectedCurrent.status === 'approved' && selectedCurrent.orgId && (
                  <button
                    type="button"
                    className="adm-btn adm-btn-danger-ghost"
                    onClick={() => setPendingAction({ kind: 'revoke', item: selectedCurrent })}
                  >
                    {t('perm.revoke')}
                  </button>
                )}
              </div>
            )}

            {selectedAccount && selectedAccount.memberships.length > 1 && (
              <section className="adm-drawer-section">
                <h3>{t('admin.mem.otherMemberships')}</h3>
                <ul className="adm-list">
                  {selectedAccount.memberships
                    .filter((m) => m.id !== selectedCurrent.id)
                    .map((m) => (
                      <li key={m.id} className="adm-list-row">
                        <div className="adm-list-main">
                          <div className="adm-list-title">
                            <bdi>{m.org}</bdi>
                          </div>
                          <span className="adm-list-meta">{t('perm.' + m.role, m.role)}</span>
                        </div>
                        <StatusBadge
                          tone={
                            m.status === 'approved' ? 'ok' : m.status === 'pending' ? 'warn' : 'danger'
                          }
                        >
                          {t('admin.' + m.status, m.status)}
                        </StatusBadge>
                      </li>
                    ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </AdminDrawer>

      <ConfirmDialog
        open={pendingAction !== null}
        title={
          pendingAction?.kind === 'approve'
            ? t('admin.mem.confirmApproveTitle')
            : t('admin.mem.confirmRevokeTitle')
        }
        description={
          pendingAction
            ? (pendingAction.kind === 'approve'
                ? t('admin.mem.confirmApproveDesc')
                : t('admin.mem.confirmRevokeDesc')
              )
                .replace('{name}', pendingAction.item.userName)
                .replace('{org}', pendingAction.item.orgName)
            : ''
        }
        warning={
          pendingAction?.kind === 'revoke' ? t('admin.mem.revokeWarning') : undefined
        }
        confirmLabel={pendingAction?.kind === 'approve' ? t('admin.approve') : t('perm.revoke')}
        tone={pendingAction?.kind === 'approve' ? 'primary' : 'danger'}
        busy={busy}
        onConfirm={() => void runAction()}
        onClose={() => setPendingAction(null)}
      />
    </div>
  )
}
