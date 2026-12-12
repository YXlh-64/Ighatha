import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, RefreshCw } from 'lucide-react'
import { api, newId } from '../api'
import {
  Empty,
  ErrorBox,
  Field,
  Flag,
  Id,
  Loading,
  SeverityBadge,
  StateBadge,
  useAreaName,
  useLoad,
  UserText,
} from '../components'
import { useI18n } from '../i18n'
import type {
  Area,
  IncidentDetail as Detail,
  Item,
  Me,
  NeedRow,
  Org,
  VolunteerRow,
  WarehouseRow,
} from '../types'
import { RequestReservation } from './StockRequests'

const SEVERITIES = ['critical', 'high', 'normal'] as const
const SKILLS = ['delivery', 'driving', 'first_aid', 'medical', 'assessment', 'repair', 'childcare', 'rescue']
const CATEGORIES = ['water', 'food', 'shelter', 'health', 'hygiene', 'clothing', 'transport', 'education', 'livelihood', 'other']

/** While a form is dirty, keep the version the edit started from so conflicts are detected. */
function useBaseVersion(current: number, dirty: boolean) {
  const ref = useRef(current)
  if (!dirty) ref.current = current
  return ref.current
}

function useMutation(onDone: () => void) {
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await fn()
      onDone()
      return true
    } catch (e) {
      setError(e)
      return false
    } finally {
      setBusy(false)
    }
  }
  return { error, busy, run, clear: () => setError(null) }
}

export default function IncidentDetail({ id, me }: { id: string; me: Me }) {
  const { t, fmtTime } = useI18n()
  const areaName = useAreaName()
  const detail = useLoad((s) => api.get<Detail>(`/incidents/${id}`, undefined, s), [id], 10000)
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const items = useLoad((s) => api.get<Item[]>('/items', undefined, s), [])
  const warehouses = useLoad(
    (s) => (me.warehouse_ids.length ? api.get<WarehouseRow[]>('/warehouses', undefined, s) : Promise.resolve([])),
    [id],
  )
  const reloadAll = () => {
    detail.reload()
    warehouses.reload()
  }

  if (!detail.data) return detail.error ? <ErrorBox error={detail.error} onRetry={detail.reload} /> : <Loading />
  const d = detail.data
  const closed = d.state === 'RESOLVED' || d.state === 'CANCELLED'
  if (d.view === 'volunteer') {
    // Responders get the minimum details only; actions live on "My tasks".
    return (
      <section className="detail card">
        <a href="#/tasks" className="back">
          <span className="forward">←</span> {t('nav.tasks')}
        </a>
        <h1>
          <Id>{d.public_ref}</Id> <StateBadge state={d.state} />
        </h1>
        <p>
          {areaName(d.area)} {d.landmark && <UserText as="span" text={`· ${d.landmark}`} />}
        </p>
        <ul>
          {d.needs.map((n) => (
            <li key={n.id}>
              <UserText as="span" text={n.original_label} /> — {t('det.need.still')} <Id>{n.still_needed ?? '?'}</Id>{' '}
              {n.unit ?? ''}
            </li>
          ))}
        </ul>
      </section>
    )
  }

  return (
    <section className="detail crd-root">
      <div className="crd-breadcrumb">
        <a href="#/inbox" className="back">
          <ArrowLeft size={15} className="forward" aria-hidden="true" />
          {t('det.back')}
        </a>
      </div>

      <header className="page-head crd-detail-head">
        <div>
          <h1>
            <Id>{d.public_ref}</Id>
          </h1>
          {d.mesh && d.people != null && (
            <p className="small muted">
              {t('mesh.people')} <Id>{d.people}</Id>
              {d.reported_condition && (
                <>
                  {' '}
                  · {t('mesh.condition')} {t(`condition.${d.reported_condition}`)}
                </>
              )}
            </p>
          )}
        </div>
        <div className="row crd-detail-badges">
          <StateBadge state={d.state} />
          <SeverityBadge severity={d.reviewed_severity ?? d.reported_severity} reviewed={!!d.reviewed_severity} />
          {d.needs_review && <Flag kind="review" />}
          {d.needs_reconcile && <Flag kind="reconcile" />}
          {d.stale && <Flag kind="stale" />}
          {d.cancellation_status === 'requested' && <Flag kind="cancel" />}
          <button type="button" className="adm-btn adm-btn-secondary adm-btn-sm" onClick={reloadAll}>
            <RefreshCw size={14} aria-hidden="true" />
            {t('common.refresh')}
          </button>
        </div>
      </header>

      {detail.error ? <ErrorBox error={detail.error} onRetry={detail.reload} /> : null}
      {d.review_note && (
        <p className="alert alert-warn">
          {t('det.reviewNote')}: {d.review_note}
        </p>
      )}

      <nav className="crd-jump-bar" aria-label={t('map.selection')}>
        <button
          type="button"
          className="crd-jump-btn"
          onClick={() => document.getElementById('case-overview')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
        >
          {t('det.original')}
        </button>
        <button
          type="button"
          className="crd-jump-btn"
          onClick={() => document.getElementById('case-needs')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
        >
          {t('det.needs')} ({d.needs.length})
        </button>
        <button
          type="button"
          className="crd-jump-btn"
          onClick={() => document.getElementById('case-tasks')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
        >
          {t('det.tasks')} ({d.tasks.length})
        </button>
        <button
          type="button"
          className="crd-jump-btn"
          onClick={() => document.getElementById('case-deliveries')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
        >
          {t('del.posted')}
        </button>
        {!closed && (
          <button
            type="button"
            className="crd-jump-btn"
            onClick={() => document.getElementById('case-actions')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
          >
            {t('det.actions')}
          </button>
        )}
        <button
          type="button"
          className="crd-jump-btn"
          onClick={() => document.getElementById('case-timeline')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
        >
          {t('det.timeline')}
        </button>
      </nav>

      <div id="case-overview" className="cols">
        <div className="card adm-panel">
          <h2>{t('det.original')}</h2>
          <div className="crd-report-quote">
            <UserText text={d.original_text} />
          </div>
          {d.accessibility && (
            <p>
              {t('field.accessibility')} · <bdi>{d.accessibility}</bdi>
            </p>
          )}
          <dl className="meta">
            <dt>{t('inbox.col.source')}</dt>
            <dd>{t(`src.${d.source}`)}</dd>
            <dt>{t('inbox.col.area')}</dt>
            <dd>
              {d.fix_at && (
                <>
                  <Id>{fmtTime(d.fix_at)}</Id> ·{' '}
                </>
              )}
              {areaName(d.area)} {d.landmark && <UserText as="span" text={`· ${d.landmark}`} />}{' '}
              <span className="muted small">({t(`loc.${d.location_quality ?? 'unknown'}`)})</span>
            </dd>
            {d.lat != null && (
              <>
                <dt>GPS</dt>
                <dd>
                  <Id>
                    {d.lat}, {d.lon} ±{d.accuracy_m ?? '?'} m
                  </Id>
                </dd>
              </>
            )}
            <dt>{t('det.created')}</dt>
            <dd>
              <Id>{fmtTime(d.source_created_at)}</Id>
            </dd>
            <dt>{t('det.arrived')}</dt>
            <dd>
              <Id>{fmtTime(d.arrived_at)}</Id>
            </dd>
            <dt>{t('common.updated')}</dt>
            <dd>
              <Id>{fmtTime(d.updated_at)}</Id>
            </dd>
            <dt>{t('det.households')}</dt>
            <dd>
              <Id>{d.households ?? '—'}</Id>
            </dd>
            <dt>{t('det.intakeOrg')}</dt>
            <dd>{d.intake_org?.name}</dd>
            {d.mesh && (
              <>
                <dt>Mesh</dt>
                <dd>
                  <Id>
                    {d.mesh.owner_fingerprint}/{d.mesh.request_id} r{d.mesh.source_revision}
                  </Id>
                </dd>
              </>
            )}
            <dt>{t('det.family')}</dt>
            <dd>{d.family ? <Id>{d.family.opaque_ref}</Id> : '—'}</dd>
          </dl>
          {d.family_history && d.family_history.length > 0 && (
            <div className="crd-subblock">
              <h3>{t('det.familyHistory')}</h3>
              <ul className="crd-history-chips">
                {d.family_history.map((h) => (
                  <li key={h.id}>
                    <a href={`#/incidents/${h.id}`} className="crd-case-link">
                      <Id>{h.public_ref}</Id>
                    </a>{' '}
                    <StateBadge state={h.state} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {!closed && <TriageForm d={d} areas={areas.data ?? []} me={me} onDone={reloadAll} />}
      </div>

      <div id="case-needs">
        <NeedsSection d={d} items={items.data ?? []} warehouses={warehouses.data ?? []} closed={closed} onDone={reloadAll} />
      </div>
      <div id="case-tasks">
        <TasksSection d={d} closed={closed} onDone={reloadAll} />
      </div>
      <div id="case-deliveries">
        <PostedDeliveries d={d} onDone={reloadAll} />
      </div>

      <div className={closed ? 'crd-stack' : 'crd-two-col'}>
        {!closed && (
          <div id="case-actions">
            <ActionsSection d={d} onDone={reloadAll} />
          </div>
        )}

        <div id="case-timeline" className="card adm-panel">
          <h2>{t('det.timeline')}</h2>
          <ol className="timeline">
            {(d.timeline ?? []).map((e, i) => (
              <li key={i}>
                <Id>{fmtTime(e.at)}</Id> · <strong>{e.action}</strong> · {e.actor ?? 'system'}
                {e.reason && (
                  <>
                    {' '}
                    — <UserText as="span" text={e.reason} />
                  </>
                )}
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  )
}

function TriageForm({ d, areas, me, onDone }: { d: Detail; areas: Area[]; me: Me; onDone: () => void }) {
  const { t } = useI18n()
  const areaName = useAreaName()
  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])
  const families = useLoad((s) => api.get<{ id: string; opaque_ref: string }[]>('/families', undefined, s), [])
  const [dirty, setDirty] = useState(false)
  const [sev, setSev] = useState<string>(d.reviewed_severity ?? d.reported_severity ?? 'normal')
  const [reason, setReason] = useState('')
  const [areaId, setAreaId] = useState(d.area?.id ?? '')
  const [familyId, setFamilyId] = useState(d.family?.id ?? '')
  const [grant, setGrant] = useState('')
  const [target, setTarget] = useState('')
  const base = useBaseVersion(d.version, dirty)
  const m = useMutation(() => {
    setDirty(false)
    setReason('')
    onDone()
  })
  const touch = <T,>(f: (v: T) => void) => (v: T) => {
    setDirty(true)
    f(v)
  }
  const grantable = (orgs.data ?? []).filter(
    (o) => me.coordinator_orgs.includes(o.id) && o.id !== d.intake_org?.id && !d.grants?.some((g) => g.id === o.id),
  )

  return (
    <form
      className="card adm-panel"
      onSubmit={(e) => {
        e.preventDefault()
        m.run(() =>
          api.post(`/incidents/${d.id}/triage`, {
            expected_version: base,
            reviewed_severity: sev,
            reason,
            area_id: areaId || null,
            family_id: familyId || null,
            grant_org_ids: grant ? [grant] : [],
          }),
        )
      }}
    >
      <h2>{t('det.triage')}</h2>
      <p className="small muted">
        {t('det.reported')}: {d.reported_severity ? t(`sev.${d.reported_severity}`) : '—'} · {t('det.reviewed')}:{' '}
        {d.reviewed_severity ? t(`sev.${d.reviewed_severity}`) : '—'}
      </p>
      <fieldset className="radios">
        <legend>{t('det.reviewed')}</legend>
        {SEVERITIES.map((s) => (
          <label key={s} className={`radio sev-${s}`}>
            <input type="radio" name="sev" value={s} checked={sev === s} onChange={() => touch(setSev)(s)} />
            {t(`sev.${s}`)}
          </label>
        ))}
      </fieldset>
      <div className="grid2">
        <Field label={t('inbox.filter.area')}>
          <select value={areaId} onChange={(e) => touch(setAreaId)(e.target.value)}>
            <option value="">—</option>
            {areas.map((a) => (
              <option key={a.id} value={a.id}>
                {areaName(a)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('det.family')}>
          <select value={familyId} onChange={(e) => touch(setFamilyId)(e.target.value)}>
            <option value="">—</option>
            {(families.data ?? []).map((f) => (
              <option key={f.id} value={f.id}>
                {f.opaque_ref}
              </option>
            ))}
          </select>
        </Field>
      </div>
      {grantable.length > 0 && (
        <Field label={t('det.grant')}>
          <select value={grant} onChange={(e) => touch(setGrant)(e.target.value)}>
            <option value="">—</option>
            {grantable.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label={t('common.reason')}>
        <input dir="auto" required maxLength={300} value={reason} onChange={(e) => touch(setReason)(e.target.value)} />
      </Field>
      <button type="submit" className="adm-btn adm-btn-primary" disabled={m.busy}>
        {t('det.triage.submit')}
      </button>
      {d.intake_org && me.coordinator_orgs.includes(d.intake_org.id) && (
        <details className="crd-inline-details">
          <summary>{t('handoff.offer')}</summary>
          <Field label={t('admin.orgs')}>
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">—</option>
              {orgs.data
                ?.filter((o) => o.id !== d.intake_org?.id)
                .map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
            </select>
          </Field>
          <button
            type="button"
            className="adm-btn adm-btn-secondary adm-btn-sm"
            disabled={m.busy || !reason.trim() || !target}
            onClick={() =>
              m.run(() =>
                api.post(`/incidents/${d.id}/handoff`, {
                  expected_version: base,
                  reason,
                  target_org: target,
                }),
              )
            }
          >
            {t('handoff.offer')}
          </button>
        </details>
      )}
      <ErrorBox error={m.error} onReload={() => (setDirty(false), m.clear(), onDone())} />
    </form>
  )
}

function NeedsSection({
  d,
  items,
  warehouses,
  closed,
  onDone,
}: {
  d: Detail
  items: Item[]
  warehouses: WarehouseRow[]
  closed: boolean
  onDone: () => void
}) {
  const { t, lang } = useI18n()
  const itemName = (i: { name: string; name_ar: string }) => (lang === 'ar' && i.name_ar ? i.name_ar : i.name)
  return (
    <div className="card adm-panel">
      <h2>{t('det.needs')}</h2>
      {d.needs.length === 0 && <Empty />}
      <div className="table-wrap adm-table-wrap">
        <table className="needs adm-table">
          <thead>
            <tr>
              <th>{t('req.label')}</th>
              <th>{t('det.need.item')}</th>
              <th>{t('det.need.requested')}</th>
              <th>{t('det.need.delivered')}</th>
              <th>{t('det.need.reserved')}</th>
              <th>{t('det.need.still')}</th>
              <th>{t('det.need.open')}</th>
              <th>{t('det.need.status')}</th>
            </tr>
          </thead>
          <tbody>
            {d.needs.map((n) => (
              <NeedRowView
                key={n.id}
                n={n}
                items={items}
                warehouses={warehouses}
                closed={closed}
                onDone={onDone}
                itemName={itemName}
              />
            ))}
          </tbody>
        </table>
      </div>
      {!closed && <RequestReservation needs={d.needs} />}
      {d.reservations.length > 0 && <Reservations d={d} warehouses={warehouses} onDone={onDone} />}
      {!closed && <AddNeed incidentId={d.id} items={items} onDone={onDone} itemName={itemName} />}
    </div>
  )
}

function NeedRowView({
  n,
  items,
  warehouses,
  closed,
  onDone,
  itemName,
}: {
  n: NeedRow
  items: Item[]
  warehouses: WarehouseRow[]
  closed: boolean
  onDone: () => void
  itemName: (i: { name: string; name_ar: string }) => string
}) {
  const { t } = useI18n()
  const [editing, setEditing] = useState(false)
  const [reserving, setReserving] = useState(false)
  const [itemId, setItemId] = useState(n.item?.id ?? '')
  const [qty, setQty] = useState(n.quantity ? String(n.quantity) : '')
  const [closeReason, setCloseReason] = useState('')
  const base = useBaseVersion(n.version, editing)
  const m = useMutation(() => {
    setEditing(false)
    setReserving(false)
    onDone()
  })
  const lots = useMemo(
    () =>
      warehouses.flatMap((w) =>
        w.lots
          .filter((l) => l.item_id === n.item?.id && l.available > 0)
          .map((l) => ({ ...l, warehouse: w.name, org: w.org })),
      ),
    [warehouses, n.item?.id],
  )
  const [lotId, setLotId] = useState('')
  const [rqty, setRqty] = useState('')
  const reservationKey = useMemo(newId, [n.id, n.version, lotId, rqty])

  const save = (review_status?: string) =>
    m.run(() =>
      api.patch(`/needs/${n.id}`, {
        expected_version: base,
        item_id: itemId || null,
        clear_item: !itemId && !!n.item,
        quantity: qty ? Number(qty) : null,
        clear_quantity: !qty && n.quantity !== null,
        review_status,
        closure_reason: review_status === 'closed' ? closeReason : null,
      }),
    )

  return (
    <>
      <tr>
        <td>
          <UserText as="span" text={n.original_label} />
          <div className="small muted">
            {t(`kind.${n.kind}`)} · {t(`cat.${n.category}`, n.category)}
            {n.evidence && n.evidence !== n.original_label && (
              <>
                {' '}
                · «<UserText as="span" text={n.evidence} />»
              </>
            )}
          </div>
        </td>
        <td>{n.item ? itemName(n.item) : <span className="muted">{t('det.need.noItem')}</span>}</td>
        <td>
          <Id>{n.quantity ?? '?'}</Id> {n.unit}
        </td>
        <td>
          <span className="crd-num-delivered">
            <Id>{n.delivered}</Id>
          </span>
        </td>
        <td>
          <span className="crd-num-reserved">
            <Id>{n.reserved}</Id>
          </span>
        </td>
        <td>
          <strong className={n.still_needed && n.still_needed > 0 ? 'crd-num-remaining' : ''}>
            <Id>{n.still_needed ?? '?'}</Id>
          </strong>
        </td>
        <td>
          <Id>{n.open_to_allocation ?? '?'}</Id>
        </td>
        <td>
          <span className={`badge rs-${n.review_status}`}>{t(`rs.${n.review_status}`)}</span>
          {n.closure_reason && <div className="small muted">{n.closure_reason}</div>}
          {!closed && n.review_status !== 'closed' && (
            <div className="row tight">
              <button type="button" className="link" onClick={() => setEditing((v) => !v)}>
                {t('det.need.edit')}
              </button>
              {warehouses.length > 0 && n.review_status === 'confirmed' && n.item && (n.open_to_allocation ?? 0) > 0 && (
                <button type="button" className="link" onClick={() => setReserving((v) => !v)}>
                  {t('det.need.reserve')}
                </button>
              )}
            </div>
          )}
        </td>
      </tr>
      {editing && (
        <tr className="edit-row">
          <td colSpan={8}>
            <div className="grid4">
              <Field label={t('det.need.item')}>
                <select value={itemId} onChange={(e) => setItemId(e.target.value)}>
                  <option value="">{t('det.need.noItem')}</option>
                  {items.map((i) => (
                    <option key={i.id} value={i.id}>
                      {itemName(i)} ({i.unit})
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t('req.qty')}>
                <input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
              </Field>
              <Field label={t('common.reason')}>
                <input dir="auto" value={closeReason} maxLength={300} onChange={(e) => setCloseReason(e.target.value)} />
              </Field>
            </div>
            <div className="row">
              <button type="button" disabled={m.busy} onClick={() => save('confirmed')}>
                {t('det.need.confirm')}
              </button>
              <button type="button" className="secondary" disabled={m.busy} onClick={() => save()}>
                {t('common.save')}
              </button>
              <button type="button" className="secondary" disabled={m.busy} onClick={() => save('rejected')}>
                {t('det.need.reject')}
              </button>
              <button type="button" className="danger" disabled={m.busy || !closeReason.trim()} onClick={() => save('closed')}>
                {t('det.need.close')}
              </button>
            </div>
            <ErrorBox error={m.error} onReload={() => (setEditing(false), m.clear(), onDone())} />
          </td>
        </tr>
      )}
      {reserving && (
        <tr className="edit-row">
          <td colSpan={8}>
            <form
              className="grid4"
              onSubmit={(e) => {
                e.preventDefault()
                if (!window.confirm(t('space.confirm'))) return
                m.run(() =>
                  api.post(
                    '/stock/movements',
                    { kind: 'reserve', need_id: n.id, lot_id: lotId, quantity: Number(rqty), reason: 'manual reservation' },
                    { idempotencyKey: reservationKey },
                  ),
                )
              }}
            >
              <Field label={t('det.need.lot')}>
                <select required value={lotId} onChange={(e) => setLotId(e.target.value)}>
                  <option value="">—</option>
                  {lots.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.warehouse} · {t('res.available')} {l.available}
                      {l.expires_at ? ` · ${l.expires_at.slice(0, 10)}` : ''}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t('req.qty')}>
                <input
                  type="number"
                  min={1}
                  max={n.open_to_allocation ?? undefined}
                  required
                  value={rqty}
                  onChange={(e) => setRqty(e.target.value)}
                />
              </Field>
              <div className="field">
                <button type="submit" disabled={m.busy}>
                  {t('det.need.reserve')}
                </button>
              </div>
            </form>
            <ErrorBox error={m.error} />
          </td>
        </tr>
      )}
    </>
  )
}

function Reservations({ d, warehouses, onDone }: { d: Detail; warehouses: WarehouseRow[]; onDone: () => void }) {
  const { t } = useI18n()
  const m = useMutation(onDone)
  const label = (needId: string) => d.needs.find((n) => n.id === needId)?.original_label ?? ''
  return (
    <div className="crd-subblock">
      <h3>{t('det.reservations')}</h3>
      <ul className="reservations">
        {d.reservations.map((r) => (
          <li key={r.id} className={r.needs_release ? 'warn' : ''}>
            <UserText as="span" text={label(r.need_id)} /> · <strong>{r.warehouse}</strong> ·{' '}
            <Id>
              {r.allocated} / {r.consumed} / {r.released}
            </Id>{' '}
            ({t('res.reserved')} <Id>{r.remaining}</Id>)
            {r.needs_release && <Flag kind="stale" />}
            {r.remaining > 0 && warehouses.some((w) => w.id === r.warehouse_id) && (
              <button
                type="button"
                className="link"
                disabled={m.busy}
                onClick={() =>
                  window.confirm(t('space.confirm')) &&
                  m.run(() =>
                    api.post('/stock/movements', {
                      kind: 'release',
                      reservation_id: r.id,
                      quantity: r.remaining,
                      reason: 'released by coordinator',
                    }),
                  )
                }
              >
                {t('det.release')}
              </button>
            )}
          </li>
        ))}
      </ul>
      <ErrorBox error={m.error} />
    </div>
  )
}

function AddNeed({
  incidentId,
  items,
  onDone,
  itemName,
}: {
  incidentId: string
  items: Item[]
  onDone: () => void
  itemName: (i: { name: string; name_ar: string }) => string
}) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [label, setLabel] = useState('')
  const [kind, setKind] = useState('goods')
  const [category, setCategory] = useState('other')
  const [itemId, setItemId] = useState('')
  const [qty, setQty] = useState('')
  const m = useMutation(() => {
    setLabel('')
    setQty('')
    setItemId('')
    setOpen(false)
    onDone()
  })
  if (!open)
    return (
      <div className="crd-subblock">
        <button type="button" className="secondary" onClick={() => setOpen(true)}>
          + {t('det.need.add')}
        </button>
      </div>
    )
  return (
    <form
      className="add-need crd-subblock"
      onSubmit={(e) => {
        e.preventDefault()
        m.run(() =>
          api.post('/needs', {
            incident_id: incidentId,
            kind,
            category,
            label,
            item_id: itemId || null,
            quantity: qty ? Number(qty) : null,
          }),
        )
      }}
    >
      <div className="grid4">
        <Field label={t('req.label')}>
          <input dir="auto" required maxLength={300} value={label} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <Field label={t('req.kind')}>
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {['goods', 'service', 'other'].map((k) => (
              <option key={k} value={k}>
                {t(`kind.${k}`)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('req.category')}>
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {t(`cat.${c}`)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('det.need.item')}>
          <select
            value={itemId}
            onChange={(e) => {
              setItemId(e.target.value)
              const it = items.find((i) => i.id === e.target.value)
              if (it) {
                setCategory(it.category)
                if (!label) setLabel(it.name)
              }
            }}
          >
            <option value="">{t('det.need.noItem')}</option>
            {items.map((i) => (
              <option key={i.id} value={i.id}>
                {itemName(i)} ({i.unit})
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('req.qty')}>
          <input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
        </Field>
      </div>
      <div className="row">
        <button type="submit" disabled={m.busy}>
          {t('common.save')}
        </button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>
          {t('common.cancel')}
        </button>
      </div>
      <ErrorBox error={m.error} />
    </form>
  )
}

function TasksSection({ d, closed, onDone }: { d: Detail; closed: boolean; onDone: () => void }) {
  const { t, fmtTime } = useI18n()
  const [skill, setSkill] = useState('delivery')
  const [proposalId, setProposalId] = useState('')
  const [role, setRole] = useState('primary')
  const [needId, setNeedId] = useState('')
  const proposal = d.tasks.find((x) => x.id === proposalId && x.state === 'proposed')
  const [reason, setReason] = useState('')
  const assignmentKey = useMemo(newId, [d.id, d.version, skill, reason, proposalId, role, needId])
  const vols = useLoad(
    (s) => api.get<VolunteerRow[]>('/volunteers', { incident_id: d.id, skill }, s),
    [d.id, skill, d.version],
  )
  const m = useMutation(() => {
    setReason('')
    setProposalId('')
    onDone()
    vols.reload()
  })
  const activePrimary = d.tasks.find(
    (x) => x.role === 'primary' && ['assigned', 'accepted', 'in_progress', 'reassign_requested'].includes(x.state),
  )
  const [dirty, setDirty] = useState(false)
  const base = useBaseVersion(d.version, dirty)
  useEffect(() => setDirty(false), [d.id])

  return (
    <div className="card adm-panel">
      <h2>{t('det.tasks')}</h2>
      {d.tasks.length === 0 ? (
        <Empty />
      ) : (
        <ul className="timeline tasks crd-mission-list">
          {d.tasks.map((x) => {
            const alert = x.state === 'reassign_requested' || x.state === 'failed'
            return (
              <li key={x.id} className={alert ? 'crd-mission-alert' : ''}>
                <div className="crd-mission-head">
                  <div>
                    <strong>{x.assignee_name ?? t('task.proposed')}</strong> · {t('task.' + x.role, x.role)} ·{' '}
                    {t('skill.' + x.skill, x.skill)}
                  </div>
                  <div className="row tight">
                    <span className={`badge task-${x.state}`}>{t(`task.${x.state}`)}</span>
                    <span className="small muted">
                      <Id>{fmtTime(x.updated_at)}</Id>
                    </span>
                  </div>
                </div>
                {x.reason && (
                  <div className="small muted">
                    {t('common.reason')}: <UserText as="span" text={x.reason} />
                  </div>
                )}
                {!closed && ['proposed', 'assigned', 'accepted', 'in_progress', 'reassign_requested'].includes(x.state) && (
                  <details className="crd-inline-details">
                    <summary>{t('task.cancelMission')}</summary>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault()
                        const note = new FormData(e.currentTarget).get('reason')
                        if (window.confirm(t('perm.confirm')))
                          m.run(() =>
                            api.post(`/incidents/${d.id}/missions/${x.id}/cancel`, {
                              expected_version: x.version,
                              reason: note,
                            }),
                          )
                      }}
                    >
                      <Field label={t('common.reason')}>
                        <input name="reason" required maxLength={300} />
                      </Field>
                      <button className="danger" disabled={m.busy}>
                        {t('task.cancelMission')}
                      </button>
                    </form>
                  </details>
                )}
                {x.outcome && (
                  <div className="small">
                    {t('det.outcome')}: <UserText as="span" text={x.outcome} />
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {!closed && (
        <div className="crd-subblock">
          <h3>{t('det.assign')}</h3>
          <div className="grid4">
            <Field label={t('task.proposal')}>
              <select
                value={proposal?.id ?? ''}
                onChange={(e) => {
                  const next = d.tasks.find((x) => x.id === e.target.value)
                  setProposalId(e.target.value)
                  if (next) {
                    setSkill(next.skill)
                    setRole(next.role)
                    setNeedId(next.need_id ?? '')
                  }
                }}
              >
                <option value="">—</option>
                {d.tasks
                  .filter((x) => x.state === 'proposed')
                  .map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.reason} · {t('skill.' + x.skill)}
                    </option>
                  ))}
              </select>
            </Field>
            <Field label={t('perm.role')}>
              <select disabled={!!proposal} value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="primary">{t('task.primary')}</option>
                <option value="support">{t('task.support')}</option>
              </select>
            </Field>
            <Field label={t('req.label')}>
              <select value={needId} disabled={!!proposal} onChange={(e) => setNeedId(e.target.value)}>
                <option value="">—</option>
                {d.needs.map((n) => (
                  <option value={n.id} key={n.id}>
                    {n.original_label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('det.assign.skill')}>
              <select disabled={!!proposal} value={skill} onChange={(e) => setSkill(e.target.value)}>
                {SKILLS.map((s) => (
                  <option key={s} value={s}>
                    {t('skill.' + s, s)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('det.assign.reason')}>
              <input
                dir="auto"
                maxLength={300}
                value={reason}
                onChange={(e) => {
                  setDirty(true)
                  setReason(e.target.value)
                }}
              />
            </Field>
          </div>
          {!proposal && (
            <button
              type="button"
              className="secondary"
              disabled={m.busy || !reason.trim()}
              onClick={() =>
                m.run(() =>
                  api.post(`/incidents/${d.id}/mission-proposals`, {
                    expected_version: base,
                    skill,
                    role,
                    need_id: needId || null,
                    reason,
                  }),
                )
              }
            >
              {t('task.propose')}
            </button>
          )}
          <ul className="volunteers">
            {(vols.data ?? []).map((v) => (
              <li key={v.id} className={v.eligible ? 'eligible' : 'ineligible'}>
                <span>
                  <strong>{v.name}</strong> · {v.org} · {v.area?.name ?? '—'} ·{' '}
                  <Id>
                    {v.active_tasks}/{v.capacity}
                  </Id>
                </span>
                {v.eligible ? (
                  <button
                    type="button"
                    disabled={m.busy || (!!activePrimary && role === 'primary' && !reason.trim())}
                    onClick={() =>
                      window.confirm(t('det.assign') + ' · ' + v.name + '?') &&
                      m.run(() =>
                        api.post(
                          `/incidents/${d.id}/assign`,
                          {
                            expected_version: base,
                            volunteer_id: v.id,
                            skill,
                            role,
                            proposal_id: proposal?.id,
                            need_id: needId || null,
                            reason: reason || null,
                          },
                          { idempotencyKey: assignmentKey + v.id },
                        ),
                      )
                    }
                  >
                    {t('det.assign.submit')}
                  </button>
                ) : (
                  <span className="small muted">
                    {v.ineligible_reasons.map((key) => t('eligible.' + key, key)).join(' · ')}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <ErrorBox error={m.error || vols.error} onReload={() => (setDirty(false), m.clear(), onDone())} />
        </div>
      )}
    </div>
  )
}

function ActionsSection({ d, onDone }: { d: Detail; onDone: () => void }) {
  const { t } = useI18n()
  const [reason, setReason] = useState('')
  const [outcome, setOutcome] = useState('')
  const [dirty, setDirty] = useState(false)
  const base = useBaseVersion(d.version, dirty)
  const m = useMutation(() => {
    setReason('')
    setOutcome('')
    setDirty(false)
    onDone()
  })
  return (
    <div className="card adm-panel">
      <h2>{t('det.actions')}</h2>
      <div className="grid2">
        <Field label={t('common.reason')}>
          <input
            dir="auto"
            maxLength={300}
            value={reason}
            onChange={(e) => {
              setDirty(true)
              setReason(e.target.value)
            }}
          />
        </Field>
        <Field label={t('det.outcome')}>
          <input
            dir="auto"
            maxLength={2000}
            value={outcome}
            onChange={(e) => {
              setDirty(true)
              setOutcome(e.target.value)
            }}
          />
        </Field>
      </div>
      <div className="row">
        {(d.needs_reconcile || d.needs_review || d.stale) && d.reviewed_severity && (
          <button
            type="button"
            className="secondary"
            disabled={m.busy || !reason.trim()}
            onClick={() => m.run(() => api.post(`/incidents/${d.id}/reconcile`, { expected_version: base, reason }))}
          >
            {t('det.reconcile')}
          </button>
        )}
        <button
          type="button"
          className="danger"
          disabled={m.busy || !reason.trim()}
          onClick={() =>
            window.confirm(t('space.confirm')) &&
            m.run(() => api.post(`/incidents/${d.id}/cancel-confirm`, { expected_version: base, reason }))
          }
        >
          {t('det.cancelConfirm')}
        </button>
        <button
          type="button"
          disabled={m.busy || !outcome.trim()}
          onClick={() =>
            window.confirm(t('space.confirm')) &&
            m.run(() => api.post(`/incidents/${d.id}/resolve`, { expected_version: base, outcome }))
          }
        >
          {t('det.resolve')}
        </button>
      </div>
      <ErrorBox error={m.error} onReload={() => (setDirty(false), m.clear(), onDone())} />
    </div>
  )
}

function PostedDeliveries({ d, onDone }: { d: Detail; onDone: () => void }) {
  const { t, fmtTime } = useI18n()
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState('')
  const [count, setCount] = useState('1')
  const [why, setWhy] = useState('')
  type Posted = {
    id: string
    label: string
    unit: string | null
    quantity: number
    correctable: number
    need_version: number
    at: string
  }
  const history = useLoad(
    (s) => api.get<{ items: Posted[]; total: number }>(`/incidents/${d.id}/deliveries`, { offset }, s),
    [d.id, d.version, offset],
  )
  const m = useMutation(() => {
    setSelected('')
    setWhy('')
    history.reload()
    onDone()
  })
  const row = history.data?.items.find((r) => r.id === selected)
  const key = useMemo(newId, [selected, row?.need_version, count, why])
  return (
    <details className="card adm-panel">
      <summary className="crd-details-title">{t('del.posted')}</summary>
      <ErrorBox error={history.error || m.error} onReload={history.reload} />
      {!history.data && history.loading && <Loading />}
      {history.data?.total === 0 && <Empty />}
      <ul className="crd-simple-list">
        {history.data?.items.map((r) => (
          <li key={r.id}>
            <div>
              <Id>{fmtTime(r.at)}</Id> · <bdi>{r.label}</bdi> ·{' '}
              <Id>
                {r.quantity} {r.unit}
              </Id>
            </div>
            {r.correctable > 0 && (
              <button
                type="button"
                className="adm-btn adm-btn-secondary adm-btn-sm"
                onClick={() => {
                  setSelected(r.id)
                  setCount('1')
                  setWhy('')
                }}
              >
                {t('del.correct')}
              </button>
            )}
          </li>
        ))}
      </ul>
      {history.data && history.data.total > 25 && (
        <div className="row">
          <button disabled={!offset} onClick={() => setOffset(offset - 25)}>
            {t('stock.prev')}
          </button>
          <button disabled={offset + 25 >= history.data.total} onClick={() => setOffset(offset + 25)}>
            {t('stock.next')}
          </button>
        </div>
      )}
      {row && (
        <form
          className="crd-subblock"
          onSubmit={(e) => {
            e.preventDefault()
            if (window.confirm(t('del.confirm')))
              m.run(() =>
                api.post(
                  `/deliveries/${row.id}/correct`,
                  { expected_version: row.need_version, quantity: Number(count), reason: why },
                  { idempotencyKey: key },
                ),
              )
          }}
        >
          <div className="grid2">
            <Field label={t('req.qty')}>
              <input
                required
                type="number"
                min={1}
                max={row.correctable}
                value={count}
                onChange={(e) => setCount(e.target.value)}
              />
            </Field>
            <Field label={t('common.reason')}>
              <input value={why} required maxLength={300} onChange={(e) => setWhy(e.target.value)} />
            </Field>
          </div>
          <button disabled={m.busy || !why.trim()}>{t('del.correct')}</button>
        </form>
      )}
    </details>
  )
}
