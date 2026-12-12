import { useState } from 'react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { WorkflowDraft } from '../assistant/types'
import type { Area, Item, Me, Org } from '../types'

interface Row {
  id: string
  org_id: string
  opaque_ref: string
  household_size: number | null
}
interface History {
  assessments?: {
    reference: string
    recorded_at: string
    observation: string
    accessibility: string | null
    estimated_people: number | null
  }[]
  contact?: string
  support?: string
  remaining: { item: string; unit: string; quantity: number }[]
  members: { id: string; label: string; support: string }[]
  id: string
  can_edit: boolean
  verified_at: string | null
  reference: string
  version: number
  delivered: { item: string; unit: string; quantity: number }[]
}

type Props = { me: Me; draft: WorkflowDraft | null; clearDraft: () => void }

export default function Households({ me, draft, clearDraft }: Props) {
  const { t, fmtNum, fmtTime, lang } = useI18n()
  const [query, setQuery] = useState('')
  const [fid, setFid] = useState(draft?.household_id ?? '')
  const [token, setToken] = useState('')
  const scopes = [...new Set([...me.coordinator_orgs, ...me.field_orgs])]
  const scopedOrg = scopes.length === 1 ? scopes[0] : ''
  const [size, setSize] = useState('1')
  const [org, setOrg] = useState(draft?.org_id && scopes.includes(draft.org_id) ? draft.org_id : scopes[0])
  const [shareOrg, setShareOrg] = useState('')
  const [qr, setQr] = useState<{ image: string; token: string } | null>(null)
  const [err, setErr] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const [other, setOther] = useState('')
  const [reason, setReason] = useState('')

  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const list = useLoad((s) => api.get<Row[]>('/families', { q: query, org_id: scopedOrg }, s), [query, scopedOrg])
  const detail = useLoad(
    (s) => (fid ? api.get<History>(`/families/${fid}/aid-history`, undefined, s) : Promise.resolve(null)),
    [fid],
  )
  const h = detail.data?.id === fid ? detail.data : null

  function assessment() {
    const form = document.querySelector<HTMLDetailsElement>('#assessment')
    if (form) {
      form.open = true
      form.scrollIntoView({ block: 'start' })
    }
  }
  function select(id: string) {
    const row = list.data?.find((r) => r.id === id)
    if (row && scopes.includes(row.org_id)) setOrg(row.org_id)
    setFid(id)
    setQr(null)
    setOther('')
    setReason('')
  }
  async function save(fn: () => Promise<void>) {
    setErr(null)
    setBusy(true)
    try {
      await fn()
      list.reload()
      detail.reload()
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('family.title')}</h1>
        </div>
      </header>
      <ErrorBox error={err || list.error || detail.error || orgs.error || areas.error} onRetry={list.reload} />

      <div className="crd-two-col">
        <div className="adm-panel">
          <Field label={t('family.find')}>
            <input value={query} onChange={(e) => setQuery(e.target.value)} />
          </Field>

          {list.loading && !list.data && <Loading />}
          {list.data?.length === 0 && <Empty text={t('space.noVisit')} />}
          {list.data && list.data.length > 0 && (
            <div className="crd-hh-list">
              {list.data.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  className={`crd-hh-row ${fid === r.id ? 'is-active' : ''}`}
                  onClick={() => select(r.id)}
                >
                  <Id>{r.opaque_ref}</Id> · {fmtNum(r.household_size)}
                </button>
              ))}
            </div>
          )}

          <form
            className="crd-subblock crd-create-team"
            onSubmit={(e) => {
              e.preventDefault()
              void save(async () => {
                const row = await api.post<History>('/families/qr/lookup', { token: token.trim() })
                select(row.id)
              })
            }}
          >
            <Field label={t('family.token')}>
              <input dir="ltr" value={token} onChange={(e) => setToken(e.target.value)} required />
            </Field>
            <button type="submit" className="adm-btn adm-btn-secondary" disabled={busy}>
              {t('family.lookup')}
            </button>
          </form>
        </div>

        <div id="new-household" className="adm-panel">
          <h2>{t('family.create')}</h2>
          <form
            className="crd-form-stack"
            onSubmit={(e) => {
              e.preventDefault()
              const f = new FormData(e.currentTarget)
              void save(async () => {
                const row = await api.post<{ id: string }>('/families', {
                  org_id: org,
                  household_size: Number(size),
                  area_id: f.get('area') || null,
                  contact: f.get('contact') || null,
                  support: f.get('support') || null,
                })
                select(row.id)
              })
            }}
          >
            <Field label={t('admin.orgs')}>
              <select value={org} onChange={(e) => setOrg(e.target.value)}>
                {orgs.data
                  ?.filter((o) => scopes.includes(o.id))
                  .map((o) => (
                    <option value={o.id} key={o.id}>
                      {o.name}
                    </option>
                  ))}
              </select>
            </Field>
            <div className="grid2">
              <Field label={t('family.size')}>
                <input
                  type="number"
                  min={1}
                  max={200}
                  value={size}
                  onChange={(e) => setSize(e.target.value)}
                  required
                />
              </Field>
              <Field label={t('req.area')}>
                <select name="area">
                  <option value="">—</option>
                  {areas.data?.map((a) => (
                    <option key={a.id} value={a.id}>
                      {lang === 'ar' ? a.name_ar : a.name}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <details className="crd-inline-details">
              <summary>{t('field.contactSupport')}</summary>
              <div className="grid2" style={{ marginTop: 8 }}>
                <Field label={t('org.contact')}>
                  <input name="contact" maxLength={160} />
                </Field>
                <Field label={t('field.support')}>
                  <input name="support" maxLength={300} />
                </Field>
              </div>
            </details>
            <button type="submit" className="adm-btn adm-btn-primary" disabled={busy}>
              {t('common.save')}
            </button>
          </form>
        </div>
      </div>

      <Assessment
        key={org + fid}
        draft={draft}
        onSaved={() => {
          detail.reload()
          if (draft) clearDraft()
        }}
        org={org}
        rows={list.data?.filter((r) => r.org_id === org) ?? []}
        selected={list.data?.some((r) => r.id === fid && r.org_id === org) ? fid : ''}
      />

      {h && (
        <section className="adm-panel">
          <div className="adm-panel-head">
            <div>
              <h2>
                <Id>{h.reference}</Id>
              </h2>
              {h.contact && (
                <p className="adm-panel-sub">
                  {t('org.contact')} · <bdi>{h.contact}</bdi>
                </p>
              )}
              {h.support && (
                <p className="adm-panel-sub">
                  {t('field.support')} · <bdi>{h.support}</bdi>
                </p>
              )}
            </div>
            <div className="crd-row-actions">
              {list.data?.some((r) => r.id === h.id && r.org_id === org) && (
                <button type="button" className="adm-btn adm-btn-secondary adm-btn-sm" onClick={assessment}>
                  {t('space.follow')}
                </button>
              )}
              {h.can_edit && me.coordinator_orgs.length > 0 && !h.verified_at && (
                <button
                  type="button"
                  className="adm-btn adm-btn-primary adm-btn-sm"
                  disabled={busy}
                  onClick={() =>
                    void save(async () => {
                      await api.post(`/families/${fid}/verify`, { expected_version: h.version })
                    })
                  }
                >
                  {t('family.verify')}
                </button>
              )}
            </div>
          </div>

          <div className="crd-two-col">
            <div className="crd-subcard">
              <h3>{t('family.history')}</h3>
              {h.delivered.length === 0 ? (
                <Empty />
              ) : (
                <ul className="crd-simple-list">
                  {h.delivered.map((d) => (
                    <li key={d.item + d.unit}>
                      <span>{d.item}</span>
                      <strong className="crd-num-delivered">
                        {fmtNum(d.quantity)} {d.unit}
                      </strong>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="crd-subcard">
              <h3>{t('cov.outstanding')}</h3>
              {h.remaining.length === 0 ? (
                <Empty />
              ) : (
                <ul className="crd-simple-list">
                  {h.remaining.map((r) => (
                    <li key={r.item + r.unit}>
                      <span>{r.item}</span>
                      <strong className="crd-num-remaining">
                        {r.quantity} {r.unit}
                      </strong>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {!!h.assessments?.length && (
            <details className="crd-inline-details">
              <summary>{t('field.history')}</summary>
              <ul className="crd-simple-list">
                {h.assessments.map((a) => (
                  <li key={a.reference}>
                    <div>
                      <Id>{a.reference}</Id> · {fmtTime(a.recorded_at)} · <bdi>{a.observation}</bdi>
                      {a.accessibility && (
                        <p>
                          <bdi>{a.accessibility}</bdi>
                        </p>
                      )}
                      {a.estimated_people != null && (
                        <p>
                          {t('field.people')} · {fmtNum(a.estimated_people)}
                        </p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </details>
          )}

          {list.data?.some((r) => r.id === fid) && (
            <details className="crd-inline-details">
              <summary>{t('field.members')}</summary>
              <ul className="crd-simple-list">
                {h.members.map((m) => (
                  <li key={m.id}>
                    <bdi>{m.label}</bdi> · <bdi>{m.support}</bdi>
                  </li>
                ))}
              </ul>
              <form
                className="crd-subblock"
                onSubmit={(e) => {
                  e.preventDefault()
                  const form = e.currentTarget
                  void save(async () => {
                    await api.post(`/families/${fid}/members`, Object.fromEntries(new FormData(form)))
                    form.reset()
                  })
                }}
              >
                <div className="grid2">
                  <Field label={t('field.member')}>
                    <input name="label" required maxLength={80} />
                  </Field>
                  <Field label={t('field.support')}>
                    <input name="support" maxLength={160} />
                  </Field>
                </div>
                <button type="submit" className="adm-btn adm-btn-secondary adm-btn-sm" disabled={busy}>
                  {t('common.save')}
                </button>
              </form>
            </details>
          )}

          {h.can_edit && me.coordinator_orgs.length > 0 && (
            <div className="crd-hh-admin-actions">
              <details className="crd-inline-details">
                <summary>{t('family.share')}</summary>
                <div className="grid2" style={{ marginTop: 8 }}>
                  <Field label={t('admin.orgs')}>
                    <select value={shareOrg} onChange={(e) => setShareOrg(e.target.value)}>
                      <option value="">—</option>
                      {orgs.data?.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.name}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label={t('common.reason')}>
                    <input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} />
                  </Field>
                </div>
                <button
                  type="button"
                  className="adm-btn adm-btn-secondary adm-btn-sm"
                  disabled={busy || !reason.trim() || !shareOrg}
                  onClick={() =>
                    window.confirm(t('space.confirm')) &&
                    void save(async () => {
                      await api.post(`/families/${fid}/share`, {
                        destination: shareOrg,
                        reason,
                        expected_version: h.version,
                      })
                    })
                  }
                >
                  {t('family.share')}
                </button>
              </details>

              <button
                type="button"
                className="adm-btn adm-btn-secondary adm-btn-sm"
                disabled={busy}
                onClick={() => {
                  if (window.confirm(t('family.revoke')))
                    void save(async () => {
                      setQr(await api.post(`/families/${fid}/qr/rotate`, { expected_version: h.version }))
                    })
                }}
              >
                {t('family.rotate')}
              </button>

              {qr && (
                <div className="crd-qr-card">
                  <img src={qr.image} alt={t('family.token')} width={180} height={180} />
                  <div>
                    <p className="user-text">
                      <Id>{qr.token}</Id>
                    </p>
                    <a className="adm-btn adm-btn-secondary adm-btn-sm" href={qr.image} download={h.reference + '.svg'}>
                      {t('family.download')}
                    </a>
                  </div>
                </div>
              )}

              <details className="crd-inline-details">
                <summary>{t('family.merge')}</summary>
                <form
                  style={{ marginTop: 8 }}
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (window.confirm(t('family.confirmMerge')))
                      void save(async () => {
                        const row = await api.post<History>(`/families/${fid}/merge`, {
                          destination: other,
                          reason,
                          expected_version: h.version,
                        })
                        select(row.id)
                      })
                  }}
                >
                  <div className="grid2">
                    <Field label={t('family.keep')}>
                      <select value={other} onChange={(e) => setOther(e.target.value)} required>
                        <option value="">—</option>
                        {list.data
                          ?.filter((r) => r.id !== fid)
                          .map((r) => (
                            <option key={r.id} value={r.id}>
                              {r.opaque_ref}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <Field label={t('family.reason')}>
                      <input required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
                    </Field>
                  </div>
                  <button type="submit" className="adm-btn adm-btn-danger-ghost adm-btn-sm" disabled={busy || !other}>
                    {t('family.merge')}
                  </button>
                </form>
              </details>
            </div>
          )}
        </section>
      )}
    </section>
  )
}

function Assessment({
  org,
  rows,
  selected,
  onSaved,
  draft,
}: {
  draft: WorkflowDraft | null
  org: string
  rows: Row[]
  selected: string
  onSaved: () => void
}) {
  const { t, lang } = useI18n()
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const items = useLoad((s) => api.get<Item[]>('/items', undefined, s), [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [receipt, setReceipt] = useState('')
  const [key, setKey] = useState(newId)
  const [kind, setKind] = useState('goods')
  return (
    <details id="assessment" className="adm-panel">
      <summary className="crd-details-title">{t('field.title')}</summary>
      <form
        key={selected}
        className="crd-form-stack"
        style={{ marginTop: 12 }}
        onSubmit={async (e) => {
          e.preventDefault()
          const form = e.currentTarget
          const f = new FormData(form)
          const product = items.data?.find((i) => i.id === f.get('product'))
          setBusy(true)
          setError(null)
          try {
            const r = await api.post<{ receipt_ref: string }>('/intake/field', {
              submission_id: key,
              org_id: org,
              area_id: f.get('area'),
              accessibility: f.get('accessibility') || null,
              fix:
                f.get('lat') !== '' || f.get('lon') !== ''
                  ? {
                      lat: f.get('lat') === '' ? null : Number(f.get('lat')),
                      lon: f.get('lon') === '' ? null : Number(f.get('lon')),
                      observed_at: f.get('observed') ? new Date(String(f.get('observed'))).toISOString() : null,
                      accuracy_m: f.get('accuracy') ? Number(f.get('accuracy')) : null,
                    }
                  : null,
              family_id: f.get('household') || null,
              text: f.get('observation'),
              people: f.get('people') ? Number(f.get('people')) : null,
              needs:
                kind === 'service'
                  ? [{ kind: 'service', label: f.get('service'), category: f.get('category') }]
                  : kind === 'goods' && product
                    ? [
                        {
                          kind: 'goods',
                          label: product.name,
                          category: product.category,
                          quantity: Number(f.get('quantity')),
                          unit: product.unit,
                        },
                      ]
                    : [],
            })
            setReceipt(r.receipt_ref)
            setKey(newId())
            form.reset()
            setKind('goods')
            onSaved()
          } catch (err) {
            setError(err)
          } finally {
            setBusy(false)
          }
        }}
      >
        <div className="grid4">
          <Field label={t('field.household')}>
            <select name="household" key={selected} defaultValue={selected || draft?.household_id || ''}>
              <option value="">{t('field.area')}</option>
              {rows.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.opaque_ref}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('field.affectedArea')}>
            <select required name="area">
              <option value="">—</option>
              {areas.data?.map((a) => (
                <option key={a.id} value={a.id}>
                  {lang === 'ar' ? a.name_ar : a.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('field.people')}>
            <input name="people" type="number" min={1} max={1000000} />
          </Field>
          <Field label={t('field.needType')}>
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              {['goods', 'service', 'observation'].map((k) => (
                <option key={k} value={k}>
                  {t('field.' + k)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label={t('field.observations')}>
          <textarea name="observation" defaultValue={draft?.evidence ?? ''} required maxLength={4000} rows={3} />
        </Field>
        {kind === 'service' && (
          <div className="grid2">
            <Field label={t('req.category')}>
              <select name="category">
                {['health', 'transport', 'shelter', 'other'].map((c) => (
                  <option key={c} value={c}>
                    {t('cat.' + c)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('req.label')}>
              <input name="service" required maxLength={300} />
            </Field>
          </div>
        )}
        {kind === 'goods' && (
          <div className="grid2">
            <Field label={t('con.product')}>
              <select required key={items.data ? 'loaded' : 'loading'} name="product" defaultValue={draft?.item_id ?? ''}>
                <option value="">—</option>
                {items.data?.map((i) => (
                  <option key={i.id} value={i.id}>
                    {lang === 'ar' ? i.name_ar : i.name} · {i.unit}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={t('req.qty')}>
              <input required name="quantity" defaultValue={draft?.quantity ?? ''} type="number" min={1} max={1000000} />
            </Field>
          </div>
        )}
        <details className="crd-inline-details">
          <summary>{t('field.siteNotes')}</summary>
          <div className="grid4" style={{ marginTop: 8 }}>
            <Field label={t('field.accessibility')}>
              <input name="accessibility" maxLength={200} />
            </Field>
            <Field label={t('vol.lat')}>
              <input type="number" name="lat" step="any" min={-90} max={90} />
            </Field>
            <Field label={t('vol.lon')}>
              <input type="number" name="lon" step="any" min={-180} max={180} />
            </Field>
            <Field label={t('field.fixTime')}>
              <input type="datetime-local" name="observed" />
            </Field>
            <Field label={t('field.accuracy')}>
              <input type="number" name="accuracy" min={0} max={100000} step="any" />
            </Field>
          </div>
        </details>
        <div className="row">
          <button type="submit" className="adm-btn adm-btn-primary" disabled={busy}>
            {t('field.save')}
          </button>
          {receipt && (
            <p role="status">
              {t('common.saved')} · <Id>{receipt}</Id>
            </p>
          )}
        </div>
        <ErrorBox error={error || areas.error || items.error} />
      </form>
    </details>
  )
}
