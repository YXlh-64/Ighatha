import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useAreaName, useLoad, UserText } from '../components'
import { useI18n } from '../i18n'
import type { Item, PlanSide, PlanView, VolunteerRow, WarehouseRow } from '../types'

export default function Resources({canManageStock}:{canManageStock:boolean}) {
  const { t, lang } = useI18n()
  const whs = useLoad((s) => canManageStock?api.get<WarehouseRow[]>('/warehouses', undefined, s):Promise.resolve([]), [canManageStock], 15000)
  const vols = useLoad((s) => api.get<VolunteerRow[]>('/volunteers', undefined, s), [])
  const items = useLoad((s) => api.get<Item[]>('/items', undefined, s), [])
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

      {canManageStock && <><PlanPanel items={items.data ?? []} itemName={itemName} onApproved={whs.reload} />

      <div className="card">
        <h2>{t('res.stock')}</h2>
        <ErrorBox error={whs.error} onRetry={whs.reload} />
        {!whs.data && <Loading />}
        {whs.data?.length === 0 && <Empty />}
        <div className="cards">
          {(whs.data ?? []).map((w) => (
            <article key={w.id} className="card inner">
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
              {(vols.data ?? []).map((v) => (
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

function PlanPanel({ items, itemName, onApproved }: { items: Item[]; itemName: (i: { name: string; name_ar: string }) => string; onApproved: () => void }) {
  const { t, fmtTime } = useI18n()
  const [itemId, setItemId] = useState('')
  const [plan, setPlan] = useState<PlanView | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [approved, setApproved] = useState<string | null>(null)
  const item = items.find((i) => i.id === (itemId || items[0]?.id))

  async function preview() {
    if (!item) return
    setBusy(true)
    setError(null)
    setApproved(null)
    try {
      setPlan(await api.post<PlanView>('/plans/preview', { item_id: item.id, unit: item.unit }))
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  async function approve(choice: 'proposed' | 'baseline') {
    if (!plan) return
    setBusy(true)
    setError(null)
    try {
      await api.post(`/plans/${plan.plan_id}/approve`, { expected_version: plan.version, choice })
      setApproved(choice)
      setPlan({ ...plan, status: 'approved' })
      onApproved()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card">
      <h2>{t('plan.title')}</h2>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault()
          preview()
        }}
      >
        <Field label={t('plan.item')}>
          <select value={item?.id ?? ''} onChange={(e) => (setItemId(e.target.value), setPlan(null))}>
            {items.map((i) => (
              <option key={i.id} value={i.id}>
                {itemName(i)} ({i.unit})
              </option>
            ))}
          </select>
        </Field>
        <button type="submit" disabled={busy || !item}>
          {t('plan.preview')}
        </button>
      </form>
      <ErrorBox error={error} onRetry={preview} />
      {approved && (
        <p className="alert alert-ok" role="status">
          {t('plan.approved')}
        </p>
      )}
      {plan && (
        <>
          <p className="small muted">
            {t('plan.status')}: <strong>{t(`plan.status.${plan.solution_status}`, plan.solution_status)}</strong> · {t('plan.elapsed')} <Id>{plan.elapsed_ms} ms</Id> · {t('plan.expires')} <Id>{fmtTime(plan.expires_at)}</Id>
          </p>
          <div className="compare">
            <PlanColumn title={t('plan.baseline')} side={plan.baseline} />
            <PlanColumn title={t('plan.proposed')} side={plan.proposed} highlight />
          </div>
          {plan.excluded.length > 0 && (
            <>
              <h3>{t('plan.excluded')}</h3>
              <ul className="small">
                {plan.excluded.map((x) => (
                  <li key={x.need_id}>
                    <a href={`#/incidents/${x.incident_id ?? ''}`}>
                      <Id>{x.public_ref}</Id>
                    </a>{' '}
                    <UserText as="span" text={x.label} /> — {t(`reason.${x.reason}`, x.reason)}
                  </li>
                ))}
              </ul>
            </>
          )}
          {plan.status === 'proposed' && (
            <div className="row">
              <button type="button" disabled={busy || plan.proposed.lines.length === 0} onClick={() => approve('proposed')} data-testid="approve-proposed">
                {t('plan.approve')} — {t('plan.proposed')}
              </button>
              <button type="button" className="secondary" disabled={busy || plan.baseline.lines.length === 0} onClick={() => approve('baseline')}>
                {t('plan.approve')} — {t('plan.baseline')}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}

function PlanColumn({ title, side, highlight }: { title: string; side: PlanSide; highlight?: boolean }) {
  const { t } = useI18n()
  const areaName = useAreaName()
  return (
    <article className={`plan-col ${highlight ? 'highlight' : ''}`} aria-label={title}>
      <h3>{title}</h3>
      <p className="big" data-testid={highlight ? 'proposed-coverage' : 'baseline-coverage'}>
        <Id>
          {side.needs_fully_planned} / {side.needs_total}
        </Id>{' '}
        <span className="small">{t('plan.covered')}</span>
      </p>
      <p className="small muted">
        <Id>
          {side.units_planned} / {side.units_open}
        </Id>{' '}
        {t('plan.units')}
      </p>
      {side.lines.length === 0 ? (
        <Empty text={t('plan.noLines')} />
      ) : (
        <ul className="plan-lines">
          {side.lines.map((l) => (
            <li key={`${l.need_id}-${l.warehouse_id}`}>
              <Id>{l.public_ref}</Id> · {areaName(l.area)} ← <strong>{l.warehouse}</strong> ({l.org}) ·{' '}
              <Id>
                {l.quantity} {l.unit}
              </Id>
            </li>
          ))}
        </ul>
      )}
      {side.uncovered.length > 0 && (
        <>
          <h4>{t('plan.uncovered')}</h4>
          <ul className="small">
            {side.uncovered.map((u) => (
              <li key={u.need_id}>
                <Id>{u.public_ref}</Id> · {areaName(u.area)} · <Id>{u.shortage}</Id> — {t(`reason.${u.reason}`, u.reason)}
              </li>
            ))}
          </ul>
        </>
      )}
    </article>
  )
}
