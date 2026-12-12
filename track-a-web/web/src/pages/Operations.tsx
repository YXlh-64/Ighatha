import { useMemo, useState } from 'react'
import { ArrowRight, Filter, MapPinOff, RefreshCw, X } from 'lucide-react'
import { api } from '../api'
import {
  Empty,
  ErrorBox,
  Field,
  Id,
  Loading,
  SeverityBadge,
  StateBadge,
  UserText,
  useAreaName,
  useLoad,
} from '../components'
import { useI18n } from '../i18n'
import type { Analytics, Area, IncidentDetail, Me } from '../types'
import RequestMap, { located, type Point, type RequestPoint } from './RequestMap'

const priorities = ['critical', 'high', 'normal', 'unreviewed']
const statuses = ['RECEIVED', 'TRIAGED', 'ASSIGNED', 'ACCEPTED', 'IN_PROGRESS', 'RESOLVED', 'CANCELLED']
const defaults = {
  priority: '',
  state: 'OPEN',
  type: '',
  date: '',
  category: '',
  area: '',
  unassigned: false,
  active: false,
}
const empty: Point[] = []

async function locations<T extends Point>(kind: string, org: string, signal: AbortSignal) {
  const items = new Map<string, T>()
  for (let offset = 0; ; offset += 100) {
    const page = await api.get<{ items: T[]; more: boolean }>('/geography', { kind, offset, org_id: org }, signal)
    page.items.forEach((p) => items.set(p.id, p))
    if (!page.more) return Array.from(items.values())
  }
}

function localDate(value: string) {
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}

function Detail({ id, close }: { id: string; close: () => void }) {
  const { t, fmtTime } = useI18n()
  const areaName = useAreaName()
  const detail = useLoad((s) => api.get<IncidentDetail>('/incidents/' + id, undefined, s), [id], 20000)
  const d = detail.data
  const closed = d && ['RESOLVED', 'CANCELLED'].includes(d.state)
  const active = d?.tasks.filter((a) =>
    ['assigned', 'accepted', 'in_progress', 'reassign_requested'].includes(a.state),
  )
  return (
    <section className="pin-detail" aria-label={t('map.selection')}>
      <button className="secondary dismiss" aria-label={t('site.close')} onClick={close}>
        <X size={18} />
      </button>
      <ErrorBox error={detail.error} onRetry={detail.reload} />
      {!d && detail.loading && <Loading />}
      {d && !detail.error && (
        <>
          <h3>
            <Id>{d.public_ref}</Id>
          </h3>
          <div className="row">
            <strong>{t('map.' + d.type)}</strong>
            <StateBadge state={d.state} />
            <SeverityBadge
              severity={d.reviewed_severity ?? d.reported_severity}
              reviewed={!!d.reviewed_severity}
            />
          </div>
          <p className="small">
            {t('map.submitted')} · <Id>{fmtTime(d.source_created_at ?? d.arrived_at)}</Id>
          </p>
          {d.area && <strong>{areaName(d.area)} </strong>}
          {d.landmark && <UserText text={d.landmark} as="span" />}
          <p className="small">
            {d.lat != null && d.lon != null ? (
              <Id>
                {d.lat}, {d.lon} {d.accuracy_m != null && ' ±' + d.accuracy_m + ' m'}
              </Id>
            ) : (
              t('geo.noFix')
            )}
          </p>
          <h4>{t('det.needs')}</h4>
          <UserText text={d.original_text} />
          {d.needs
            .filter((n) => n.review_status !== 'rejected')
            .map((n) => (
              <div key={n.id}>
                {t('cat.' + n.category, n.category)} · <bdi>{n.original_label}</bdi>{' '}
                <Id>
                  {n.quantity} {n.unit}
                </Id>
              </div>
            ))}
          <h4>{t('det.tasks')}</h4>
          {!active?.length
            ? t('inbox.unassigned')
            : active.map((a) => (
                <div key={a.id}>
                  <bdi>{a.assignee_name}</bdi> · {t('task.' + a.state)}
                </div>
              ))}
          <a className="btn" href={'#/incidents/' + id}>
            {t(
              closed
                ? 'map.detail'
                : d.needs_review
                  ? 'det.triage'
                  : !active?.length
                    ? 'det.assign'
                    : 'map.detail',
            )}{' '}
            <ArrowRight className="forward" size={17} />
          </a>
        </>
      )}
    </section>
  )
}

export default function Operations({ org, me }: { org: string; me: Me }) {
  const { t, fmtTime } = useI18n()
  const areaName = useAreaName()
  const [filter, setFilter] = useState(defaults)
  const [selection, setSelection] = useState('')
  const [expanded, setExpanded] = useState(false)
  const [sites, setSites] = useState(true)
  const [assessments, setAssessments] = useState(true)
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const stockAccess = org
    ? me.warehouse_orgs.includes(org)
    : me.warehouse_orgs.some((id) => me.coordinator_orgs.includes(id))
  const feed = useLoad(
    async (signal) => {
      const [cases, warehouses, observations] = await Promise.all([
        locations<RequestPoint>('case', org, signal),
        locations<Point>('warehouse', org, signal),
        locations<Point>('area', org, signal),
      ])
      return { cases, warehouses, observations }
    },
    [org],
    30000,
  )
  const totals = useLoad(
    async (signal) => {
      const [summary, offers, transfers, stock] = await Promise.all([
        api.get<Analytics>('/dashboard/summary', { org_id: org }, signal),
        api.get<{ total: number }>(
          '/donations',
          { view: 'incoming', queue: 'review', org_id: org, limit: 1 },
          signal,
        ),
        api.get<{ pending_transfers: number }>('/dashboard/operations', { org_id: org }, signal),
        stockAccess ? api.get<{ id: string; org_id: string }[]>('/warehouses', undefined, signal) : [],
      ])
      const alerts = await Promise.all(
        stock
          .filter((w) => (org ? w.org_id === org : me.coordinator_orgs.includes(w.org_id)))
          .map((w) => api.get<unknown[]>('/warehouses/' + w.id + '/alerts', undefined, signal)),
      )
      return {
        summary,
        offers: offers.total,
        transfers: transfers.pending_transfers,
        alerts: alerts.flat().length,
      }
    },
    [org, stockAccess],
    30000,
  )

  const rows = useMemo(() => {
    const open = (r: RequestPoint) => r.state !== 'RESOLVED' && r.state !== 'CANCELLED'
    const result = (feed.data?.cases ?? []).filter(
      (p) =>
        (!filter.priority || (p.severity ?? 'unreviewed') === filter.priority) &&
        (!filter.state || (filter.state === 'OPEN' ? open(p) : p.state === filter.state)) &&
        (!filter.area || p.area_id === filter.area) &&
        (!filter.category || p.categories.includes(filter.category)) &&
        (!filter.type || p.type === filter.type) &&
        (!filter.date || localDate(p.submitted) === filter.date) &&
        (!filter.unassigned || !p.assigned) &&
        (!filter.active || p.missions > 0),
    )
    const rank = (p: RequestPoint) => priorities.indexOf(p.severity ?? 'unreviewed')
    return result.sort(
      (a, b) =>
        rank(a) - rank(b) || Number(a.assigned) - Number(b.assigned) || a.submitted.localeCompare(b.submitted),
    )
  }, [feed.data, filter])
  const overlays = useMemo(() => {
    const inArea = (p: Point) => !filter.area || p.area_id === filter.area
    return {
      sites: feed.data?.warehouses.filter(inArea) ?? empty,
      observations:
        feed.data?.observations
          .filter(inArea)
          .map((p) => ({ ...p, label: areaName(areas.data?.find((a) => a.id === p.id)) })) ?? empty,
    }
  }, [feed.data, filter.area, areas.data, areaName])
  const all = feed.data?.cases ?? []
  const open = all.filter((r) => !['RESOLVED', 'CANCELLED'].includes(r.state))
  const selected = rows.find((r) => r.id === selection)
  const summary = totals.data?.summary
  const metrics = [
    { key: 'sos', value: open.filter((r) => r.type === 'SOS').length, patch: { type: 'SOS' }, active: filter.type === 'SOS' },
    {
      key: 'critical',
      value: open.filter((r) => r.severity === 'critical').length,
      patch: { priority: 'critical' },
      active: filter.priority === 'critical',
    },
    {
      key: 'unassigned',
      value: open.filter((r) => !r.assigned).length,
      patch: { unassigned: true },
      active: filter.unassigned,
    },
    {
      key: 'active_missions',
      value: all.reduce((sum, r) => sum + r.missions, 0),
      patch: { state: '', active: true },
      active: filter.active,
    },
  ]
  const hasCustomFilter = JSON.stringify(filter) !== JSON.stringify(defaults)
  function change(patch: Partial<typeof defaults>) {
    setSelection('')
    setFilter({ ...filter, ...patch })
  }
  function select(id: string) {
    setSelection(id)
    requestAnimationFrame(() => {
      const list = document.querySelector('.request-list')
      const row = list?.querySelector<HTMLElement>('[aria-pressed=true]')
      if (row && list) list.scrollTop = row.offsetTop
      if (window.innerWidth <= 850) document.querySelector('.pin-detail')?.scrollIntoView({ block: 'nearest' })
    })
  }
  function refresh() {
    feed.reload()
    totals.reload()
    areas.reload()
  }
  return (
    <section className="operations crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('map.title')}</h1>
          <p>
            {t('crd.ops.subtitle')} · {t('common.updated')} ·{' '}
            <Id>{feed.updatedAt ? fmtTime(feed.updatedAt.toISOString()) : '—'}</Id>
          </p>
        </div>
        <div className="adm-page-actions">
          <button className="adm-btn adm-btn-secondary adm-btn-sm" disabled={feed.loading} onClick={refresh}>
            <RefreshCw size={15} className={feed.loading ? 'crd-spin' : ''} />
            {t('common.refresh')}
          </button>
        </div>
      </header>
      <ErrorBox error={feed.error || areas.error} onRetry={refresh} />
      {feed.loading && !feed.data && <Loading />}
      {feed.data && !feed.error && (
        <>
          <div className="metrics crd-ops-metrics">
            {metrics.map((m) => (
              <button
                key={m.key}
                type="button"
                aria-pressed={m.active}
                className={`crd-ops-kpi ${m.active ? 'is-active' : ''} ${m.value > 0 && (m.key === 'sos' || m.key === 'critical') ? 'is-alert' : m.value > 0 && m.key === 'unassigned' ? 'is-warn' : ''}`}
                onClick={() => change(m.active ? defaults : { ...defaults, ...m.patch })}
              >
                <span className="crd-ops-kpi-label">{t('op.' + m.key)}</span>
                <strong>{m.value}</strong>
              </button>
            ))}
          </div>

          {totals.data && summary && (
            <div className="crd-ops-queue-strip" aria-label={t('space.list')}>
              <span className="crd-ops-strip-title">{t('space.list')}</span>
              <div className="crd-ops-strip-links">
                <a href="#/coverage">
                  <span>{t('space.open')}</span>
                  <b>
                    {summary.outstanding.reduce((sum, row) => sum + row.lines, 0) +
                      summary.open_service_lines +
                      summary.unknown_quantity_lines}
                  </b>
                </a>
                <a href="#/contributions?queue=review">
                  <span>{t('space.review')}</span>
                  <b>{totals.data.offers}</b>
                </a>
                <a href="#/resources">
                  <span>{t('cov.availableVol')}</span>
                  <b>{summary.available_volunteers}</b>
                </a>
                <a href="#/families">
                  <span>{t('space.reach')}</span>
                  <b>{summary.reached_households}</b>
                </a>
                {stockAccess && (
                  <>
                    <a href="#/warehouse?section=alerts">
                      <span>{t('space.alerts')}</span>
                      <b>{totals.data.alerts}</b>
                    </a>
                    <a href="#/transfers">
                      <span>{t('space.pending')}</span>
                      <b>{totals.data.transfers}</b>
                    </a>
                  </>
                )}
              </div>
            </div>
          )}

          <div className="card adm-panel monitor">
            <div className="map-controls">
              <Field label={t('map.priority')}>
                <select value={filter.priority} onChange={(e) => change({ priority: e.target.value })}>
                  <option value="">{t('inbox.filter.all')}</option>
                  {priorities.map((p) => (
                    <option key={p} value={p}>
                      {t('sev.' + p)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t('inbox.filter.state')}>
                <select value={filter.state} onChange={(e) => change({ state: e.target.value })}>
                  <option value="">{t('inbox.filter.all')}</option>
                  <option value="OPEN">{t('inbox.filter.open')}</option>
                  {statuses.map((s) => (
                    <option key={s} value={s}>
                      {t('state.' + s)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t('inbox.filter.type')}>
                <select value={filter.type} onChange={(e) => change({ type: e.target.value })}>
                  <option value="">{t('inbox.filter.all')}</option>
                  {['SOS', 'AID', 'ASSESSMENT'].map((k) => (
                    <option key={k} value={k}>
                      {t('map.' + k)}
                    </option>
                  ))}
                </select>
              </Field>
              <button type="button" className="adm-btn adm-btn-secondary adm-btn-sm" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
                <Filter size={15} />
                {t('map.filters')}
                {Object.values({ ...filter, priority: '', state: '', type: '' }).filter(Boolean).length || ''}
              </button>
              {hasCustomFilter && (
                <button type="button" className="adm-btn adm-btn-ghost adm-btn-sm" onClick={() => change(defaults)}>
                  {t('map.reset')}
                </button>
              )}
            </div>
            {expanded && (
              <div className="map-controls advanced">
                <Field label={t('inbox.filter.area')}>
                  <select value={filter.area} onChange={(e) => change({ area: e.target.value })}>
                    <option value="">{t('inbox.filter.all')}</option>
                    {areas.data?.map((a) => (
                      <option value={a.id} key={a.id}>
                        {areaName(a)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label={t('map.category')}>
                  <select value={filter.category} onChange={(e) => change({ category: e.target.value })}>
                    <option value="">{t('inbox.filter.all')}</option>
                    {[...new Set(all.flatMap((p) => p.categories))].sort().map((k) => (
                      <option key={k} value={k}>
                        {t('cat.' + k, k)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label={t('map.date')}>
                  <input type="date" value={filter.date} onChange={(e) => change({ date: e.target.value })} />
                </Field>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={filter.unassigned}
                    onChange={(e) => change({ unassigned: e.target.checked })}
                  />
                  {t('map.unassigned')}
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={filter.active}
                    onChange={(e) => change({ active: e.target.checked })}
                  />
                  {t('map.mission')}
                </label>
              </div>
            )}
            <div className="map-layout">
              <RequestMap
                cases={rows}
                warehouses={sites ? overlays.sites : empty}
                areas={assessments ? overlays.observations : empty}
                selected={selected?.id}
                onSelect={select}
              />
              <aside className="map-queue">
                {selected && <Detail key={selected.id} id={selected.id} close={() => setSelection('')} />}
                <div className="queue-title">
                  {t('space.request')} · {rows.length}
                  <span className="muted small">
                    {t('map.noCoords')} · {rows.filter((p) => !located(p)).length}
                  </span>
                </div>
                <div className="request-list">
                  {!rows.length && <Empty text={t('space.noCases')} />}
                  {rows.map((p) => (
                    <button key={p.id} aria-pressed={p.id === selection} onClick={() => select(p.id)}>
                      <span className="row spread">
                        <strong>
                          <Id>{p.label}</Id>
                        </strong>
                        <SeverityBadge severity={p.severity} reviewed={p.reviewed} />
                      </span>
                      <span>
                        {!located(p) && <MapPinOff size={15} />} {t('map.' + p.type)} ·{' '}
                        <bdi>{p.landmark || areaName(areas.data?.find((a) => a.id === p.area_id))}</bdi>
                      </span>
                      <small>
                        {t('state.' + p.state)}
                        {!p.assigned &&
                          !['RESOLVED', 'CANCELLED'].includes(p.state) &&
                          ' · ' + t('inbox.unassigned')}
                      </small>
                    </button>
                  ))}
                </div>
              </aside>
            </div>
            <div className="legend row">
              <strong>{t('map.legend')}</strong>
              {priorities.map((s) => (
                <span key={s}>
                  <i className={s} />
                  {t('sev.' + s)}
                </span>
              ))}
              <span>
                <i className="active" />
                {t('map.active')}
              </span>
              <label className="check">
                <input type="checkbox" checked={sites} onChange={(e) => setSites(e.target.checked)} />◆{' '}
                {t('geo.warehouse')}
              </label>
              <label className="check">
                <input type="checkbox" checked={assessments} onChange={(e) => setAssessments(e.target.checked)} />
                <i className="observation" />
                {t('map.area')}
              </label>
            </div>
          </div>
        </>
      )}
      <ErrorBox error={totals.error} onRetry={refresh} />
    </section>
  )
}
