import Geography from './Geography'
import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Analytics, Me, Area, Org } from '../types'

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

export default function Coverage({me}:{me:Me}) {
  const { t, lang, fmtTime } = useI18n()
  const [hours, setHours] = useState('')
  const scope=me.coordinator_orgs.length===1 ? me.coordinator_orgs[0] : ''
  const a = useLoad((s) => api.get<Analytics>('/dashboard/summary', {hours,org_id:scope}, s), [hours,scope], 10000)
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
      <Geography org={scope}/>
      <OperationsReport me={me} hours={hours}/>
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
        <Stat label={t('cov.registeredHH')} value={d.registered_households} />
        <Stat label={t('cov.reachedHH')} value={d.reached_households} />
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


type Operations={sos:number;critical:number;unassigned:number;active_missions:number;completed_missions:number;assigned_volunteers:number;
  response_minutes:number|null;delivery_minutes:number|null;pending_transfers:number;stocked_offers:number;received:{item:string;item_ar:string;unit:string;received:number;accepted:number}[]}
function OperationsReport({me,hours}:{me:Me;hours:string}) {
  const {t,lang}=useI18n()
  const [org,setOrg]=useState(me.coordinator_orgs.length===1?me.coordinator_orgs[0]:''),[area,setArea]=useState(''),[category,setCategory]=useState('')
  const orgs=useLoad(s=>api.get<Org[]>('/organizations',undefined,s),[])
  const areas=useLoad(s=>api.get<Area[]>('/areas',undefined,s),[])
  const report=useLoad(s=>api.get<Operations>('/dashboard/operations',{org_id:org||undefined,area_id:area||undefined,
    category:category||undefined,hours:Number(hours)||undefined},s),[org,area,category,hours],15000)
  return <div className="card"><h2>{t('op.title')}</h2><div className="cols">
    <Field label={t('admin.orgs')}><select value={org} onChange={e=>setOrg(e.target.value)}>{me.coordinator_orgs.length>1 && <option value="">—</option>}{orgs.data?.filter(o=>me.coordinator_orgs.includes(o.id)).map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
    <Field label={t('req.area')}><select value={area} onChange={e=>setArea(e.target.value)}><option value="">—</option>{areas.data?.map(a=><option key={a.id} value={a.id}>{lang==='ar'?a.name_ar:a.name}</option>)}</select></Field>
    <Field label={t('req.category')}><select value={category} onChange={e=>setCategory(e.target.value)}><option value="">—</option>
      {['water','food','shelter','health','hygiene','clothing','transport','education','livelihood','other'].map(c=><option value={c} key={c}>{t('cat.'+c)}</option>)}</select></Field></div>
    <ErrorBox error={report.error||areas.error||orgs.error} onRetry={report.reload}/>
    {report.data && <><dl className="stats">{(['sos','critical','unassigned','active_missions','completed_missions','assigned_volunteers',
      'response_minutes','delivery_minutes','pending_transfers','stocked_offers'] as const).map(k=><div key={k}><dt>{t('op.'+k)}</dt><dd>{report.data![k]??'—'}</dd></div>)}</dl>
      <h3>{t('op.donations')}</h3>{report.data.received.length===0?<Empty/>:<ul>{report.data.received.map(r=><li key={r.item+r.unit}>
        {lang==='ar'?r.item_ar:r.item} · {t('con.received')} {r.received} · {t('con.acceptedQty')} {r.accepted} {t('unit.'+r.unit,r.unit)}</li>)}</ul>}</>}
  </div>
}
