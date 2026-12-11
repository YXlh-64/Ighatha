import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Analytics } from '../types'

function Stat({ label, value, href }: { label: string; value: number; href?: string }) {
  const body = (
    <>
      <span className="stat-value">
        <Id>{value}</Id>
      </span>
      <span className="stat-label">{label}</span>
    </>
  )
  return href ? (
    <a className="stat" href={href}>
      {body}
    </a>
  ) : (
    <div className="stat">{body}</div>
  )
}

export default function Coverage() {
  const { t, lang, fmtTime } = useI18n()
  const [hours, setHours] = useState('')
  const a = useLoad((s) => api.get<Analytics>('/dashboard/summary', hours ? {hours} : undefined, s), [hours], 10000)
  const ar = lang === 'ar'
  if (!a.data) return a.error ? <ErrorBox error={a.error} onRetry={a.reload} /> : <Loading />
  const d = a.data
  return (
    <section>
      <header className="page-head">
        <h1>{t('cov.title')}</h1>
        <span className="small muted">
          {t('common.updated')}: <Id>{fmtTime(d.generated_at)}</Id>
        </span>
      </header>
      <ErrorBox error={a.error} onRetry={a.reload} />
      <Field label={t('cov.window')}><select value={hours} onChange={e => setHours(e.target.value)}>
        <option value="">{t('cov.allTime')}</option><option value="24">{t('cov.day')}</option><option value="168">{t('cov.week')}</option>
      </select></Field>
      <div className="stats">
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

      <h2>{t('cov.resourcesNow')}</h2>
      <div className="stats">
        <Stat label={t('cov.availableVol')} value={d.available_volunteers} />
        <Stat label={t('cov.verifiedHH')} value={d.verified_households} />
        <Stat label={t('cov.unreachedHH')} value={d.unreached_households} />
      </div>
      <div className="card table-wrap"><table><caption>{t('cov.stock')}</caption>
        <thead><tr><th>{t('plan.item')}</th>{(['available','reserved','expired','quarantined','expires_soon','in_transit'] as const).map(k=><th key={k}>{t('cov.'+k)}</th>)}</tr></thead>
        <tbody>{d.inventory.map(row=><tr key={row.item}><th>{ar ? row.item_ar : row.item} ({row.unit})</th>
          {(['available','reserved','expired','quarantined','expires_soon','in_transit'] as const).map(k=><td key={k}><Id>{row[k]}</Id></td>)}</tr>)}</tbody>
      </table>{!d.inventory.length && <Empty/>}</div>
      <div className="cols">
        <div className="card">
          <h2>{t('cov.outstanding')}</h2>
          {d.outstanding.length === 0 ? (
            <Empty />
          ) : (
            <table className="compact" data-testid="outstanding">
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
                      <a href={`#/inbox?view=outstanding&item_id=${o.item_id}${o.area_id ? `&area_id=${o.area_id}` : ''}`}>
                        {ar && o.item_ar ? o.item_ar : o.item}
                      </a>{' '}
                      <span className="muted small">({o.unit})</span>
                    </td>
                    <td>{(ar ? o.area_ar : o.area) ?? '—'}</td>
                    <td>
                      <strong>
                        <Id>{o.still_needed}</Id>
                      </strong>
                    </td>
                    <td>
                      <Id>{o.reserved}</Id>
                    </td>
                    <td>
                      <Id>{o.open_to_allocation}</Id>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="card">
          <h2>{t('cov.delivered')}</h2>
          {d.delivered_by_item.length === 0 ? (
            <Empty />
          ) : (
            <ul data-testid="delivered">
              {d.delivered_by_item.map((x) => (
                <li key={x.item}>
                  {ar && x.item_ar ? x.item_ar : x.item}:{' '}
                  <strong>
                    <Id>{x.quantity}</Id>
                  </strong>{' '}
                  {x.unit}
                </li>
              ))}
            </ul>
          )}
          <h2>{t('cov.unassessed')}</h2>
          {d.unassessed_areas.length === 0 ? (
            <Empty />
          ) : (
            <ul>
              {d.unassessed_areas.map((x) => (
                <li key={x.id}>
                  {ar ? x.name_ar : x.name}
                  {x.has_reports && <span className="muted small"> · {t('cov.hasReports')}</span>}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  )
}
