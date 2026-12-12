import { useEffect, useRef, useState } from 'react'
import { MapPin } from 'lucide-react'
import { api, ApiError, newId } from '../api'
import { ErrorBox, Field, Id, useAreaName, useLoad, UserText } from '../components'
import { useI18n } from '../i18n'
import type { Area, PreviewResult, Suggestion } from '../types'

const CATEGORIES = ['water', 'food', 'shelter', 'health', 'hygiene', 'clothing', 'transport', 'education', 'livelihood', 'other']
const KINDS = ['goods', 'service', 'other'] as const
const MAX = 4000
const DRAFT_KEY = 'relief.request.draft'

interface Line {
  key: string
  kind: (typeof KINDS)[number]
  category: string
  label: string
  quantity: string
  unit: string
  evidence: string | null
}

interface Draft {
  submissionId: string
  text: string
  areaId: string
  landmark: string
  type?: 'AID'|'SOS'
  severity?: string
}

function loadDraft(): Draft {
  try {
    const d = JSON.parse(sessionStorage.getItem(DRAFT_KEY) ?? '')
    if (d && typeof d.submissionId === 'string') return d
  } catch {
    /* new draft */
  }
  return { submissionId: newId(), text: '', areaId: '', landmark: '' }
}

export default function RequestHelp() {
  const { t } = useI18n()
  const areaName = useAreaName()
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const [draft, setDraft] = useState<Draft>(loadDraft)
  const [lines, setLines] = useState<Line[] | null>(null)
  const [preview, setPreview] = useState<PreviewResult | null>(null)
  const [previewing, setPreviewing] = useState(false)
  const [answer, setAnswer] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [receipt, setReceipt] = useState<string | null>(null)
  const [fix,setFix] = useState<{lat:number;lon:number;accuracy_m:number}|null>(null)
  const [locating,setLocating] = useState(false)
  const [locationError,setLocationError] = useState(false)
  const [retryWithNeeds,setRetryWithNeeds] = useState(false)
  const sos = draft.type === 'SOS'

  function locate() {
    setLocating(true)
    setLocationError(false)
    const fail = () => { setLocationError(true); setLocating(false) }
    if (!navigator.geolocation) return fail()
    navigator.geolocation.getCurrentPosition(({coords})=>{
      setFix({lat:coords.latitude,lon:coords.longitude,accuracy_m:coords.accuracy})
      setLocating(false)
    },fail,{timeout:10000})
  }

  const previewSeq = useRef(0)

  // Keep the draft (and its submission ID) until the outcome is known, so a retry after a
  // network failure reuses the same ID and cannot create a duplicate.
  useEffect(() => {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft))
  }, [draft])

  const setText = (text: string) => {
    previewSeq.current++ // any preview in flight is now late and will be discarded
    setDraft((d) => ({ ...d, text }))
    if (preview) setPreview(null)
    setPreviewing(false)
  }

  async function review() {
    const seq = ++previewSeq.current
    const textAtRequest = draft.text
    setPreviewing(true)
    setError(null)
    try {
      const r = await api.post<PreviewResult>('/intake/preview', { text: textAtRequest })
      if (seq !== previewSeq.current) return // text changed or request sent meanwhile
      setPreview(r)
      setLines(
        (r.suggestion?.needs ?? []).map((n) => ({
          key: newId(),
          kind: n.kind,
          category: n.category,
          label: n.label,
          quantity: n.quantity ? String(n.quantity) : '',
          unit: n.unit ?? '',
          evidence: n.evidence,
        })),
      )
    } catch (e) {
      if (seq !== previewSeq.current) return
      setPreview({ status: 'manual', reason: e instanceof ApiError ? e.code : 'error', provider: null, suggestion: null, dropped_needs: 0, elapsed_ms: 0 })
      setLines((l) => l ?? [])
    } finally {
      if (seq === previewSeq.current) setPreviewing(false)
    }
  }

  async function send(withNeeds: boolean) {
    previewSeq.current++ // discard late previews
    setPreviewing(false)
    setSending(true)
    setRetryWithNeeds(withNeeds)
    setError(null)
    const clarification = preview?.suggestion?.clarification
    const text = clarification && answer.trim() ? `${draft.text}\n\n${clarification}\n${answer.trim()}` : draft.text
    const needs = withNeeds
      ? (lines ?? [])
          .filter((l) => l.label.trim())
          .map((l) => ({
            kind: l.kind,
            category: l.category,
            label: l.label.trim(),
            quantity: l.quantity && Number(l.quantity) > 0 ? Math.floor(Number(l.quantity)) : null,
            unit: l.unit.trim() || null,
            evidence: l.evidence,
          }))
      : []
    const location = fix || draft.areaId || draft.landmark ? { ...fix, area_id: draft.areaId || null, landmark: draft.landmark.trim() || null } : null
    try {
      const r = await api.post<{ receipt_ref: string }>('/intake/requests', {
        submission_id: draft.submissionId,
        type: sos ? 'SOS' : 'AID',
        severity: sos ? draft.severity ?? 'high' : null,
        text,
        location,
        needs,
      })
      setReceipt(r.receipt_ref)
      sessionStorage.removeItem(DRAFT_KEY)
    } catch (e) {
      setError(e)
    } finally {
      setSending(false)
    }
  }

  function reset() {
    setDraft({ submissionId: newId(), text: '', areaId: '', landmark: '' })
    setLines(null)
    setPreview(null)
    setAnswer('')
    setReceipt(null)
    setFix(null)
    setLocationError(false)
    setError(null)
  }

  const updateLine = (key: string, patch: Partial<Line>) => setLines((ls) => (ls ?? []).map((l) => (l.key === key ? { ...l, ...patch } : l)))

  if (receipt) {
    return (
      <section className="card narrow" aria-live="polite">
        <h1>{t('req.done.title')}</h1>
        <p>{t('req.done.body')}</p>
        <p className="receipt">
          {t('common.ref')}: <Id>{receipt}</Id>
        </p>
        <button type="button" onClick={reset}>
          {t('req.done.new')}
        </button>
      </section>
    )
  }

  const sug: Suggestion | null = preview?.suggestion ?? null
  const canSend = draft.text.trim().length > 0 && !sending && !locating

  return (
    <section className="card narrow request">
      <span className="kicker">{t('site.noAccount')}</span>
      <h1>{t('req.title')}</h1>
      <p className="muted">{t('req.intro')}</p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (canSend) send(false)
        }}
      >
        <fieldset className="radios request-type" disabled={sending}>
          <legend>{t('site.choose')}</legend>
          {(['AID','SOS'] as const).map(type=><label key={type} className="radio">
            <input type="radio" name="type" checked={(draft.type??'AID')===type} onChange={()=>setDraft({...draft,type})}/>
            {t(type==='SOS'?'site.sos':'site.aid')}
          </label>)}
        </fieldset>
        {sos && <fieldset className="radios" disabled={sending}><legend>{t('site.severity')}</legend>
          {['critical','high','normal'].map(severity=><label key={severity} className={'radio sev-'+severity}>
            <input type="radio" name="priority" checked={(draft.severity??'high')===severity} onChange={()=>setDraft({...draft,severity})}/>
            {t('sev.'+severity)}
          </label>)}
        </fieldset>}
        <Field label={t('req.text')} hint={`${draft.text.length} / ${MAX} ${t('req.chars')}`}>
          <textarea
            dir="auto"
            rows={5}
            maxLength={MAX}
            value={draft.text}
            placeholder={t('req.text.placeholder')}
            onChange={(e) => setText(e.target.value)}
            required
          />
        </Field>
        <div className="grid2">
          <Field label={t('req.area')}>
            <select value={draft.areaId} onChange={(e) => setDraft((d) => ({ ...d, areaId: e.target.value }))}>
              <option value="">{t('req.area.unknown')}</option>
              {(areas.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {areaName(a)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('req.landmark')}>
            <input dir="auto" maxLength={300} value={draft.landmark} onChange={(e) => setDraft((d) => ({ ...d, landmark: e.target.value }))} />
          </Field>
        </div>

        <div className="row location">
          <button type="button" className="secondary" onClick={fix?()=>setFix(null):locate} disabled={locating||sending}>
            <MapPin size={18}/>{t(locating?'common.loading':fix?'site.remove':'site.locate')}
          </button>
          {fix && <Id>{fix.lat.toFixed(5)}, {fix.lon.toFixed(5)} ±{Math.ceil(fix.accuracy_m)} m</Id>}
          {locationError && <span role="alert">{t('site.locationError')}</span>}
        </div>
        <div className="row">
          <button type="button" className="secondary" onClick={review} disabled={!draft.text.trim() || previewing || sending}>
            {t('req.review')}
          </button>
          <button type="submit" disabled={!canSend} className="orange" data-testid="send-raw">
            {sending ? t('req.sending') : t('req.sendRaw')}
          </button>
        </div>
        {previewing && (
          <p className="muted" role="status">
            {t('req.reviewing')}
          </p>
        )}
      </form>

      {preview && (
        <div className="review" aria-live="polite">
          <p className={preview.status === 'manual' ? 'alert alert-info' : 'muted'}>{preview.status === 'manual' ? t('req.manual') : t('req.suggested')}</p>
          {sug && sug.reported_received.length > 0 && (
            <div className="received">
              <strong>{t('req.received')}:</strong>
              <ul>
                {sug.reported_received.map((r, i) => (
                  <li key={i}>
                    <UserText as="span" text={r} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          <ul className="lines">
            {(lines ?? []).map((l) => (
              <li key={l.key} className="line">
                {l.evidence && (
                  <p className="evidence">
                    {t('req.evidence')}: «<UserText as="span" text={l.evidence} />»
                  </p>
                )}
                <div className="grid4">
                  <Field label={t('req.label')}>
                    <input dir="auto" value={l.label} maxLength={300} onChange={(e) => updateLine(l.key, { label: e.target.value })} />
                  </Field>
                  <Field label={t('req.kind')}>
                    <select value={l.kind} onChange={(e) => updateLine(l.key, { kind: e.target.value as Line['kind'] })}>
                      {KINDS.map((k) => (
                        <option key={k} value={k}>
                          {t(`kind.${k}`)}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label={t('req.category')}>
                    <select value={l.category} onChange={(e) => updateLine(l.key, { category: e.target.value })}>
                      {CATEGORIES.map((c) => (
                        <option key={c} value={c}>
                          {t(`cat.${c}`)}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label={t('req.qty')}>
                    <input type="number" min={1} inputMode="numeric" value={l.quantity} onChange={(e) => updateLine(l.key, { quantity: e.target.value })} />
                  </Field>
                </div>
                <button type="button" className="link danger" onClick={() => setLines((ls) => (ls ?? []).filter((x) => x.key !== l.key))}>
                  {t('req.remove')}
                </button>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="secondary"
            onClick={() => setLines((ls) => [...(ls ?? []), { key: newId(), kind: 'goods', category: 'other', label: '', quantity: '', unit: '', evidence: null }])}
          >
            + {t('req.addNeed')}
          </button>
          {sug?.clarification && (
            <Field label={`${t('req.clarify')}: ${sug.clarification}`}>
              <input dir="auto" value={answer} maxLength={300} placeholder={t('req.clarify.answer')} onChange={(e) => setAnswer(e.target.value)} />
            </Field>
          )}
          <div className="row">
            <button type="button" onClick={() => send(true)} disabled={!canSend || !(lines ?? []).some((l) => l.label.trim())}>
              {t('req.sendReviewed')}
            </button>
            <button type="button" className="secondary" onClick={() => send(false)} disabled={!canSend}>
              {t('req.sendRaw')}
            </button>
          </div>
        </div>
      )}

      {error ? (
        <>
          <p className="alert alert-warn">{t('req.failed')}</p>
          <ErrorBox error={error} onRetry={() => send(retryWithNeeds)} />
        </>
      ) : null}
      {areas.error ? <ErrorBox error={areas.error} onRetry={areas.reload} /> : null}
    </section>
  )
}
