import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { VolunteerRow, WarehouseRow } from '../types'

export default function Resources({canManageStock,org}:{canManageStock:boolean;org:string}) {
  const { t, lang } = useI18n()
  const whs = useLoad((s) => canManageStock?api.get<WarehouseRow[]>('/warehouses', undefined, s):Promise.resolve([]), [canManageStock], 15000)
  const vols = useLoad((s) => api.get<VolunteerRow[]>('/volunteers', undefined, s), [])
  const [verifyErr, setVerifyErr] = useState<unknown>(null)
  const itemName = (i: { name: string; name_ar: string }) => (lang === 'ar' && i.name_ar ? i.name_ar : i.name)

  return (
    <section>
      <header className="page-head">
        <h1>{t('res.title')}</h1>
        <button type="button" className="secondary" onClick={() => (whs.reload(), vols.reload())}>
          {t('common.refresh')}
        </button>
      </header>

      {canManageStock && <>

      <div className="card">
        <h2>{t('res.stock')}</h2>
        <ErrorBox error={whs.error} onRetry={whs.reload} />
        {!whs.data && <Loading />}
        {whs.data?.length === 0 && <Empty />}
        <div className="cards">
          {(whs.data ?? []).filter(w=>!org||w.org_id===org).map((w) => (
            <article key={w.id} className="card inner table-wrap">
              <h3>
                {w.name} <span className="muted small">· {w.org}</span>
              </h3>
              <table className="compact">
                <thead>
                  <tr>
                    <th>{t('plan.item')}</th>
                    <th>{t('res.available')}</th>
                    <th>{t('res.reserved')}</th>
                    <th>{t('res.onHand')}</th>
                    <th>{t('res.expiring')}</th>
                  </tr>
                </thead>
                <tbody>
                  {w.stock.map((s) => (
                    <tr key={s.item_id}>
                      <td>
                        {itemName(s)} <span className="muted small">({s.unit})</span>
                      </td>
                      <td>
                        <strong>
                          <Id>{s.available}</Id>
                        </strong>
                      </td>
                      <td>
                        <Id>{s.reserved}</Id>
                      </td>
                      <td>
                        <Id>{s.on_hand}</Id>
                      </td>
                      <td>
                        <Id>{s.expiring_7d}</Id>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="small">
                {t('res.coverage')}:{' '}
                {w.coverage.map((c) => (
                  <span key={c.area_id} className="chip">
                    {c.area}: {c.reachable ? <Id>{c.travel_cost}</Id> : t('res.unreachable')}
                  </span>
                ))}
              </p>
            </article>
          ))}
        </div>
      </div></>}

      <div className="card">
        <h2>{t('res.volunteers')}</h2>
        <ErrorBox error={vols.error || verifyErr} onRetry={vols.reload} />
        <div className="table-wrap">
          <table className="compact">
            <thead>
              <tr>
                <th>{t('res.volunteers')}</th>
                <th>{t('inbox.filter.area')}</th>
                <th>{t('res.capacity')}</th>
                <th>{t('vol.position')}</th>
                <th>{t('res.skills')}</th>
              </tr>
            </thead>
            <tbody>
              {(vols.data ?? []).filter(v=>!org||v.org_id===org).map((v) => (
                <tr key={v.id}>
                  <td>
                    {v.name} <span className="muted small">· {v.org}</span>
                    {!v.available && <span className="badge badge-muted">off</span>}
                  </td>
                  <td>{v.area?.name ?? '—'}</td>
                  <td>
                    <Id>
                      {v.active_tasks}/{v.capacity}
                    </Id>
                  </td>
                  <td>{v.position.status==='shared' ? <Id>{v.position.lat}, {v.position.lon} · {new Date(v.position.at!).toLocaleTimeString()}</Id> : t('vol.'+v.position.status)}</td>
                  <td>
                    {v.skills.map((s) => (
                      <span key={s.skill} className={`chip ${s.verified ? 'ok' : ''}`}>
                        {s.verified ? '✓ ' : ''}
                        {t('skill.'+s.skill,s.skill)} {s.qualification_ref && <bdi>{s.qualification_ref}</bdi>}
                        {!s.verified && (
                          <button
                            type="button"
                            className="link"
                            onClick={async () => {
                              try {
                                await api.post(`/volunteers/${v.id}/skills/${s.skill}/verify`)
                                setVerifyErr(null)
                                vols.reload()
                              } catch (e) {
                                setVerifyErr(e)
                              }
                            }}
                          >
                            {t('res.verify')}
                          </button>
                        )}
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
