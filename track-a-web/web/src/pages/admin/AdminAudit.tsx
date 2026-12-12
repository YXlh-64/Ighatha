import { useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight, Eye, History, RefreshCw, Search, Shield } from 'lucide-react'
import { api } from '../../api'
import { ErrorBox, Id, useLoad } from '../../components'
import { useI18n } from '../../i18n'
import type { Page } from '../../types'
import { AdminDrawer, EmptyState, PageHeader, StatusBadge, TableSkeleton } from './AdminUi'
import { auditCategory, type AuditRow } from './types'

type CategoryFilter = 'all' | 'organization' | 'account' | 'membership' | 'other'

export default function AdminAudit() {
  const { t, fmtTime } = useI18n()
  const [limit, setLimit] = useState(25)
  const [offset, setOffset] = useState(0)
  const [category, setCategory] = useState<CategoryFilter>('all')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<AuditRow | null>(null)

  const audit = useLoad(
    (s) => api.get<Page<AuditRow>>('/admin/audit', { limit, offset }, s),
    [limit, offset],
  )

  const items = useMemo(() => audit.data?.items ?? [], [audit.data])
  const total = audit.data?.total ?? 0

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return items.filter((row) => {
      if (category !== 'all' && auditCategory(row.action) !== category) return false
      if (!q) return true
      const label = t('admin.act.' + row.action, row.action)
      const hay = `${row.actor} ${row.action} ${label} ${row.object_type} ${row.object_id ?? ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [items, category, search, t])

  const start = total === 0 ? 0 : offset + 1
  const end = Math.min(offset + items.length, total)
  const hasPrev = offset > 0
  const hasNext = offset + limit < total

  function toneFor(action: string): 'ok' | 'warn' | 'danger' | 'info' | 'neutral' {
    if (action.includes('approve') || action.includes('assign') || action.includes('register')) return 'ok'
    if (action.includes('suspend') || action.includes('reject') || action.includes('revoke')) return 'danger'
    if (action.includes('access') || action.includes('responsibilities')) return 'warn'
    return 'info'
  }

  return (
    <div className="adm-view">
      <PageHeader
        title={t('admin.audit.title')}
        subtitle={t('admin.audit.subtitle')}
        actions={
          <button
            type="button"
            className="adm-btn adm-btn-secondary"
            onClick={audit.reload}
            disabled={audit.loading}
          >
            <RefreshCw size={15} className={audit.loading ? 'adm-spin' : undefined} aria-hidden="true" />
            {t('common.refresh')}
          </button>
        }
      />

      <ErrorBox error={audit.error} onRetry={audit.reload} />

      <div className="adm-toolbar">
        <div className="adm-search">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            dir="auto"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('admin.audit.searchPlaceholder')}
            aria-label={t('admin.audit.searchPlaceholder')}
          />
        </div>
        <select
          className="adm-select"
          aria-label={t('admin.audit.pageSize')}
          value={limit}
          onChange={(e) => {
            setLimit(Number(e.target.value))
            setOffset(0)
          }}
        >
          <option value={25}>25 / {t('admin.audit.perPage')}</option>
          <option value={50}>50 / {t('admin.audit.perPage')}</option>
          <option value={100}>100 / {t('admin.audit.perPage')}</option>
        </select>
        <div className="adm-pills" role="tablist" aria-label={t('admin.audit.categoryFilter')}>
          {(
            [
              ['all', t('inbox.filter.all')],
              ['organization', t('admin.nav.associations')],
              ['account', t('admin.nav.accounts')],
              ['membership', t('admin.nav.memberships')],
              ['other', t('condition.other')],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={category === key}
              className={`adm-pill ${category === key ? 'active' : ''}`}
              onClick={() => setCategory(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <section className="adm-panel adm-panel-table">
        {audit.loading && !audit.data ? (
          <TableSkeleton rows={8} cols={5} />
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={History}
            title={search || category !== 'all' ? t('admin.ui.noMatches') : t('admin.audit.emptyTitle')}
            description={search || category !== 'all' ? t('admin.ui.adjustFilters') : t('admin.audit.emptyDesc')}
            action={
              (search || category !== 'all') && (
                <button
                  type="button"
                  className="adm-btn adm-btn-secondary"
                  onClick={() => {
                    setSearch('')
                    setCategory('all')
                  }}
                >
                  {t('admin.ui.clearFilters')}
                </button>
              )
            }
          />
        ) : (
          <>
            <div className="adm-table-wrap">
              <table className="adm-table">
                <thead>
                  <tr>
                    <th>{t('admin.audit.timestamp')}</th>
                    <th>{t('admin.audit.actor')}</th>
                    <th>{t('admin.audit.event')}</th>
                    <th>{t('admin.audit.object')}</th>
                    <th className="adm-col-actions">{t('admin.ui.action')}</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((r, i) => (
                    <tr key={`${r.at}-${r.action}-${r.object_id ?? i}`}>
                      <td className="adm-cell-nowrap">
                        <Id>{fmtTime(r.at)}</Id>
                      </td>
                      <td>
                        <strong className="adm-cell-primary">
                          <Id>{r.actor}</Id>
                        </strong>
                      </td>
                      <td>
                        <div className="adm-cell-stack">
                          <div className="adm-cell-row">
                            <StatusBadge tone={toneFor(r.action)}>
                              {t('admin.act.' + r.action, r.action)}
                            </StatusBadge>
                            {r.has_reason && (
                              <span className="adm-mini-chip">{t('admin.audit.reasonLogged')}</span>
                            )}
                          </div>
                          <span className="adm-muted-code">
                            <Id>{r.action}</Id>
                          </span>
                        </div>
                      </td>
                      <td>
                        <div className="adm-cell-stack">
                          <span className="adm-cell-text">{r.object_type}</span>
                          <span className="adm-muted-code">
                            <Id>
                              {r.object_id ? r.object_id.slice(0, 8) : '—'}
                              {r.version != null ? ` · v${r.version}` : ''}
                            </Id>
                          </span>
                        </div>
                      </td>
                      <td className="adm-col-actions">
                        <button
                          type="button"
                          className="adm-btn adm-btn-sm adm-btn-ghost"
                          onClick={() => setSelected(r)}
                        >
                          <Eye size={14} aria-hidden="true" />
                          {t('admin.ui.inspect')}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <footer className="adm-pager">
              <span className="adm-pager-info">
                {t('admin.audit.showing')
                  .replace('{start}', String(start))
                  .replace('{end}', String(end))
                  .replace('{total}', String(total))}
              </span>
              <div className="adm-row-actions">
                <button
                  type="button"
                  className="adm-btn adm-btn-sm adm-btn-secondary"
                  disabled={!hasPrev || audit.loading}
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                >
                  <ChevronLeft size={15} className="forward" aria-hidden="true" />
                  {t('common.prev')}
                </button>
                <button
                  type="button"
                  className="adm-btn adm-btn-sm adm-btn-secondary"
                  disabled={!hasNext || audit.loading}
                  onClick={() => setOffset(offset + limit)}
                >
                  {t('common.next')}
                  <ChevronRight size={15} className="forward" aria-hidden="true" />
                </button>
              </div>
            </footer>
          </>
        )}
      </section>

      <AdminDrawer
        open={selected !== null}
        title={selected ? t('admin.act.' + selected.action, selected.action) : ''}
        subtitle={
          selected && (
            <span className="adm-muted-code">
              <Id>{selected.action}</Id>
            </span>
          )
        }
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="adm-drawer-stack">
            <dl className="adm-dl">
              <div>
                <dt>{t('admin.audit.timestamp')}</dt>
                <dd>
                  <Id>{fmtTime(selected.at)}</Id>
                </dd>
              </div>
              <div>
                <dt>{t('admin.audit.actor')}</dt>
                <dd>
                  <Id>{selected.actor}</Id>
                </dd>
              </div>
              <div>
                <dt>{t('admin.audit.objectType')}</dt>
                <dd>{selected.object_type}</dd>
              </div>
              <div>
                <dt>{t('admin.audit.objectId')}</dt>
                <dd>
                  <Id>{selected.object_id ?? '—'}</Id>
                </dd>
              </div>
              <div>
                <dt>{t('admin.audit.version')}</dt>
                <dd>
                  <Id>{selected.version != null ? `v${selected.version}` : '—'}</Id>
                </dd>
              </div>
              <div>
                <dt>{t('common.reason')}</dt>
                <dd>
                  {selected.has_reason ? (
                    <StatusBadge tone="info">{t('admin.audit.reasonLogged')}</StatusBadge>
                  ) : (
                    t('common.none')
                  )}
                </dd>
              </div>
            </dl>
            <div className="adm-callout adm-callout-info">
              <Shield size={17} aria-hidden="true" />
              <span>{t('admin.audit.sanitizedNote')}</span>
            </div>
          </div>
        )}
      </AdminDrawer>
    </div>
  )
}
