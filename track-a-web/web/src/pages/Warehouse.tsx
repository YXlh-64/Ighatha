import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Archive, Boxes, Building2, ClipboardList, Warehouse as WarehouseIcon } from 'lucide-react'
import { api, newId, request } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useHashRoute, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Item, Me, Org, WarehouseRow } from '../types'
import { ReviewReservations } from './StockRequests'
import { EmptyState, StatusBadge, ToastBanner } from './admin/AdminUi'

type Movement = { id: string; kind: string; item: string; item_ar: string; unit: string; quantity: number; at: string }
type AlertRow = { kind: string; item: string; item_ar: string; quantity: number; unit: string; threshold?: number; batch?: string }
type WhTab = 'stock' | 'requests' | 'alerts' | 'ledger'

export default function Warehouse({ me, org, initialSite }: { me: Me; org: string; initialSite: string }) {
  const { t, lang, fmtTime } = useI18n()
  const [, params] = useHashRoute()
  const delegated = me.roles.includes('warehouse_manager')
  const stock = useLoad(
    (s) => (delegated ? api.get<WarehouseRow[]>('/warehouses', undefined, s) : Promise.resolve([])),
    [delegated],
  )
  const items = useLoad((s) => api.get<Item[]>('/items', undefined, s), [])
  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])

  const [tab, setTab] = useState<WhTab>(() => {
    const sec = params.get('section')
    if (sec === 'alerts') return 'alerts'
    if (sec === 'ledger') return 'ledger'
    return 'stock'
  })
  const [site, setSite] = useState(initialSite)
  const [batch, setBatch] = useState('')
  const [offset, setOffset] = useState(0)
  const [action, setAction] = useState('receipt')
  const [qty, setQty] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [toast, setToast] = useState<string | null>(null)
  const pending = useRef({ payload: '', key: '' })
  const pendingReceipt = useRef({ body: '', key: '' })

  useEffect(() => {
    const sec = params.get('section')
    if (sec === 'alerts') setTab('alerts')
    else if (sec === 'ledger') setTab('ledger')
  }, [params])

  const managed = stock.data?.filter((w) => !org || w.org_id === org)
  const warehouse = managed?.find((w) => w.id === site) ?? managed?.[0]
  const lot = warehouse?.lots.find((l) => l.id === batch) ?? warehouse?.lots[0]
  const wid = warehouse?.id
  const lotVersions = warehouse?.lots.map((l) => l.version).join(',') ?? ''

  const alerts = useLoad(
    (s) => (wid ? api.get<AlertRow[]>('/warehouses/' + wid + '/alerts', undefined, s) : Promise.resolve([])),
    [wid, warehouse?.version, lotVersions],
  )
  const stockReqs = useLoad(
    (s) => (wid ? api.get<{ status: string }[]>('/stock-requests', { warehouse_id: wid, offset: 0 }, s) : Promise.resolve([])),
    [wid],
    15000,
  )
  const history = useLoad(
    (s) =>
      wid ? api.get<{ items: Movement[]; total: number }>(`/warehouses/${wid}/movements`, { offset }, s) : Promise.resolve(null),
    [wid, offset],
  )
  const inspection = useLoad(
    (s) =>
      wid
        ? api.get<{ total: number }>('/donations', { view: 'incoming', warehouse_id: wid, queue: 'inspection', limit: 1 }, s)
        : Promise.resolve(null),
    [wid],
  )
  const transfers = useLoad(
    (s) => (wid ? api.get<{ source_wh: string; destination_wh: string; state: string }[]>('/transfers', undefined, s) : Promise.resolve([])),
    [wid],
  )

  const pendingReqCount = stockReqs.data?.filter((r) => r.status === 'pending').length ?? 0
  const alertCount = alerts.data?.length ?? 0
  const pendingTransferCount =
    transfers.data?.filter(
      (r) =>
        (r.source_wh === wid || r.destination_wh === wid) &&
        ['requested', 'awaiting_destination', 'reserved', 'dispatched', 'partially_received', 'discrepancy'].includes(r.state),
    ).length ?? 0

  function reloadAll() {
    stock.reload()
    alerts.reload()
    stockReqs.reload()
    history.reload()
    items.reload()
  }

  function receiptKey(f: FormData) {
    const body = JSON.stringify([wid, ...f.entries()])
    if (pendingReceipt.current.body !== body) pendingReceipt.current = { body, key: newId() }
    return pendingReceipt.current.key
  }

  async function saveLotMovement() {
    if (!lot || busy || !reason.trim()) return
    setError(null)
    setBusy(true)
    const path = action === 'quarantine' ? `/stock/lots/${lot.id}/quarantine` : '/stock/movements'
    const body =
      action === 'quarantine'
        ? { expected_version: lot.version, quarantined: !lot.quarantined, reason }
        : { expected_version: lot.version, kind: action, lot_id: lot.id, quantity: Number(qty), reason }
    const payload = JSON.stringify([path, body])
    if (pending.current.payload !== payload) pending.current = { payload, key: newId() }
    try {
      await api.post(path, body, { idempotencyKey: pending.current.key })
      reloadAll()
      setQty('')
      setReason('')
      setToast(t('common.saved'))
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  async function saveControl(e: React.FormEvent<HTMLFormElement>, fn: (f: FormData) => Promise<unknown>) {
    e.preventDefault()
    const form = e.currentTarget
    const f = new FormData(form)
    setError(null)
    setBusy(true)
    try {
      await fn(f)
      pendingReceipt.current.body = ''
      form.reset()
      reloadAll()
      setToast(t('common.saved'))
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const productSelect = (
    <Field label={t('con.product')}>
      <select name="item" required defaultValue="">
        <option value="">—</option>
        {items.data?.map((i) => (
          <option value={i.id} key={i.id}>
            {lang === 'ar' ? i.name_ar : i.name} · {i.unit}
          </option>
        ))}
      </select>
    </Field>
  )

  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('stock.manage')}</h1>
        </div>
        {warehouse && (
          <div className="crd-ops-strip-links warehouse-links">
            <a href={'#/contributions?queue=inspection&site=' + wid}>
              <span>{t('space.inspection')}</span>
              <b>{inspection.data?.total ?? 0}</b>
            </a>
            <a href="#/transfers">
              <span>{t('space.pending')}</span>
              <b>{pendingTransferCount}</b>
            </a>
          </div>
        )}
      </header>

      {toast && <ToastBanner tone="ok" message={toast} onDismiss={() => setToast(null)} />}
      <ErrorBox
        error={stock.error || history.error || alerts.error || items.error || orgs.error || inspection.error || transfers.error || error}
        onRetry={reloadAll}
      />

      {stock.loading && !stock.data && <Loading />}
      {managed?.length === 0 && (
        <div className="adm-panel">
          <EmptyState icon={WarehouseIcon} title={t('space.noStock')} description={t('crd.wh.noAccessDesc')} />
          {me.coordinator_orgs.length > 0 && (
            <details className="crd-inline-details" style={{ marginTop: 12 }}>
              <summary>{t('stock.newSite')}</summary>
              <form
                className="crd-form-stack"
                style={{ marginTop: 8 }}
                onSubmit={(e) => void saveControl(e, (f) => api.post('/warehouses', Object.fromEntries(f)))}
              >
                <Field label={t('admin.orgs')}>
                  <select name="org_id">
                    {orgs.data
                      ?.filter((o) => me.coordinator_orgs.includes(o.id))
                      .map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.name}
                        </option>
                      ))}
                  </select>
                </Field>
                <Field label={t('stock.name')}>
                  <input name="name" required maxLength={120} />
                </Field>
                <div>
                  <button className="adm-btn adm-btn-primary adm-btn-sm" disabled={busy}>
                    {t('common.save')}
                  </button>
                </div>
              </form>
            </details>
          )}
        </div>
      )}

      {warehouse && (
        <>
          {/* Compact site switcher + workflow tabs in one clean row */}
          <div className="adm-panel crd-wh-bar">
            <div className="crd-wh-selector-bar" style={{ marginBottom: 0 }}>
              <div className="crd-inline-bar-item">
                <Building2 size={17} aria-hidden="true" />
                <Field label={t('stock.site')}>
                  <select
                    value={warehouse.id}
                    onChange={(e) => {
                      setSite(e.target.value)
                      setBatch('')
                      setOffset(0)
                    }}
                  >
                    {managed?.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.name} ({w.org})
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <StatusBadge
                tone={
                  warehouse.operational_status === 'open'
                    ? 'ok'
                    : warehouse.operational_status === 'limited'
                      ? 'warn'
                      : warehouse.operational_status === 'closed'
                        ? 'danger'
                        : 'neutral'
                }
              >
                {t('site.' + warehouse.operational_status, warehouse.operational_status)}
              </StatusBadge>
            </div>
          </div>

          <div className="crd-tabs" role="tablist" aria-label={t('stock.manage')}>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'stock'}
              className={`crd-tab ${tab === 'stock' ? 'is-active' : ''}`}
              onClick={() => setTab('stock')}
            >
              <Boxes size={15} aria-hidden="true" />
              <span>{t('cov.stock')}</span>
              <span className="crd-tab-badge">{warehouse.stock.length}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'requests'}
              className={`crd-tab ${tab === 'requests' ? 'is-active' : ''}`}
              onClick={() => setTab('requests')}
            >
              <ClipboardList size={15} aria-hidden="true" />
              <span>{t('sr.review')}</span>
              {pendingReqCount > 0 && <span className="crd-tab-badge crd-tab-badge-warn">{pendingReqCount}</span>}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'alerts'}
              className={`crd-tab ${tab === 'alerts' ? 'is-active' : ''}`}
              onClick={() => setTab('alerts')}
            >
              <AlertTriangle size={15} aria-hidden="true" />
              <span>{t('stock.alerts')}</span>
              {alertCount > 0 && <span className="crd-tab-badge crd-tab-badge-warn">{alertCount}</span>}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'ledger'}
              className={`crd-tab ${tab === 'ledger' ? 'is-active' : ''}`}
              onClick={() => setTab('ledger')}
            >
              <Archive size={15} aria-hidden="true" />
              <span>{t('stock.ledger')}</span>
              {history.data && <span className="crd-tab-badge">{history.data.total}</span>}
            </button>
          </div>
        </>
      )}

      {/* TAB 1: VIEW STOCK → MANAGE STOCK */}
      {warehouse && tab === 'stock' && (
        <div className="crd-stack" role="tabpanel">
          <div className="adm-panel adm-panel-table">
            <div className="table-wrap stock-levels adm-table-wrap" tabIndex={0} role="region" aria-label={t('cov.stock')}>
              <table className="adm-table">
                <thead>
                  <tr>
                    <th>{t('con.product')}</th>
                    <th>{t('res.onHand')}</th>
                    <th>{t('res.available')}</th>
                    <th>{t('res.reserved')}</th>
                    <th>{t('res.expiring')}</th>
                    <th>{t('cov.expired')}</th>
                  </tr>
                </thead>
                <tbody>
                  {warehouse.stock.map((row) => (
                    <tr key={row.item_id}>
                      <td>
                        <strong>{lang === 'ar' ? row.name_ar : row.name}</strong>{' '}
                        <span className="muted small">({t('unit.' + row.unit, row.unit)})</span>
                      </td>
                      <td>
                        <Id>{row.on_hand}</Id>
                      </td>
                      <td>
                        <strong className="crd-num-delivered">
                          <Id>{row.available}</Id>
                        </strong>
                      </td>
                      <td>
                        <span className="crd-num-reserved">
                          <Id>{row.reserved}</Id>
                        </span>
                      </td>
                      <td>
                        <span className={row.expiring_7d > 0 ? 'crd-num-remaining' : ''}>
                          <Id>{row.expiring_7d}</Id>
                        </span>
                      </td>
                      <td>
                        <span className={row.expired > 0 ? 'crd-num-danger' : ''}>
                          <Id>{row.expired}</Id>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {warehouse.stock.length === 0 && (
              <div className="crd-panel-pad">
                <Empty />
              </div>
            )}
          </div>

          <div className="adm-panel">
            <div className="crd-controls-grid" style={{ marginTop: 0 }}>
              {lot && (
                <details className="crd-inline-details" style={{ marginTop: 0 }}>
                  <summary>{t('stock.action')}</summary>
                  <form
                    className="crd-form-stack"
                    style={{ marginTop: 10 }}
                    onSubmit={(e) => {
                      e.preventDefault()
                      if (window.confirm(t('stock.confirm'))) void saveLotMovement()
                    }}
                  >
                    <Field label={t('stock.batch')}>
                      <select value={lot.id} onChange={(e) => setBatch(e.target.value)}>
                        {warehouse.lots.map((l) => (
                          <option key={l.id} value={l.id}>
                            {l.item} · {l.id.slice(0, 8)} · {l.expires_at?.slice(0, 10) ?? '—'}
                            {l.quarantined ? ` · ${t('cov.quarantined')}` : ''}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <div className="crd-lot-status">
                      <span>
                        {t('res.onHand')}: <b><Id>{lot.on_hand}</Id></b>
                      </span>
                      <span>
                        {t('res.available')}: <b className="crd-num-delivered"><Id>{lot.available}</Id></b>
                      </span>
                      {lot.quarantined && <StatusBadge tone="danger">{t('cov.quarantined')}</StatusBadge>}
                    </div>
                    <Field label={t('stock.action')}>
                      <select value={action} onChange={(e) => setAction(e.target.value)}>
                        <option value="receipt">{t('stock.receipt')}</option>
                        <option value="correction">{t('stock.correction')}</option>
                        <option value="quarantine">{t(lot.quarantined ? 'stock.clear' : 'stock.quarantine')}</option>
                      </select>
                    </Field>
                    {action !== 'quarantine' && (
                      <Field label={t('req.qty')}>
                        <input
                          type="number"
                          step={1}
                          min={action === 'receipt' ? 1 : -1000000}
                          max={1000000}
                          required
                          value={qty}
                          onChange={(e) => setQty(e.target.value)}
                        />
                      </Field>
                    )}
                    <Field label={t('common.reason')}>
                      <input value={reason} required maxLength={300} onChange={(e) => setReason(e.target.value)} />
                    </Field>
                    <div>
                      <button
                        type="submit"
                        className="adm-btn adm-btn-primary adm-btn-sm"
                        disabled={busy || !reason.trim() || (action !== 'quarantine' && !Number(qty))}
                      >
                        {t('common.save')}
                      </button>
                    </div>
                  </form>
                </details>
              )}

              <details className="crd-inline-details" style={{ marginTop: 0 }}>
                <summary>{t('stock.newLot')}</summary>
                <form
                  className="crd-form-stack"
                  style={{ marginTop: 10 }}
                  onSubmit={(e) =>
                    void saveControl(e, (f) =>
                      api.post(
                        '/lots',
                        {
                          warehouse_id: warehouse.id,
                          item_id: f.get('item'),
                          quantity: Number(f.get('qty')),
                          expires_at: f.get('expiry') ? new Date(String(f.get('expiry')) + 'T00:00:00Z').toISOString() : null,
                        },
                        { idempotencyKey: receiptKey(f) },
                      ),
                    )
                  }
                >
                  {productSelect}
                  <div className="grid2">
                    <Field label={t('req.qty')}>
                      <input type="number" name="qty" min={1} max={1000000} required />
                    </Field>
                    <Field label={t('con.expiry')}>
                      <input type="date" name="expiry" />
                    </Field>
                  </div>
                  <div>
                    <button type="submit" className="adm-btn adm-btn-primary adm-btn-sm" disabled={busy}>
                      {t('common.save')}
                    </button>
                  </div>
                </form>
              </details>

              <details className="crd-inline-details" style={{ marginTop: 0 }}>
                <summary>{t('stock.operatingDetails')}</summary>
                <form
                  key={warehouse.id + warehouse.version}
                  className="crd-form-stack"
                  style={{ marginTop: 10 }}
                  onSubmit={(e) =>
                    void saveControl(e, (f) =>
                      api.patch('/warehouses/' + warehouse.id + '/location', {
                        expected_version: warehouse.version,
                        capacity_note: f.get('capacity'),
                        operational_status: f.get('status'),
                        address: f.get('address'),
                        latitude: f.get('lat') ? Number(f.get('lat')) : null,
                        longitude: f.get('lon') ? Number(f.get('lon')) : null,
                      }),
                    )
                  }
                >
                  <div className="grid2">
                    <Field label={t('stock.siteStatus')}>
                      <select name="status" defaultValue={warehouse.operational_status}>
                        {['unknown', 'open', 'limited', 'closed'].map((v) => (
                          <option key={v} value={v}>
                            {t('site.' + v)}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label={t('stock.capacityNote')}>
                      <input name="capacity" maxLength={200} defaultValue={warehouse.capacity_note ?? ''} />
                    </Field>
                  </div>
                  <Field label={t('stock.address')}>
                    <input name="address" maxLength={240} defaultValue={warehouse.address ?? ''} />
                  </Field>
                  <div className="grid2">
                    <Field label={t('vol.lat')}>
                      <input type="number" step="any" min={-90} max={90} name="lat" defaultValue={warehouse.latitude ?? ''} />
                    </Field>
                    <Field label={t('vol.lon')}>
                      <input type="number" step="any" min={-180} max={180} name="lon" defaultValue={warehouse.longitude ?? ''} />
                    </Field>
                  </div>
                  <div>
                    <button type="submit" className="adm-btn adm-btn-secondary adm-btn-sm" disabled={busy}>
                      {t('common.save')}
                    </button>
                  </div>
                </form>
              </details>

              {me.roles.includes('warehouse_manager') && (
                <details className="crd-inline-details" style={{ marginTop: 0 }}>
                  <summary>{t('stock.newItem')}</summary>
                  <form
                    className="crd-form-stack"
                    style={{ marginTop: 10 }}
                    onSubmit={(e) => void saveControl(e, (f) => api.post('/items', Object.fromEntries(f)))}
                  >
                    <div className="grid2">
                      {['code', 'name', 'name_ar', 'unit'].map((k) => (
                        <Field key={k} label={t('stock.' + k)}>
                          <input name={k} required maxLength={k === 'unit' ? 20 : k === 'code' ? 40 : 120} />
                        </Field>
                      ))}
                    </div>
                    <Field label={t('req.category')}>
                      <select name="category">
                        {['water', 'food', 'shelter', 'health', 'hygiene', 'clothing', 'other'].map((c) => (
                          <option key={c} value={c}>
                            {t('cat.' + c, c)}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <div>
                      <button type="submit" className="adm-btn adm-btn-secondary adm-btn-sm" disabled={busy}>
                        {t('common.save')}
                      </button>
                    </div>
                  </form>
                </details>
              )}

              {me.coordinator_orgs.length > 0 && (
                <details className="crd-inline-details" style={{ marginTop: 0 }}>
                  <summary>{t('stock.newSite')}</summary>
                  <form
                    className="crd-form-stack"
                    style={{ marginTop: 10 }}
                    onSubmit={(e) => void saveControl(e, (f) => api.post('/warehouses', Object.fromEntries(f)))}
                  >
                    <Field label={t('admin.orgs')}>
                      <select name="org_id">
                        {orgs.data
                          ?.filter((o) => me.coordinator_orgs.includes(o.id))
                          .map((o) => (
                            <option key={o.id} value={o.id}>
                              {o.name}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <Field label={t('stock.name')}>
                      <input name="name" required maxLength={120} />
                    </Field>
                    <div>
                      <button type="submit" className="adm-btn adm-btn-secondary adm-btn-sm" disabled={busy}>
                        {t('common.save')}
                      </button>
                    </div>
                  </form>
                </details>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: HANDLE STOCK REQUESTS */}
      {warehouse && tab === 'requests' && (
        <div role="tabpanel">
          <ReviewReservations key={warehouse.id} site={warehouse} reload={reloadAll} />
        </div>
      )}

      {/* TAB 3: STOCK ALERTS & THRESHOLDS */}
      {warehouse && tab === 'alerts' && (
        <div className="adm-panel crd-stack" role="tabpanel">
          <div className="adm-panel-head">
            <h2 id="alerts">{t('stock.alerts')}</h2>
            <StatusBadge tone={alertCount > 0 ? 'warn' : 'ok'}>{alertCount}</StatusBadge>
          </div>
          {alertCount === 0 ? (
            <Empty />
          ) : (
            <ul className="crd-simple-list">
              {alerts.data?.map((a, i) => (
                <li key={i}>
                  <span className="crd-org-inline">
                    <AlertTriangle size={14} className="crd-num-remaining" aria-hidden="true" />
                    <strong>{t('stock.' + a.kind)}</strong> · {lang === 'ar' ? a.item_ar : a.item}
                  </span>
                  <strong>
                    {a.quantity} {a.unit} {a.threshold !== undefined && `/ ${a.threshold}`}
                  </strong>
                </li>
              ))}
            </ul>
          )}

          <details className="crd-inline-details">
            <summary>{t('stock.threshold')}</summary>
            <form
              className="crd-form-stack"
              style={{ marginTop: 10 }}
              onSubmit={(e) =>
                void saveControl(e, (f) =>
                  request('PUT', '/warehouses/' + warehouse.id + '/threshold', {
                    item_id: f.get('item'),
                    minimum: Number(f.get('min')),
                    maximum: Number(f.get('max')),
                  }),
                )
              }
            >
              {productSelect}
              <div className="grid2">
                <Field label={t('stock.min')}>
                  <input type="number" name="min" min={0} max={1000000} required />
                </Field>
                <Field label={t('stock.max')}>
                  <input type="number" name="max" min={0} max={1000000} required />
                </Field>
              </div>
              <div>
                <button type="submit" className="adm-btn adm-btn-secondary adm-btn-sm" disabled={busy}>
                  {t('common.save')}
                </button>
              </div>
            </form>
          </details>
        </div>
      )}

      {/* TAB 4: MOVEMENT LEDGER */}
      {warehouse && tab === 'ledger' && history.data && (
        <div className="adm-panel adm-panel-table" role="tabpanel">
          <div className="adm-panel-head crd-panel-pad">
            <h2 id="ledger">{t('stock.ledger')}</h2>
            <StatusBadge tone="neutral">{history.data.total}</StatusBadge>
          </div>
          {history.data.items.length === 0 ? (
            <div className="crd-panel-pad">
              <Empty />
            </div>
          ) : (
            <div className="table-wrap adm-table-wrap">
              <table className="adm-table">
                <thead>
                  <tr>
                    <th>{t('common.updated')}</th>
                    <th>{t('stock.action')}</th>
                    <th>{t('con.product')}</th>
                    <th>{t('req.qty')}</th>
                  </tr>
                </thead>
                <tbody>
                  {history.data.items.map((m) => (
                    <tr key={m.id}>
                      <td>
                        <Id>{fmtTime(m.at)}</Id>
                      </td>
                      <td>
                        <StatusBadge tone="info">{t('move.' + m.kind, m.kind)}</StatusBadge>
                      </td>
                      <td>{lang === 'ar' ? m.item_ar : m.item}</td>
                      <td>
                        <strong>
                          <Id>
                            {m.quantity} {t('unit.' + m.unit, m.unit)}
                          </Id>
                        </strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {history.data.total > 25 && (
            <div className="row crd-panel-pad">
              <button
                type="button"
                className="adm-btn adm-btn-secondary adm-btn-sm"
                disabled={!offset}
                onClick={() => setOffset(offset - 25)}
              >
                {t('stock.prev')}
              </button>
              <button
                type="button"
                className="adm-btn adm-btn-secondary adm-btn-sm"
                disabled={offset + 25 >= history.data.total}
                onClick={() => setOffset(offset + 25)}
              >
                {t('stock.next')}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
