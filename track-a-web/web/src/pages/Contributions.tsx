import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Calendar,
  CheckCircle2,
  ClipboardList,
  HandHeart,
  History,
  MapPin,
  PackageOpen,
  PackagePlus,
  Plus,
  Trash2,
  Truck,
} from 'lucide-react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { DonationDraft, DraftLine } from '../assistant/types'
import type { Item, Me, MyTask, Org } from '../types'

type Line = {
  id: string
  name: string
  name_ar: string
  unit: string
  condition: string
  batch: string
  expires_at: string | null
  offered: number
  received: number
  accepted: number
}
type Offer = {
  id: string
  org_id: string
  status: string
  version: number
  method: string
  location: string
  availability: string
  notes: string
  items: Line[]
  actions: string[]
  history: { status: string; at: string; note: string }[]
}
type Site = { id: string; name: string }
type PersonalTab = 'donate' | 'history' | 'volunteer'

// Keep the same key when the response is lost and the operator retries the same form.
function useSubmission() {
  const pending = useRef({ signature: '', key: '' })
  const [busy, setBusy] = useState(false),
    [error, setError] = useState<unknown>()
  async function post(path: string, body: object, done: () => void | Promise<void>) {
    if (busy) return
    const signature = JSON.stringify([path, body])
    if (signature !== pending.current.signature) pending.current = { signature, key: newId() }
    setError(null)
    setBusy(true)
    try {
      await api.post(path, body, { idempotencyKey: pending.current.key })
      await done()
      pending.current.signature = ''
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }
  return { post, busy, error }
}

export function AssociationApplication() {
  const { t } = useI18n()
  const registration = useSubmission()
  const [submitted, setSubmitted] = useState(false)
  return (
    <section className="card narrow">
      <span className="kicker">{t('space.group')}</span>
      <h1>{t('org.register')}</h1>
      <p>{t('org.instructions')}</p>
      {submitted ? (
        <p role="status" className="alert alert-ok">
          {t('org.pending')}
        </p>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const name = new FormData(e.currentTarget).get('name')
            void registration.post('/organization-applications', { name }, () => setSubmitted(true))
          }}
        >
          <Field label={t('org.name')}>
            <input dir="auto" required name="name" maxLength={120} />
          </Field>
          <button disabled={registration.busy}>{t('con.applyOrg')}</button>
        </form>
      )}
      <ErrorBox error={registration.error} />
    </section>
  )
}

function initialTab(section: string | null): PersonalTab {
  if (section === 'donations' || section?.startsWith('donation-')) return 'history'
  if (section === 'volunteer' || section === 'enroll') return 'volunteer'
  return 'donate'
}

type Props = { draft: DonationDraft | null; clearDraft: () => void; me: Me; onUpdate: (me: Me) => void; personal: boolean; org: string; params: URLSearchParams }

export default function Contributions({ me, onUpdate, personal, org, params, draft, clearDraft }: Props) {
  const { t } = useI18n()
  const [tab, setTab] = useState<PersonalTab>(() => initialTab(params.get('section')))
  const [offset, setOffset] = useState(0)
  const [association, setAssociation] = useState('')
  const [queue, setQueue] = useState(params.get('queue') ?? '')
  const site = params.get('site')
  const record = params.get('record')

  useEffect(() => {
    const sec = params.get('section')
    if (sec) setTab(initialTab(sec))
  }, [params])

  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])
  const tasks = useLoad(
    (s) => (personal && me.volunteer_id ? api.get<MyTask[]>('/tasks', undefined, s) : Promise.resolve([])),
    [personal, me.volunteer_id],
  )
  const list = useLoad(
    (s) =>
      api.get<{ items: Offer[]; total: number }>(
        '/donations',
        personal
          ? { view: 'mine', offset, record_id: record }
          : { view: 'incoming', offset, org_id: org, warehouse_id: site, queue, record_id: record },
        s,
      ),
    [personal, org, queue, offset, site, record],
  )
  const join = useSubmission()
  const active = tasks.data?.filter((task) =>
    ['accepted', 'assigned', 'in_progress', 'reassign_requested'].includes(task.state),
  )

  if (!personal) {
    return (
      <section className="con-page crd-root">
        <header className="page-head crd-page-head">
          <div className="adm-page-head-text">
            <h1>{t('con.incoming')}</h1>
          </div>
          <div className="crd-tabs" role="tablist" aria-label={t('con.view')}>
            <button
              type="button"
              role="tab"
              aria-selected={queue === ''}
              className={`crd-tab ${queue === '' ? 'is-active' : ''}`}
              onClick={() => {
                setQueue('')
                setOffset(0)
              }}
            >
              {t('inbox.filter.all')}
            </button>
            {me.coordinator_orgs.length > 0 && (
              <button
                type="button"
                role="tab"
                aria-selected={queue === 'review'}
                className={`crd-tab ${queue === 'review' ? 'is-active' : ''}`}
                onClick={() => {
                  setQueue('review')
                  setOffset(0)
                }}
              >
                {t('space.review')}
              </button>
            )}
            <button
              type="button"
              role="tab"
              aria-selected={queue === 'inspection'}
              className={`crd-tab ${queue === 'inspection' ? 'is-active' : ''}`}
              onClick={() => {
                setQueue('inspection')
                setOffset(0)
              }}
            >
              {t('space.inspection')}
            </button>
          </div>
        </header>
        <ErrorBox
          error={list.error || orgs.error}
          onRetry={() => {
            list.reload()
            orgs.reload()
          }}
        />
        {list.loading && <Loading />}
        {list.data?.items.length === 0 && (
          <div className="adm-panel">
            <Empty text={t('space.noQueue')} />
          </div>
        )}
        <div className="con-offers">
          {!list.error &&
            list.data?.items.map((o) => (
              <OfferCard
                key={o.id + o.version}
                offer={o}
                org={orgs.data?.find((x) => x.id === o.org_id)?.name ?? ''}
                reload={list.reload}
              />
            ))}
        </div>
        {!!list.data && list.data.total > 20 && (
          <div className="row crd-pager">
            <button
              type="button"
              className="adm-btn adm-btn-secondary adm-btn-sm"
              disabled={!offset}
              onClick={() => setOffset(offset - 20)}
            >
              {t('stock.prev')}
            </button>
            <button
              type="button"
              className="adm-btn adm-btn-secondary adm-btn-sm"
              disabled={offset + 20 >= list.data.total}
              onClick={() => setOffset(offset + 20)}
            >
              {t('stock.next')}
            </button>
          </div>
        )}
      </section>
    )
  }

  const totalOffers = list.data?.total ?? 0

  return (
    <section className="con-page">
      <header className="con-hero">
        <div className="con-hero-text">
          <span className="con-kicker">
            {t('space.hi')} <bdi>{me.display_name}</bdi>
          </span>
          <h1>{t('space.personal')}</h1>
          <p>{t('con.ui.subtitle')}</p>
        </div>
        {me.volunteer_status && (
          <a className="con-quick-link" href="#/tasks">
            <ClipboardList size={16} aria-hidden="true" />
            <span>
              {t(me.volunteer_id ? 'nav.tasks' : 'vol.profile')}
              {me.volunteer_id && active ? ` · ${active.length}` : ''}
            </span>
            <ArrowRight size={14} className="forward" aria-hidden="true" />
          </a>
        )}
      </header>

      <div className="con-tabs" role="tablist" aria-label={t('con.mode')}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'donate'}
          className={`con-tab ${tab === 'donate' ? 'is-active' : ''}`}
          onClick={() => setTab('donate')}
        >
          <PackagePlus size={18} aria-hidden="true" />
          <span className="con-tab-text">
            <strong>{t('con.donate')}</strong>
            <small>{t('con.ui.donateHint')}</small>
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={tab === 'history'}
          className={`con-tab ${tab === 'history' ? 'is-active' : ''}`}
          onClick={() => setTab('history')}
        >
          <History size={18} aria-hidden="true" />
          <span className="con-tab-text">
            <strong>
              {t('con.history')}
              {list.data && <span className="con-tab-count">{totalOffers}</span>}
            </strong>
            <small>{t('con.ui.historyHint')}</small>
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={tab === 'volunteer'}
          className={`con-tab ${tab === 'volunteer' ? 'is-active' : ''}`}
          onClick={() => setTab('volunteer')}
        >
          <HandHeart size={18} aria-hidden="true" />
          <span className="con-tab-text">
            <strong>{t('con.volunteer')}</strong>
            <small>
              {me.volunteer_status
                ? t(me.volunteer_id ? 'admin.approved' : 'admin.pending')
                : t('con.ui.volunteerHint')}
            </small>
          </span>
        </button>
      </div>

      <ErrorBox error={tasks.error} onRetry={tasks.reload} />

      {tab === 'donate' && (
        <div className="con-panel" role="tabpanel" id="offer">
          <OfferForm
            key={draft ? draft.id + draft.version : 'manual'}
            draft={draft}
            orgs={orgs.data ?? []}
            onSaved={() => {
              if (draft) {
                clearDraft()
                setTab('history')
              }
              setOffset(0)
              void list.reload()
            }}
            onViewHistory={() => setTab('history')}
          />
        </div>
      )}

      {tab === 'history' && (
        <div className="con-panel" role="tabpanel" id="donations">
          <div className="con-section-head">
            <div>
              <h2>{t('con.history')}</h2>
              <p>{t('con.ui.historyDesc')}</p>
            </div>
            <button type="button" className="con-btn-secondary" onClick={() => setTab('donate')}>
              <Plus size={15} aria-hidden="true" />
              {t('con.donate')}
            </button>
          </div>
          <ErrorBox
            error={list.error || orgs.error}
            onRetry={() => {
              list.reload()
              orgs.reload()
            }}
          />
          {list.loading && !list.data && <Loading />}
          {list.data?.items.length === 0 && (
            <div className="con-empty">
              <PackageOpen size={28} aria-hidden="true" />
              <h3>{t('con.ui.noDonationsTitle')}</h3>
              <p>{t('space.noOffers')}</p>
              <button type="button" className="con-btn-primary" onClick={() => setTab('donate')}>
                <PackagePlus size={16} aria-hidden="true" />
                {t('con.donate')}
              </button>
            </div>
          )}
          <div className="con-offers">
            {!list.error &&
              list.data?.items.map((o) => (
                <OfferCard
                  key={o.id + o.version}
                  offer={o}
                  org={orgs.data?.find((x) => x.id === o.org_id)?.name ?? ''}
                  reload={list.reload}
                />
              ))}
          </div>
          {!!list.data && list.data.total > 20 && (
            <div className="con-pager">
              <button
                type="button"
                className="con-btn-secondary"
                disabled={!offset}
                onClick={() => setOffset(offset - 20)}
              >
                {t('stock.prev')}
              </button>
              <button
                type="button"
                className="con-btn-secondary"
                disabled={offset + 20 >= list.data.total}
                onClick={() => setOffset(offset + 20)}
              >
                {t('stock.next')}
              </button>
            </div>
          )}
        </div>
      )}

      {tab === 'volunteer' && (
        <div className="con-panel" role="tabpanel" id="volunteer">
          {!me.volunteer_status ? (
            <div className="con-volunteer-box">
              <div className="con-section-head">
                <div>
                  <h2>{t('con.volunteer')}</h2>
                  <p>{t('site.volunteerBody')}</p>
                </div>
              </div>
              <form
                className="con-form"
                onSubmit={(e) => {
                  e.preventDefault()
                  void join.post('/organizations/' + association + '/volunteer', {}, async () =>
                    onUpdate(await api.get<Me>('/auth/me')),
                  )
                }}
              >
                <Field label={t('admin.orgs')}>
                  <select required value={association} onChange={(e) => setAssociation(e.target.value)}>
                    <option value="">—</option>
                    {orgs.data
                      ?.filter((o) => o.approved)
                      .map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.name}
                        </option>
                      ))}
                  </select>
                </Field>
                <ErrorBox error={join.error} />
                <div>
                  <button type="submit" className="con-btn-primary" disabled={join.busy || !association}>
                    <HandHeart size={16} aria-hidden="true" />
                    {join.busy ? t('common.loading') : t('con.apply')}
                  </button>
                </div>
              </form>
            </div>
          ) : (
            <div className="con-volunteer-box">
              <div className="con-section-head">
                <div>
                  <h2>{t('con.volunteer')}</h2>
                  <p>
                    {me.volunteer_id ? t('con.ui.volunteerApprovedDesc') : t('con.ui.volunteerPendingDesc')}
                  </p>
                </div>
                <span className={`con-status-pill ${me.volunteer_id ? 'tone-ok' : 'tone-warn'}`}>
                  {t(me.volunteer_id ? 'admin.approved' : 'admin.pending')}
                </span>
              </div>
              <div className="con-volunteer-actions">
                <a className="con-btn-primary" href="#/tasks">
                  <ClipboardList size={16} aria-hidden="true" />
                  {t(me.volunteer_id ? 'nav.tasks' : 'vol.profile')}
                  {me.volunteer_id && active ? ` (${active.length})` : ''}
                </a>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

function OfferForm({
  draft,
  orgs,
  onSaved,
  onViewHistory,
}: {
  draft: DonationDraft | null
  orgs: Org[]
  onSaved: () => void
  onViewHistory: () => void
}) {
  const { t, lang } = useI18n()
  const products = useLoad((s) => api.get<Item[]>('/items', undefined, s), [])
  const [initial] = useState(() => new Map<string, DraftLine>((draft?.items ?? []).map(line => [newId(), line])))
  const [preview, setPreview] = useState<string[] | null>(null)
  const [rows, setRows] = useState(() => initial.size ? [...initial.keys()] : [newId()]),
    [saved, setSaved] = useState(false)
  const submit = useSubmission()
  return (
    <div className="con-offer-wrap">
      <div className="con-section-head">
        <div>
          <h2>{t('con.donate')}</h2>
          <p>{t('con.ui.donateDesc')}</p>
        </div>
      </div>

      {saved && (
        <div className="con-success-banner" role="status">
          <CheckCircle2 size={18} aria-hidden="true" />
          <span>{t('con.SUBMITTED')}</span>
          <button type="button" className="con-btn-secondary" onClick={onViewHistory}>
            {t('con.history')}
            <ArrowRight size={14} className="forward" aria-hidden="true" />
          </button>
        </div>
      )}

      <form
        className="con-form"
        onChange={(e) => {
          e.currentTarget.dataset.edited = 'true'
          setSaved(false)
          setPreview(null)
        }}
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.currentTarget,
            data = new FormData(form)
          const items = rows.map((id) => ({
            item_id: data.get(id + 'item'),
            quantity: Number(data.get(id + 'qty')),
            condition: data.get(id + 'condition'),
            batch: data.get(id + 'batch'),
            expires_at: data.get(id + 'expiry')
              ? new Date(String(data.get(id + 'expiry')) + 'T00:00:00Z').toISOString()
              : null,
          }))
          if (draft && !preview) {
            const label = (name: string) => (form.elements.namedItem(name) as HTMLSelectElement)?.selectedOptions[0]?.text
            const lines = rows.map(id => [
              label(id + 'item'), data.get(id + 'qty'), label(id + 'condition'), data.get(id + 'batch'), data.get(id + 'expiry'),
            ].filter(Boolean).join(' · '))
            const handover = [label('org'), label('method'), data.get('location'), data.get('availability'), data.get('notes')]
            setPreview([...lines, handover.filter(Boolean).join(' · ')])
            return
          }
          void submit.post(
            '/donations',
            {
              org_id: data.get('org') || null,
              method: data.get('method'),
              location: data.get('location'),
              availability: data.get('availability'),
              notes: data.get('notes'),
              items,
            },
            () => {
              form.reset()
              delete form.dataset.edited
              setRows([newId()])
              setSaved(true)
              onSaved()
            },
          )
        }}
      >
        <div className="con-items-list">
          {rows.map((id, i) => (
            <fieldset key={id} className="con-item-card">
              <div className="con-item-head">
                <legend>
                  {t('con.product')} #{i + 1}
                </legend>
                {rows.length > 1 && (
                  <button
                    className="con-remove-btn"
                    type="button"
                    onClick={() => {
                      setPreview(null)
                      setRows(rows.filter(r => r !== id))
                    }}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                    {t('con.remove')}
                  </button>
                )}
              </div>
              {initial.has(id) && <p className="muted" dir="auto">{initial.get(id)?.evidence}</p>}
              <div className="con-grid-2">
                <Field label={t('con.product')}>
                  <select
                    key={draft && products.data ? 'prefilled' : 'manual'}
                    name={id + 'item'}
                    required
                    disabled={!products.data}
                    defaultValue={initial.get(id)?.item_id ?? ''}
                  >
                    <option value="">—</option>
                    {products.data?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {lang === 'ar' ? p.name_ar || p.name : p.name} · {t('unit.' + p.unit, p.unit)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label={t('req.qty')}>
                  <input type="number" name={id + 'qty'} defaultValue={initial.get(id)?.quantity ?? ''} min={1} max={1000000} required />
                </Field>
              </div>
              <div className="con-grid-3">
                <Field label={t('con.condition')}>
                  <select required name={id + 'condition'} defaultValue={initial.get(id)?.condition ?? (draft ? '' : 'new')}>
                    {draft && <option value="">—</option>}
                    {['new', 'used_good', 'damaged'].map((v) => (
                      <option value={v} key={v}>
                        {t('con.' + v)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label={t('con.expiry')}>
                  <input type="date" name={id + 'expiry'} defaultValue={initial.get(id)?.expires_at ?? ''} />
                </Field>
                <Field label={t('con.batch')}>
                  <input name={id + 'batch'} defaultValue={initial.get(id)?.batch ?? ''} maxLength={80} />
                </Field>
              </div>
            </fieldset>
          ))}
        </div>

        <div>
          <button
            className="con-btn-secondary"
            type="button"
            disabled={rows.length >= 30}
            onClick={() => {
              setPreview(null)
              setRows([...rows, newId()])
            }}
          >
            <Plus size={15} aria-hidden="true" />
            {t('con.add')}
          </button>
        </div>

        <hr className="con-divider" />

        <div className="con-grid-2">
          <Field label={t('admin.orgs')}>
            <select name="org">
              <option value="">{t('con.intake')}</option>
              {orgs
                .filter((o) => o.approved)
                .map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
            </select>
          </Field>
          <Field label={t('con.handover')}>
            <select name="method" required defaultValue={draft ? draft.method ?? '' : 'dropoff'}>
              {draft && <option value="">—</option>}
              {['dropoff', 'pickup'].map((m) => (
                <option key={m} value={m}>
                  {t('con.' + m)}
                </option>
              ))}
            </select>
          </Field>
        </div>

        <div className="con-grid-2">
          <Field label={t('con.location')}>
            <input required name="location" defaultValue={draft?.location ?? ''} maxLength={240} />
          </Field>
          <Field label={t('con.when')}>
            <input required name="availability" defaultValue={draft?.availability ?? ''} maxLength={160} />
          </Field>
        </div>

        <Field label={t('con.notes')}>
          <textarea rows={2} name="notes" maxLength={500} />
        </Field>

        <ErrorBox error={submit.error || products.error} onRetry={products.reload} />

        {preview && <section aria-live="polite">
          <h3>{t('assistant.preview')}</h3>
          <ul>{preview.map((line, i) => <li key={i}><bdi>{line}</bdi></li>)}</ul>
        </section>}
        <div className="con-submit-row">
          <button type="submit" className="con-btn-primary" disabled={submit.busy || !products.data}>
            <PackagePlus size={16} aria-hidden="true" />
            {submit.busy ? t('common.loading') : t(draft && !preview ? 'assistant.preview' : 'con.submit')}
          </button>
        </div>
      </form>
    </div>
  )
}

function offerTone(status: string): string {
  if (['ACCEPTED', 'INSPECTED', 'STOCKED', 'RECEIVED'].includes(status)) return 'tone-ok'
  if (['REJECTED', 'CANCELLED'].includes(status)) return 'tone-danger'
  return 'tone-warn'
}

function OfferCard({ offer: o, org, reload }: { offer: Offer; org: string; reload: () => void }) {
  const { t, lang, fmtTime } = useI18n()
  const [action, setAction] = useState(o.actions[0] || '')
  const submit = useSubmission()
  const sites = useLoad(
    (s) =>
      action === 'accept'
        ? api.get<Site[]>('/organizations/' + o.org_id + '/receiving-sites', undefined, s)
        : Promise.resolve([]),
    [action, o.org_id],
  )
  return (
    <article className="con-offer-card" id={'donation-' + o.id}>
      <div className="con-offer-head">
        <div>
          <h3>
            <bdi>{org || t('con.intake')}</bdi>
          </h3>
          <div className="con-offer-meta">
            <span>
              <Truck size={14} aria-hidden="true" />
              {t('con.' + o.method)}
            </span>
            <span>
              <MapPin size={14} aria-hidden="true" />
              <bdi dir="auto">{o.location}</bdi>
            </span>
            <span>
              <Calendar size={14} aria-hidden="true" />
              <bdi dir="auto">{o.availability}</bdi>
            </span>
          </div>
        </div>
        <span className={`con-status-pill ${offerTone(o.status)}`}>{t('con.' + o.status)}</span>
      </div>

      {o.notes && (
        <p className="con-offer-notes" dir="auto">
          {o.notes}
        </p>
      )}

      <ul className="con-offer-items">
        {o.items.map((l) => (
          <li key={l.id}>
            <strong>{lang === 'ar' ? l.name_ar || l.name : l.name}</strong>
            <span>
              {t('con.promised')}: <b>{l.offered}</b> {t('unit.' + l.unit, l.unit)}
            </span>
            <span>
              {t('con.received')}: <b>{l.received}</b>
            </span>
            <span>
              {t('con.acceptedQty')}: <b>{l.accepted}</b>
            </span>
            <span className="con-mini-tag">{t('con.' + l.condition)}</span>
            {l.batch && <span className="con-mini-tag">{l.batch}</span>}
            {l.expires_at && <span className="con-mini-tag">{fmtTime(l.expires_at)}</span>}
          </li>
        ))}
      </ul>

      <details className="con-offer-timeline">
        <summary>{t('con.timeline')}</summary>
        <ol className="timeline">
          {o.history.map((h, i) => (
            <li key={i}>
              {fmtTime(h.at)} · {t('con.' + h.status)} <bdi>{h.note}</bdi>
            </li>
          ))}
        </ol>
      </details>

      {o.actions.length > 0 && (
        <form
          className="con-action-form"
          onSubmit={(e) => {
            e.preventDefault()
            const f = new FormData(e.currentTarget)
            if (!window.confirm(t('con.confirm'))) return
            const quantities = Object.fromEntries(
              o.items.filter((l) => f.has(l.id)).map((l) => [l.id, Number(f.get(l.id))]),
            )
            void submit.post(
              '/donations/' + o.id + '/' + action,
              {
                expected_version: o.version,
                note: f.get('note'),
                warehouse_id: f.get('site') || null,
                quantities,
              },
              reload,
            )
          }}
        >
          <Field label={t('stock.action')}>
            <select value={action} onChange={(e) => setAction(e.target.value)}>
              {o.actions.map((a) => (
                <option key={a} value={a}>
                  {t('con.' + a)}
                </option>
              ))}
            </select>
          </Field>
          {action === 'accept' && (
            <Field label={t('stock.site')}>
              <select name="site" defaultValue="" required>
                <option value="">—</option>
                {sites.data?.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {(action === 'receive' || action === 'inspect') &&
            o.items.map((l) => (
              <Field
                key={l.id + action}
                label={
                  (lang === 'ar' ? l.name_ar || l.name : l.name) +
                  ' · ' +
                  t(action === 'receive' ? 'con.received' : 'con.acceptedQty')
                }
              >
                <input
                  type="number"
                  name={l.id}
                  min={action === 'receive' ? l.received : 0}
                  max={action === 'receive' ? l.offered : l.received}
                  required
                />
              </Field>
            ))}
          <Field label={t('con.decisionNote')}>
            <input name="note" maxLength={300} required={['reject', 'arrange'].includes(action)} />
          </Field>
          <ErrorBox error={submit.error || sites.error} onRetry={reload} />
          <div>
            <button
              type="submit"
              className={`adm-btn adm-btn-sm ${['reject', 'cancel'].includes(action) ? 'adm-btn-danger' : 'adm-btn-primary'}`}
              disabled={submit.busy}
            >
              {t('con.' + action)}
            </button>
          </div>
        </form>
      )}
    </article>
  )
}
