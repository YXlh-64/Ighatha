import { useState } from 'react'
import { Activity, Boxes, ChartColumn } from 'lucide-react'
import { api } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Analytics, Area, Me, Org } from '../types'
import Geography from './Geography'

function Stat({ label, value, href }: { label: string; value: number; href?: string }) {
  const body = (
    <>
      <span className="stat-label">{label}</span>
      <span className="stat-value">
        <Id>{value}</Id>
      </span>
    </>
  )
  return href ? (
    <a className="stat crd-cov-stat" href={href}>
      {body}
    </a>
  ) : (
    <div className="stat crd-cov-stat">{body}</div>
  )
}

export default function Coverage({ me }: { me: Me }) {
  const { t, lang, fmtTime } = useI18n()
  const [hours, setHours] = useState('')
  const [tab, setTab] = useState<'summary' | 'operations' | 'inventory'>('summary')
  const scope = me.coordinator_orgs.length === 1 ? me.coordinator_orgs[0] : ''
  const a = useLoad(
    (s) => api.get<Analytics>('/dashboard/summary', { hours, org_id: scope }, s),
    [hours, scope],
    10000,
  )
  const ar = lang === 'ar'
  if (!a.data) return a.error ? <ErrorBox error={a.error} onRetry={a.reload} /> : <Loading />
  const d = a.data
  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('cov.title')}</h1>
          <p className="crd-live-meta">
            {t('common.updated')}: <Id>{fmtTime(d.generated_at)}</Id>
          </p>
        </div>
        <div className="adm-page-actions">
          <Field label={t('cov.window')}>
            <select value={hours} onChange={(e) => setHours(e.target.value)}>
              <option value="">{t('cov.allTime')}</option>
              <option value="24">{t('cov.day')}</option>
              <option value="168">{t('cov.week')}</option>
            </select>
          </Field>
        </div>
      </header>
      <ErrorBox error={a.error} onRetry={a.reload} />

      <div className="crd-tabs" role="tablist" aria-label={t('cov.title')}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'summary'}
          className={`crd-tab ${tab === 'summary' ? 'is-active' : ''}`}
          onClick={() => setTab('summary')}
        >
          <ChartColumn size={15} aria-hidden="true" />
          <span>{t('cov.title')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'operations'}
          className={`crd-tab ${tab === 'operations' ? 'is-active' : ''}`}
          onClick={() => setTab('operations')}
        >
          <Activity size={15} aria-hidden="true" />
          <span>{t('op.title')}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'inventory'}
          className={`crd-tab ${tab === 'inventory' ? 'is-active' : ''}`}
          onClick={() => setTab('inventory')}
        >
          <Boxes size={15} aria-hidden="true" />
          <span>{t('cov.stock')}</span>
        </button>
      </div>

      {tab === 'summary' && (
        <div className="crd-stack" role="tabpanel">
          <div className="stats crd-cov-grid">
            <Stat label={t('cov.incidents')} value={d.distinct_incidents} href="#/inbox" />
            <Stat label={t('cov.open')} value={d.open_incidents} href="#/inbox?state=OPEN" />
            <Stat label={t('cov.urgent')} value={d.unassigned_urgent} href="#/inbox?view=unassigned_urgent" />
            <Stat label={t('cov.review')} value={d.awaiting_review} href="#/inbox?needs_review=true&state=OPEN" />
            <Stat label={t('cov.partial')} value={d.partially_met_needs} href="#/inbox?view=partially_met" />
            <Stat label={t('cov.deliveries')} value={d.confirmed_deliveries} />
            <Stat label={t('cov.unknownQty')} value={d.unknown_quantity_lines} href="#/inbox?view=unknown_quantity" />
            <Stat label={t('cov.services')} value={d.open_service_lines} />
            <Stat label={t('cov.households')} value={d.linked_households} />
          </div>

          <div className="adm-pulse">
            <span className="adm-pulse-title">{t('cov.resourcesNow')}</span>
            <div className="adm-pulse-items">
              <span>
                {t('cov.availableVol')}: <b><Id>{d.available_volunteers}</Id></b>
              </span>
              <span>
                {t('cov.registeredHH')}: <b><Id>{d.registered_households}</Id></b>
              </span>
              <span>
                {t('cov.reachedHH')}: <b><Id>{d.reached_households}</Id></b>
              </span>
              <span>
                {t('cov.verifiedHH')}: <b><Id>{d.verified_households}</Id></b>
              </span>
              <span>
                {t('cov.unreachedHH')}: <b><Id>{d.unreached_households}</Id></b>
              </span>
            </div>
          </div>

          <div className="cols">
            <div className="card adm-panel">
              <h2>{t('cov.outstanding')}</h2>
              {d.outstanding.length === 0 ? (
                <Empty />
              ) : (
                <div className="table-wrap">
                  <table className="compact adm-table" data-testid="outstanding">
                    <thead>
                      <tr>
                        <th>{t('plan.item')}</th>
                        <th>{t('inbox.filter.area')}</th>
                        <th>{t('det.need.still')}</th>
                        <th>{t('det.need.reserved')}</th>
                        <th>{t('det.need.open')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.outstanding.map((o) => (
                        <tr key={`${o.item_id}-${o.area_id}`}>
                          <td>
                            <a
                              className="crd-case-link"
                              href={`#/inbox?view=outstanding&item_id=${o.item_id}${o.area_id ? `&area_id=${o.area_id}` : ''}`}
                            >
                              {ar && o.item_ar ? o.item_ar : o.item}
                            </a>{' '}
                            <span className="muted small">({o.unit})</span>
                          </td>
                          <td>{(ar ? o.area_ar : o.area) ?? '—'}</td>
                          <td>
                            <strong className="crd-num-remaining">
                              <Id>{o.still_needed}</Id>
                            </strong>
                          </td>
                          <td>
                            <span className="crd-num-reserved">
                              <Id>{o.reserved}</Id>
                            </span>
                          </td>
                          <td>
                            <Id>{o.open_to_allocation}</Id>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
            <div className="card adm-panel">
              <h2>{t('cov.delivered')}</h2>
              {d.delivered_by_item.length === 0 ? (
                <Empty />
              ) : (
                <ul className="crd-simple-list" data-testid="delivered">
                  {d.delivered_by_item.map((x) => (
                    <li key={x.item}>
                      <span>
                        {ar && x.item_ar ? x.item_ar : x.item}:{' '}
                        <strong className="crd-num-delivered">
                          <Id>{x.quantity}</Id>
                        </strong>{' '}
                        {x.unit}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="crd-subblock">
                <h2>{t('cov.unassessed')}</h2>
                {d.unassessed_areas.length === 0 ? (
                  <Empty />
                ) : (
                  <ul className="crd-simple-list">
                    {d.unassessed_areas.map((x) => (
                      <li key={x.id}>
                        <span>
                          {ar ? x.name_ar : x.name}
                          {x.has_reports && <span className="muted small"> · {t('cov.hasReports')}</span>}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === 'operations' && (
        <div className="crd-stack" role="tabpanel">
          <OperationsReport me={me} hours={hours} />
        </div>
      )}

      {tab === 'inventory' && (
        <div className="crd-stack" role="tabpanel">
          <div className="card adm-panel adm-panel-table">
            <div className="table-wrap adm-table-wrap">
              <table className="adm-table">
                <caption className="crd-panel-pad" style={{ textAlign: 'start', fontWeight: 700 }}>
                  {t('cov.stock')}
                </caption>
                <thead>
                  <tr>
                    <th>{t('plan.item')}</th>
                    {(['available', 'reserved', 'expired', 'quarantined', 'expires_soon', 'in_transit'] as const).map(
                      (k) => (
                        <th key={k}>{t('cov.' + k)}</th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {d.inventory.map((row) => (
                    <tr key={row.item}>
                      <th>
                        {ar ? row.item_ar : row.item} ({row.unit})
                      </th>
                      {(['available', 'reserved', 'expired', 'quarantined', 'expires_soon', 'in_transit'] as const).map(
                        (k) => (
                          <td key={k}>
                            <Id>{row[k]}</Id>
                          </td>
                        ),
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!d.inventory.length && (
              <div className="crd-panel-pad">
                <Empty />
              </div>
            )}
          </div>
          <Geography org={scope} />
        </div>
      )}
    </section>
  )
}

type Operations = {
  sos: number
  critical: number
  unassigned: number
  active_missions: number
  completed_missions: number
  assigned_volunteers: number
  response_minutes: number | null
  delivery_minutes: number | null
  pending_transfers: number
  stocked_offers: number
  received: { item: string; item_ar: string; unit: string; received: number; accepted: number }[]
}
function OperationsReport({ me, hours }: { me: Me; hours: string }) {
  const { t, lang } = useI18n()
  const [org, setOrg] = useState(me.coordinator_orgs.length === 1 ? me.coordinator_orgs[0] : '')
  const [area, setArea] = useState('')
  const [category, setCategory] = useState('')
  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const report = useLoad(
    (s) =>
      api.get<Operations>(
        '/dashboard/operations',
        {
          org_id: org || undefined,
          area_id: area || undefined,
          category: category || undefined,
          hours: Number(hours) || undefined,
        },
        s,
      ),
    [org, area, category, hours],
    15000,
  )
  return (
    <div className="card adm-panel">
      <div className="cols">
        <Field label={t('admin.orgs')}>
          <select value={org} onChange={(e) => setOrg(e.target.value)}>
            {me.coordinator_orgs.length > 1 && <option value="">—</option>}
            {orgs.data
              ?.filter((o) => me.coordinator_orgs.includes(o.id))
              .map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
          </select>
        </Field>
        <Field label={t('req.area')}>
          <select value={area} onChange={(e) => setArea(e.target.value)}>
            <option value="">—</option>
            {areas.data?.map((a) => (
              <option key={a.id} value={a.id}>
                {lang === 'ar' ? a.name_ar : a.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('req.category')}>
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">—</option>
            {['water', 'food', 'shelter', 'health', 'hygiene', 'clothing', 'transport', 'education', 'livelihood', 'other'].map(
              (c) => (
                <option value={c} key={c}>
                  {t('cat.' + c)}
                </option>
              ),
            )}
          </select>
        </Field>
      </div>
      <ErrorBox error={report.error || areas.error || orgs.error} onRetry={report.reload} />
      {report.data && (
        <>
          <dl className="stats crd-cov-subgrid">
            {(
              [
                'sos',
                'critical',
                'unassigned',
                'active_missions',
                'completed_missions',
                'assigned_volunteers',
                'response_minutes',
                'delivery_minutes',
                'pending_transfers',
                'stocked_offers',
              ] as const
            ).map((k) => (
              <div key={k} className="stat crd-cov-stat">
                <dt className="stat-label">{t('op.' + k)}</dt>
                <dd className="stat-value" style={{ margin: 0 }}>
                  {report.data![k] ?? '—'}
                </dd>
              </div>
            ))}
          </dl>
          <div className="crd-subblock">
            <h3>{t('op.donations')}</h3>
            {report.data.received.length === 0 ? (
              <Empty />
            ) : (
              <ul className="crd-simple-list">
                {report.data.received.map((r) => (
                  <li key={r.item + r.unit}>
                    {lang === 'ar' ? r.item_ar : r.item} · {t('con.received')} {r.received} · {t('con.acceptedQty')}{' '}
                    {r.accepted} {t('unit.' + r.unit, r.unit)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </div>
  )
}
