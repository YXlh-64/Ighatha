import { useRef, useState } from 'react'
import { ArrowRight, Truck } from 'lucide-react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { WorkflowDraft } from '../assistant/types'
import type { Item, WarehouseRow } from '../types'
import { StatusBadge } from './admin/AdminUi'

interface Site {
  id: string
  name: string
  managed: boolean
}
interface Transfer {
  id: string
  state: string
  source_wh: string
  destination_wh: string
  item_id: string
  requested: number
  approved: number
  received: number
  in_transit: number
  version: number
}

function transferTone(state: string) {
  if (state === 'received' || state === 'completed') return 'ok' as const
  if (state === 'rejected' || state === 'cancelled' || state === 'discrepancy') return 'danger' as const
  if (state === 'dispatched' || state === 'reserved') return 'info' as const
  return 'warn' as const
}

type Props = { org: string; site: string; draft: WorkflowDraft | null; clearDraft: () => void }

export default function Transfers({ org, site, draft, clearDraft }: Props) {
  const { t, lang, fmtNum } = useI18n()
  const sites = useLoad((s) => api.get<Site[]>('/transfer-sites', undefined, s), [])
  const items = useLoad((s) => api.get<Item[]>('/items', undefined, s), [])
  const stock = useLoad((s) => api.get<WarehouseRow[]>('/warehouses', undefined, s), [])
  const rows = useLoad((s) => api.get<Transfer[]>('/transfers', undefined, s), [], 10000)

  const [src, setSrc] = useState(draft?.source ?? '')
  const [dst, setDst] = useState(draft?.destination ?? '')
  const [sku, setSku] = useState(draft?.item_id ?? '')
  const [qty, setQty] = useState(draft ? String(draft.quantity ?? '') : '1')
  const [amount, setAmount] = useState('1')
  const [batch, setBatch] = useState('')
  const [selected, setSelected] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const retry = useRef({ body: '', key: '' })

  const localSites = stock.data?.filter((w) => !org || w.org_id === org).map((w) => w.id) ?? []
  const filtered = rows.data?.filter((r) =>
    (!org || localSites.includes(r.source_wh) || localSites.includes(r.destination_wh)) &&
    (!site || r.source_wh === site || r.destination_wh === site),
  )
  const sel = filtered?.find((r) => r.id === selected)
  const name = (id: string) => sites.data?.find((s) => s.id === id)?.name
  const label = (id: string) => {
    const i = items.data?.find((item) => item.id === id)
    return i && (lang === 'ar' ? i.name_ar : i.name)
  }

  async function post(path: string, body: object) {
    if (busy) return
    const signature = JSON.stringify([path, body])
    if (retry.current.body !== signature) retry.current = { body: signature, key: newId() }
    setBusy(true)
    setError(null)
    try {
      const result = await api.post<Transfer>(path, body, { idempotencyKey: retry.current.key })
      retry.current = { body: '', key: '' }
      setSelected(result.id)
      rows.reload()
      stock.reload()
      if (draft && path === '/transfers') clearDraft()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  function action(step: string, extra: object = {}) {
    if (sel && window.confirm(t('tr.confirm') + ' ' + t('tr.' + step) + ' · ' + label(sel.item_id) + '?'))
      void post(`/transfers/${sel.id}/${step}`, { expected_version: sel.version, ...extra })
  }

  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('tr.title')}</h1>
        </div>
      </header>
      <ErrorBox error={error || sites.error || items.error || stock.error || rows.error} onRetry={rows.reload} />

      <div className="crd-two-col">
        <form
          id="proposal"
          className="adm-panel crd-form-stack"
          onSubmit={(e) => {
            e.preventDefault()
            void post('/transfers', { source_wh: src, destination_wh: dst, item_id: sku, quantity: Number(qty) })
          }}
        >
          <div className="adm-panel-head">
            <h2>{t('tr.new')}</h2>
          </div>
          <Field label={t('tr.from')}>
            <select required value={src} onChange={(e) => setSrc(e.target.value)}>
              <option value="">—</option>
              {sites.data?.map((s) => (
                <option value={s.id} key={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('tr.to')}>
            <select required value={dst} onChange={(e) => setDst(e.target.value)}>
              <option value="">—</option>
              {sites.data
                ?.filter((s) => s.id !== src && (s.managed || sites.data?.find((w) => w.id === src)?.managed))
                .map((s) => (
                  <option value={s.id} key={s.id}>
                    {s.name}
                  </option>
                ))}
            </select>
          </Field>
          <div className="grid2">
            <Field label={t('con.product')}>
              <select name="product" required value={sku} onChange={(e) => setSku(e.target.value)}>
                <option value="">—</option>
                {items.data?.map((i) => (
                  <option key={i.id} value={i.id}>
                    {label(i.id)} ({i.unit})
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('req.qty')}>
              <input required type="number" min={1} max={1000000} value={qty} onChange={(e) => setQty(e.target.value)} />
            </Field>
          </div>
          <button type="submit" className="adm-btn adm-btn-primary" disabled={busy || src === dst}>
            <Truck size={15} aria-hidden="true" />
            {t('tr.new')}
          </button>
        </form>

        <div className="adm-panel">
          <div className="adm-panel-head">
            <h2>{t('tr.title')}</h2>
            <StatusBadge tone="neutral">{filtered?.length ?? 0}</StatusBadge>
          </div>
          {!filtered ? (
            <Loading />
          ) : filtered.length === 0 ? (
            <Empty />
          ) : (
            <div className="crd-hh-list">
              {filtered.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  className={`crd-hh-row ${selected === r.id ? 'is-active' : ''}`}
                  onClick={() => {
                    setSelected(r.id)
                    setBatch('')
                    setAmount(String(r.in_transit || r.requested))
                    setReason('')
                  }}
                >
                  <div>
                    <strong>{label(r.item_id)}</strong>
                    <div className="crd-cell-sub">
                      {name(r.source_wh)} <ArrowRight size={12} className="forward" style={{ verticalAlign: 'middle' }} />{' '}
                      {name(r.destination_wh)}
                    </div>
                  </div>
                  <StatusBadge tone={transferTone(r.state)}>{t('tr.' + r.state)}</StatusBadge>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {sel && (
        <div className="adm-panel crd-form-stack">
          <div className="adm-panel-head">
            <div>
              <h2>
                {label(sel.item_id)} · {name(sel.source_wh)} {lang === 'ar' ? '←' : '→'} {name(sel.destination_wh)}
              </h2>
            </div>
            <StatusBadge tone={transferTone(sel.state)}>{t('tr.' + sel.state)}</StatusBadge>
          </div>
          <div className="crd-lot-status">
            <span>
              {t('tr.requested')}: <b>{fmtNum(sel.requested)}</b>
            </span>
            <span>
              {t('tr.transit')}: <b>{fmtNum(sel.in_transit)}</b>
            </span>
            <span>
              {t('tr.received')}: <b className="crd-num-delivered">{fmtNum(sel.received)}</b>
            </span>
          </div>

          {['requested', 'dispatched', 'partially_received', 'discrepancy'].includes(sel.state) && (
            <Field label={t('req.qty')}>
              <input type="number" min={1} value={amount} onChange={(e) => setAmount(e.target.value)} />
            </Field>
          )}

          {sel.state === 'requested' && sites.data?.find((s) => s.id === sel.source_wh)?.managed && (
            <div className="crd-form-stack">
              <Field label={t('tr.batch')}>
                <select value={batch} onChange={(e) => setBatch(e.target.value)}>
                  <option value="">—</option>
                  {stock.data
                    ?.find((w) => w.id === sel.source_wh)
                    ?.lots.filter((l) => l.item_id === sel.item_id && l.available > 0)
                    .map((l) => (
                      <option key={l.id} value={l.id}>
                        {l.item} · {fmtNum(l.available)} · {l.id.slice(-8)}
                      </option>
                    ))}
                </select>
              </Field>
              <button
                type="button"
                className="adm-btn adm-btn-primary"
                disabled={!batch || busy || Number(amount) < 1}
                onClick={() => action('approve', { quantity: Number(amount), lot_id: batch })}
              >
                {t('tr.approve')}
              </button>
            </div>
          )}

          {sel.state === 'awaiting_destination' && sites.data?.find((s) => s.id === sel.destination_wh)?.managed && (
            <button type="button" className="adm-btn adm-btn-primary" disabled={busy} onClick={() => action('endorse')}>
              {t('tr.endorse')}
            </button>
          )}

          {['requested', 'awaiting_destination'].includes(sel.state) && (
            <div className="crd-create-team">
              <Field label={t('common.reason')}>
                <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
              </Field>
              <button
                type="button"
                className="adm-btn adm-btn-danger-ghost"
                disabled={busy || !reason.trim()}
                onClick={() => action('reject', { reason })}
              >
                {t('tr.reject')}
              </button>
            </div>
          )}

          <div className="crd-row-actions">
            {sel.state === 'reserved' && sites.data?.find((s) => s.id === sel.source_wh)?.managed && (
              <button type="button" className="adm-btn adm-btn-primary" disabled={busy} onClick={() => action('dispatch')}>
                {t('tr.dispatch')}
              </button>
            )}
            {['awaiting_destination', 'requested', 'reserved'].includes(sel.state) && (
              <button
                type="button"
                className="adm-btn adm-btn-danger-ghost"
                disabled={busy}
                onClick={() => action('cancel')}
              >
                {t('tr.cancel')}
              </button>
            )}
          </div>

          {sel.in_transit > 0 && sites.data?.find((s) => s.id === sel.destination_wh)?.managed && (
            <div className="crd-form-stack">
              <button
                type="button"
                className="adm-btn adm-btn-primary"
                disabled={busy || Number(amount) < 1 || Number(amount) > sel.in_transit}
                onClick={() => action('receive', { quantity: Number(amount) })}
              >
                {t('tr.receive')}
              </button>
              <div className="crd-create-team">
                <Field label={t('family.reason')}>
                  <input value={reason} onChange={(e) => setReason(e.target.value)} />
                </Field>
                <button
                  type="button"
                  className="adm-btn adm-btn-danger-ghost"
                  disabled={busy || !reason.trim() || Number(amount) < 1}
                  onClick={() => action('loss', { quantity: Number(amount), reason })}
                >
                  {t('tr.loss')}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
