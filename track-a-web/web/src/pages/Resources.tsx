import { useState } from 'react'
import { Boxes, RefreshCw, Users } from 'lucide-react'
import { api } from '../api'
import { Empty, ErrorBox, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { VolunteerRow, WarehouseRow } from '../types'

export default function Resources({ canManageStock, org }: { canManageStock: boolean; org: string }) {
  const { t, lang } = useI18n()
  const [tab, setTab] = useState<'volunteers' | 'stock'>('volunteers')
  const whs = useLoad(
    (s) => (canManageStock ? api.get<WarehouseRow[]>('/warehouses', undefined, s) : Promise.resolve([])),
    [canManageStock],
    15000,
  )
  const vols = useLoad((s) => api.get<VolunteerRow[]>('/volunteers', undefined, s), [])
  const [verifyErr, setVerifyErr] = useState<unknown>(null)
  const itemName = (i: { name: string; name_ar: string }) => (lang === 'ar' && i.name_ar ? i.name_ar : i.name)

  const scopedVols = (vols.data ?? []).filter((v) => !org || v.org_id === org)
  const scopedWhs = (whs.data ?? []).filter((w) => !org || w.org_id === org)

  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('res.title')}</h1>
        </div>
        <div className="adm-page-actions">
          <button
            type="button"
            className="adm-btn adm-btn-secondary adm-btn-sm"
            onClick={() => {
              whs.reload()
              vols.reload()
            }}
          >
            <RefreshCw size={14} className={vols.loading || whs.loading ? 'crd-spin' : ''} aria-hidden="true" />
            {t('common.refresh')}
          </button>
        </div>
      </header>

      {canManageStock && (
        <div className="crd-tabs" role="tablist" aria-label={t('res.title')}>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'volunteers'}
            className={`crd-tab ${tab === 'volunteers' ? 'is-active' : ''}`}
            onClick={() => setTab('volunteers')}
          >
            <Users size={15} aria-hidden="true" />
            <span>{t('res.volunteers')}</span>
            <span className="crd-tab-badge">{scopedVols.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'stock'}
            className={`crd-tab ${tab === 'stock' ? 'is-active' : ''}`}
            onClick={() => setTab('stock')}
          >
            <Boxes size={15} aria-hidden="true" />
            <span>{t('res.stock')}</span>
            <span className="crd-tab-badge">{scopedWhs.length}</span>
          </button>
        </div>
      )}

      {(!canManageStock || tab === 'volunteers') && (
        <div className="card adm-panel adm-panel-table" role="tabpanel">
          <ErrorBox error={vols.error || verifyErr} onRetry={vols.reload} />
          {!vols.data && vols.loading ? (
            <div className="crd-panel-pad">
              <Loading />
            </div>
          ) : scopedVols.length === 0 ? (
            <div className="crd-panel-pad">
              <Empty />
            </div>
          ) : (
            <div className="table-wrap adm-table-wrap">
              <table className="compact adm-table">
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
                  {scopedVols.map((v) => (
                    <tr key={v.id}>
                      <td>
                        <strong>{v.name}</strong>
                        <div className="crd-cell-sub">
                          {v.org}
                          {!v.available && (
                            <>
                              {' '}
                              · <span className="badge badge-muted">off</span>
                            </>
                          )}
                        </div>
                      </td>
                      <td>{v.area?.name ?? '—'}</td>
                      <td>
                        <Id>
                          {v.active_tasks}/{v.capacity}
                        </Id>
                      </td>
                      <td className="small muted">
                        {v.position.status === 'shared' ? (
                          <Id>
                            {v.position.lat}, {v.position.lon} · {new Date(v.position.at!).toLocaleTimeString()}
                          </Id>
                        ) : (
                          t('vol.' + v.position.status)
                        )}
                      </td>
                      <td>
                        <div className="crd-skill-wrap">
                          {v.skills.map((s) => (
                            <span key={s.skill} className={`crd-skill-pill ${s.verified ? 'is-verified' : 'is-unverified'}`}>
                              {s.verified ? '✓ ' : ''}
                              {t('skill.' + s.skill, s.skill)}{' '}
                              {s.qualification_ref && <bdi className="crd-qual-ref">{s.qualification_ref}</bdi>}
                              {!s.verified && (
                                <button
                                  type="button"
                                  className="crd-verify-inline"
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
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {canManageStock && tab === 'stock' && (
        <div className="card adm-panel" role="tabpanel">
          <ErrorBox error={whs.error} onRetry={whs.reload} />
          {!whs.data && <Loading />}
          {whs.data && scopedWhs.length === 0 && <Empty />}
          <div className="crd-wh-cards">
            {scopedWhs.map((w) => (
              <article key={w.id} className="crd-wh-card">
                <div className="crd-wh-card-head">
                  <h3>{w.name}</h3>
                  <span className="muted small">{w.org}</span>
                </div>
                <div className="table-wrap">
                  <table className="compact adm-table">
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
                            <strong className="crd-num-delivered">
                              <Id>{s.available}</Id>
                            </strong>
                          </td>
                          <td>
                            <span className="crd-num-reserved">
                              <Id>{s.reserved}</Id>
                            </span>
                          </td>
                          <td>
                            <Id>{s.on_hand}</Id>
                          </td>
                          <td>
                            <span className={s.expiring_7d > 0 ? 'crd-num-remaining' : ''}>
                              <Id>{s.expiring_7d}</Id>
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {w.coverage.length > 0 && (
                  <p className="small crd-coverage-chips">
                    <strong>{t('res.coverage')}:</strong>{' '}
                    {w.coverage.map((c) => (
                      <span key={c.area_id} className="chip">
                        {c.area}: {c.reachable ? <Id>{c.travel_cost}</Id> : t('res.unreachable')}
                      </span>
                    ))}
                  </p>
                )}
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
