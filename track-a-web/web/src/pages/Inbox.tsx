import { Clock, RefreshCw } from 'lucide-react'
import { api } from '../api'
import {
  Empty,
  ErrorBox,
  Field,
  Flag,
  Id,
  Loading,
  navigate,
  SeverityBadge,
  StateBadge,
  useAreaName,
  useLoad,
  UserText,
} from '../components'
import { useI18n } from '../i18n'
import type { Area, InboxRow, Page } from '../types'

const STATES = ['OPEN', 'RECEIVED', 'TRIAGED', 'ASSIGNED', 'ACCEPTED', 'IN_PROGRESS', 'RESOLVED', 'CANCELLED']
const VIEWS = ['unassigned_urgent', 'partially_met', 'unknown_quantity']
const PAGE = 25

export default function Inbox({ params, org }: { params: URLSearchParams; org: string }) {
  const { t, fmtTime } = useI18n()
  const areaName = useAreaName()
  const filters = {
    area_id: params.get('area_id') ?? '',
    type: params.get('type') ?? '',
    state: params.get('state') ?? '',
    view: params.get('view') ?? '',
    item_id: params.get('item_id') ?? '',
    min_age_minutes: params.get('min_age_minutes') ?? '',
    needs_review: params.get('needs_review') ?? '',
    offset: params.get('offset') ?? '0',
  }
  const set = (patch: Partial<typeof filters>) => navigate('/inbox', { ...filters, offset: '0', ...patch })
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const list = useLoad(
    (s) => api.get<Page<InboxRow>>('/incidents', { ...filters, org_id: org, limit: PAGE }, s),
    [params.toString(), org],
    7000,
  )

  const offset = Number(filters.offset) || 0
  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('inbox.title')}</h1>
          <p className="crd-live-meta">
            <Clock size={13} aria-hidden="true" />
            {t('inbox.polling')} · {t('common.updated')}: {list.updatedAt ? fmtTime(list.updatedAt.toISOString()) : '—'}
          </p>
        </div>
        <div className="adm-page-actions">
          <button type="button" className="adm-btn adm-btn-secondary" onClick={list.reload}>
            <RefreshCw size={15} className={list.loading ? 'crd-spin' : ''} aria-hidden="true" />
            {t('common.refresh')}
          </button>
        </div>
      </header>

      <details className="queue-filters adm-panel crd-filter-panel" open={params.toString() ? true : undefined}>
        <summary className="crd-details-title">{t('map.filters')}</summary>
        <form className="filters crd-filters-grid" onSubmit={(e) => e.preventDefault()} aria-label="filters">
          <Field label={t('inbox.filter.area')}>
            <select value={filters.area_id} onChange={(e) => set({ area_id: e.target.value })}>
              <option value="">{t('inbox.filter.all')}</option>
              {(areas.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {areaName(a)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('inbox.filter.type')}>
            <select value={filters.type} onChange={(e) => set({ type: e.target.value })}>
              <option value="">{t('inbox.filter.all')}</option>
              <option value="SOS">SOS</option>
              <option value="AID">AID</option>
              <option value="ASSESSMENT">ASSESSMENT</option>
            </select>
          </Field>
          <Field label={t('inbox.filter.state')}>
            <select value={filters.state} onChange={(e) => set({ state: e.target.value })}>
              <option value="">{t('inbox.filter.all')}</option>
              {STATES.map((s) => (
                <option key={s} value={s}>
                  {s === 'OPEN' ? t('inbox.filter.open') : t(`state.${s}`)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('inbox.filter.view')}>
            <select value={filters.view} onChange={(e) => set({ view: e.target.value, item_id: '' })}>
              <option value="">{t('inbox.filter.all')}</option>
              {VIEWS.map((v) => (
                <option key={v} value={v}>
                  {t(`inbox.view.${v}`)}
                </option>
              ))}
              {filters.view === 'outstanding' && <option value="outstanding">{t('inbox.view.outstanding')}</option>}
            </select>
          </Field>
          <Field label={t('inbox.filter.age')}>
            <input
              type="number"
              min={0}
              inputMode="numeric"
              value={filters.min_age_minutes}
              onChange={(e) => set({ min_age_minutes: e.target.value })}
            />
          </Field>
          <label className="check crd-filter-check">
            <input
              type="checkbox"
              checked={filters.needs_review === 'true'}
              onChange={(e) => set({ needs_review: e.target.checked ? 'true' : '' })}
            />
            {t('inbox.filter.review')}
          </label>
        </form>
      </details>

      <ErrorBox error={list.error} onRetry={list.reload} />
      {!list.data && list.loading && <Loading />}
      {list.data && list.data.items.length === 0 && (
        <div className="adm-panel">
          <Empty text={t('inbox.empty')} />
        </div>
      )}
      {list.data && list.data.items.length > 0 && (
        <div className="adm-panel adm-panel-table">
          <div className="table-wrap adm-table-wrap">
            <table className="inbox adm-table">
              <thead>
                <tr>
                  <th scope="col">{t('inbox.col.severity')}</th>
                  <th scope="col">{t('inbox.col.request')}</th>
                  <th scope="col">{t('inbox.col.area')}</th>
                  <th scope="col">{t('inbox.col.source')}</th>
                  <th scope="col">{t('inbox.col.times')}</th>
                  <th scope="col">{t('inbox.col.state')}</th>
                  <th scope="col">{t('inbox.col.updated')}</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((r) => (
                  <tr key={r.id} className={r.severity && r.severity !== 'normal' && !r.assigned ? 'urgent' : ''}>
                    <td data-label={t('inbox.col.severity')}>
                      <SeverityBadge severity={r.severity} reviewed={r.severity_reviewed} />
                    </td>
                    <td data-label={t('inbox.col.request')}>
                      <a href={`#/incidents/${r.id}`} className="ref crd-case-link">
                        <Id>
                          {r.type} · {r.public_ref}
                        </Id>
                      </a>
                      <div className="crd-cell-sub">
                        <UserText as="span" text={r.summary} />
                      </div>
                      <div className="flags">
                        {r.needs_review && <Flag kind="review" />}
                        {r.needs_reconcile && <Flag kind="reconcile" />}
                        {r.stale && <Flag kind="stale" />}
                        {r.cancellation_status === 'requested' && <Flag kind="cancel" />}
                      </div>
                    </td>
                    <td data-label={t('inbox.col.area')}>
                      <strong>{areaName(r.area)}</strong>
                      {r.landmark && <UserText as="span" text={` · ${r.landmark}`} />}
                      <div className="small muted">{t(`loc.${r.location_quality}`)}</div>
                    </td>
                    <td data-label={t('inbox.col.source')}>
                      <span className="crd-source-pill">{t(`src.${r.source}`)}</span>
                    </td>
                    <td data-label={t('inbox.col.times')} className="small crd-nowrap">
                      <Id>{fmtTime(r.arrived_at)}</Id>
                      <br />
                      <Id>{fmtTime(r.source_created_at)}</Id>
                    </td>
                    <td data-label={t('inbox.col.state')}>
                      <StateBadge state={r.state} />
                      <div className="small muted">{r.assigned ? t('inbox.assigned') : t('inbox.unassigned')}</div>
                    </td>
                    <td data-label={t('inbox.col.updated')} className="small crd-nowrap">
                      <Id>{fmtTime(r.updated_at)}</Id>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {list.data && list.data.total > PAGE && (
        <nav className="row pager crd-pager" aria-label="pagination">
          <button
            type="button"
            className="adm-btn adm-btn-secondary adm-btn-sm"
            disabled={offset === 0}
            onClick={() => navigate('/inbox', { ...filters, offset: String(Math.max(0, offset - PAGE)) })}
          >
            {t('common.prev')}
          </button>
          <span className="muted small">
            <Id>
              {offset + 1}–{Math.min(offset + PAGE, list.data.total)}
            </Id>{' '}
            {t('common.of')} <Id>{list.data.total}</Id>
          </span>
          <button
            type="button"
            className="adm-btn adm-btn-secondary adm-btn-sm"
            disabled={offset + PAGE >= list.data.total}
            onClick={() => navigate('/inbox', { ...filters, offset: String(offset + PAGE) })}
          >
            {t('common.next')}
          </button>
        </nav>
      )}
    </section>
  )
}
