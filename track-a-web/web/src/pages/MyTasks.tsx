import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  ClipboardList,
  Clock,
  History,
  MapPin,
  Package,
  RefreshCw,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { api, newId } from '../api'
import {
  Empty,
  ErrorBox,
  Field,
  Flag,
  Id,
  Loading,
  SeverityBadge,
  useAreaName,
  useHashRoute,
  useLoad,
  UserText,
} from '../components'
import { useI18n } from '../i18n'
import type { WorkflowDraft } from '../assistant/types'
import type { Area, MyTask } from '../types'
import { StatusBadge, ToastBanner } from './admin/AdminUi'

type MissionView = 'field' | 'emergency' | 'personal'
type TaskTab = 'active' | 'history' | 'profile'

const emergencySkills = ['first_aid', 'rescue', 'medical']
const activeStates = ['assigned', 'accepted', 'in_progress', 'reassign_requested']

type Props = {
  pending?: boolean
  view?: MissionView
  draft: WorkflowDraft | null
  clearDraft: () => void
}

function localTime(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

export default function MyTasks({ pending = false, view = 'personal', draft, clearDraft }: Props) {
  const { t, lang } = useI18n()
  const [, params] = useHashRoute()
  const tasks = useLoad((s) => (pending ? Promise.resolve([]) : api.get<MyTask[]>('/tasks', undefined, s)), [pending], 10000)
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const me = useLoad(
    (s) =>
      pending && view === 'field'
        ? Promise.resolve(null)
        : api.get<{
            id: string
            available: boolean
            version: number
            skills: { skill: string; verified: boolean }[]
            contact: string | null
            experience: string | null
            area_id: string | null
            available_from: string | null
            available_until: string | null
          }>('/volunteers/me', undefined, s),
    [],
  )

  const [tab, setTab] = useState<TaskTab>(() => {
    const sec = params.get('section')
    if (sec === 'profile' && view === 'personal') return 'profile'
    if (sec === 'history') return 'history'
    return pending && view === 'personal' ? 'profile' : 'active'
  })
  const [err, setErr] = useState<unknown>(null)
  const [credential, setCredential] = useState('')
  const [lat, setLat] = useState('')
  const [lon, setLon] = useState('')
  const [skill, setSkill] = useState(draft?.skill ?? 'first_aid')
  const [profileBusy, setProfileBusy] = useState(false)
  const [notice, setNotice] = useState('')

  const section = params.get('section')
  const linkedMission = tasks.data?.find((task) => section === 'mission-' + task.id)
  const linkedTab = linkedMission && (activeStates.includes(linkedMission.state) ? 'active' : 'history')
  useEffect(() => {
    if (section === 'profile' && view === 'personal') setTab('profile')
    else if (section === 'history') setTab('history')
    else if (linkedTab) setTab(linkedTab)
  }, [section, view, linkedTab])

  async function update(fn: () => Promise<unknown>) {
    setProfileBusy(true)
    setErr(null)
    setNotice('')
    try {
      await fn()
      me.reload()
      setNotice(t('common.saved'))
    } catch (e) {
      setErr(e)
    } finally {
      setProfileBusy(false)
    }
  }

  async function toggleAvailable(v: boolean) {
    if (!me.data) return
    try {
      await api.patch('/volunteers/me', { expected_version: me.data.version, available: v })
      setErr(null)
    } catch (e) {
      setErr(e)
    }
    me.reload()
  }

  const rows = (tasks.data ?? []).filter(
    (task) => view === 'personal' || emergencySkills.includes(task.skill) === (view === 'emergency'),
  )
  const active = rows.filter((task) => activeStates.includes(task.state))
  const history = rows.filter((task) => !activeStates.includes(task.state))
  const title =
    view === 'emergency' ? 'space.interventions' : view === 'field' ? 'space.fieldTasks' : pending ? 'vol.profile' : 'tasks.title'

  function renderTask(task: MyTask) {
    const report = draft?.kind === 'report' && draft.mission_id === task.id
    return (
      <TaskCard
        key={task.id}
        task={task}
        onDone={tasks.reload}
        initialOutcome={report ? draft.evidence : undefined}
        onReportSaved={report ? clearDraft : undefined}
      />
    )
  }

  return (
    <section className={`missions ${view} crd-root`}>
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t(title)}</h1>
        </div>
        <div className="adm-page-actions">
          {me.data && !pending && (
            <label className={`vol-avail-toggle ${me.data.available ? 'is-on' : 'is-off'}`}>
              <input
                type="checkbox"
                checked={me.data.available}
                onChange={(e) => void toggleAvailable(e.target.checked)}
              />
              <span className="vol-avail-dot" aria-hidden="true" />
              <span>{t('tasks.available')}</span>
            </label>
          )}
          <button type="button" className="adm-btn adm-btn-secondary adm-btn-sm" onClick={tasks.reload}>
            <RefreshCw size={14} className={tasks.loading ? 'crd-spin' : ''} aria-hidden="true" />
            {t('common.refresh')}
          </button>
        </div>
      </header>

      {view === 'field' && pending && (
        <div className="adm-callout adm-callout-info" role="status">
          <span>{t('space.noPermissions')}</span>
        </div>
      )}

      {notice && <ToastBanner tone="ok" message={notice} onDismiss={() => setNotice('')} />}
      <ErrorBox error={err || me.error || tasks.error} onRetry={tasks.reload} />

      {/* Clean segmented tabs: Active missions | History | Profile */}
      {(!pending || (me.data && view === 'personal')) && (
        <div className="crd-tabs" role="tablist" aria-label={t(title)}>
          {!pending && (
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'active'}
              className={`crd-tab ${tab === 'active' ? 'is-active' : ''}`}
              onClick={() => setTab('active')}
            >
              <ClipboardList size={15} aria-hidden="true" />
              <span>{t(title)}</span>
              <span className="crd-tab-badge">{active.length}</span>
            </button>
          )}
          {!pending && (
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'history'}
              className={`crd-tab ${tab === 'history' ? 'is-active' : ''}`}
              onClick={() => setTab('history')}
            >
              <History size={15} aria-hidden="true" />
              <span>{t('space.history')}</span>
              <span className="crd-tab-badge">{history.length}</span>
            </button>
          )}
          {me.data && view === 'personal' && (
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'profile'}
              className={`crd-tab ${tab === 'profile' ? 'is-active' : ''}`}
              onClick={() => setTab('profile')}
            >
              <UserRound size={15} aria-hidden="true" />
              <span>{t('vol.profile')}</span>
            </button>
          )}
        </div>
      )}

      {/* TAB 1: ACTIVE MISSIONS */}
      {!pending && tab === 'active' && (
        <div className="crd-stack" role="tabpanel">
          {!tasks.data && <Loading />}
          {tasks.data && !active.length && (
            <div className="adm-panel">
              <Empty text={t('space.noActive')} />
            </div>
          )}
          <div className="vol-task-list">
            {!tasks.error && active.map(renderTask)}
          </div>
        </div>
      )}

      {/* TAB 2: MISSION HISTORY */}
      {!pending && tab === 'history' && (
        <div id="history" className="crd-stack" role="tabpanel">
          {!tasks.data && <Loading />}
          {tasks.data && !history.length && (
            <div className="adm-panel">
              <Empty text={t('tasks.empty')} />
            </div>
          )}
          <div className="vol-task-list">
            {!tasks.error && history.map(renderTask)}
          </div>
        </div>
      )}

      {/* TAB 3: VOLUNTEER PROFILE, SKILLS & POSITION */}
      {me.data && view === 'personal' && tab === 'profile' && (
        <div id="profile" className="crd-stack" role="tabpanel">
          <div className="crd-two-col">
            <section className="adm-panel crd-form-stack">
              <div className="adm-panel-head">
                <h2>{t('vol.profile')}</h2>
              </div>
              <form
                className="crd-form-stack"
                onSubmit={(e) => {
                  e.preventDefault()
                  const f = new FormData(e.currentTarget)
                  void update(async () => {
                    const until = f.get('until')
                    const availableUntil = until ? new Date(String(until)).toISOString() : null
                    if (draft?.kind === 'availability') {
                      const from = f.get('from')
                      await api.patch('/volunteers/me', {
                        expected_version: me.data!.version,
                        available: f.get('available') === 'true',
                        available_from: from ? new Date(String(from)).toISOString() : null,
                        available_until: availableUntil,
                      })
                      clearDraft()
                    } else {
                      await api.patch('/volunteers/me', {
                        expected_version: me.data!.version,
                        contact: f.get('contact'),
                        experience: f.get('experience'),
                        area_id: f.get('area') || null,
                        available_until: availableUntil,
                      })
                    }
                  })
                }}
              >
                {draft?.kind === 'availability' ? (
                  <div className="grid2">
                    <Field label={t('tasks.available')}>
                      <select name="available" required defaultValue={String(draft.available ?? me.data.available)}>
                        <option value="true">{t('assistant.available')}</option>
                        <option value="false">{t('assistant.unavailableForWork')}</option>
                      </select>
                    </Field>
                    <Field label={t('assistant.from')}>
                      <input type="datetime-local" name="from" defaultValue={localTime(draft.available_from ?? me.data.available_from)} />
                    </Field>
                  </div>
                ) : (
                  <>
                    <Field label={t('vol.contact')}>
                      <input name="contact" maxLength={160} defaultValue={me.data.contact ?? ''} />
                    </Field>
                    <Field label={t('vol.experience')}>
                      <input name="experience" maxLength={300} defaultValue={draft?.experience ?? me.data.experience ?? ''} />
                    </Field>
                    <Field label={t('req.area')}>
                      <select name="area" defaultValue={me.data.area_id ?? ''}>
                        <option value="">—</option>
                        {areas.data?.map((a) => (
                          <option value={a.id} key={a.id}>
                            {lang === 'ar' ? a.name_ar : a.name}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </>
                )}
                <Field label={t('vol.until')}>
                  <input type="datetime-local" name="until" defaultValue={localTime(draft?.available_until ?? me.data.available_until)} />
                </Field>
                <div>
                  <button type="submit" className="adm-btn adm-btn-primary" disabled={profileBusy}>
                    {t('common.save')}
                  </button>
                </div>
              </form>
            </section>

            <div className="crd-stack">
              <section className="adm-panel crd-form-stack">
                <div className="adm-panel-head">
                  <h2>{t('res.skills')}</h2>
                  <StatusBadge tone="neutral">{me.data.skills.length}</StatusBadge>
                </div>
                {me.data.skills.length > 0 && (
                  <div className="crd-skill-wrap">
                    {me.data.skills.map((row) => (
                      <span
                        className={`crd-skill-pill ${row.verified ? 'is-verified' : 'is-unverified'}`}
                        key={row.skill}
                      >
                        {row.verified ? '✓ ' : ''}
                        {t('skill.' + row.skill, row.skill)} · {t(row.verified ? 'space.verify' : 'space.inReview')}
                      </span>
                    ))}
                  </div>
                )}
                <form
                  className="crd-form-stack"
                  onSubmit={(e) => {
                    e.preventDefault()
                    void update(() =>
                      api.post(`/volunteers/me/skills/${skill}`, credential ? { qualification_ref: credential } : {}),
                    )
                  }}
                >
                  <div className="grid2">
                    <Field label={t('res.skills')}>
                      <select value={skill} onChange={(e) => setSkill(e.target.value)}>
                        {['first_aid', 'medical', 'delivery', 'driving', 'assessment', 'repair', 'childcare', 'rescue'].map(
                          (k) => (
                            <option key={k} value={k}>
                              {t('skill.' + k, k)}
                            </option>
                          ),
                        )}
                      </select>
                    </Field>
                    <Field label={t('vol.credential')}>
                      <input maxLength={160} value={credential} onChange={(e) => setCredential(e.target.value)} />
                    </Field>
                  </div>
                  <div>
                    <button type="submit" className="adm-btn adm-btn-secondary adm-btn-sm" disabled={profileBusy}>
                      <ShieldCheck size={14} aria-hidden="true" />
                      {t('vol.declare')}
                    </button>
                  </div>
                </form>
              </section>

              {!pending && (
                <section className="adm-panel crd-form-stack">
                  <div className="adm-panel-head">
                    <h2>{t('vol.position')}</h2>
                  </div>
                  <form
                    className="crd-form-stack"
                    onSubmit={(e) => {
                      e.preventDefault()
                      void update(() =>
                        api.post('/volunteers/me/position', {
                          expected_version: me.data!.version,
                          consent: true,
                          latitude: Number(lat),
                          longitude: Number(lon),
                        }),
                      )
                    }}
                  >
                    <div className="grid2">
                      <Field label={t('vol.lat')}>
                        <input
                          type="number"
                          step="any"
                          min={-90}
                          max={90}
                          required
                          value={lat}
                          onChange={(e) => setLat(e.target.value)}
                        />
                      </Field>
                      <Field label={t('vol.lon')}>
                        <input
                          type="number"
                          step="any"
                          min={-180}
                          max={180}
                          required
                          value={lon}
                          onChange={(e) => setLon(e.target.value)}
                        />
                      </Field>
                    </div>
                    <div className="crd-row-actions">
                      <button type="submit" className="adm-btn adm-btn-primary adm-btn-sm" disabled={profileBusy}>
                        <MapPin size={14} aria-hidden="true" />
                        {t('vol.share')}
                      </button>
                      <button
                        type="button"
                        className="adm-btn adm-btn-secondary adm-btn-sm"
                        disabled={profileBusy}
                        onClick={() =>
                          void update(() =>
                            api.post('/volunteers/me/position', {
                              expected_version: me.data!.version,
                              consent: false,
                            }),
                          )
                        }
                      >
                        {t('vol.withdraw')}
                      </button>
                    </div>
                  </form>
                </section>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

function TaskCard({ task, onDone, initialOutcome, onReportSaved }: {
  task: MyTask
  onDone: () => void
  initialOutcome?: string
  onReportSaved?: () => void
}) {
  const { t, fmtTime } = useI18n()
  const areaName = useAreaName()
  const [reason, setReason] = useState('')
  const [outcome, setOutcome] = useState(initialOutcome ?? '')
  const [qty, setQty] = useState<Record<string, string>>({})
  // One idempotency key per pending delivery attempt; kept across retries until it succeeds.
  const [keys, setKeys] = useState<Record<string, string>>({})
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [ok, setOk] = useState<string | null>(null)
  const active = activeStates.includes(task.state)
  const specialist = emergencySkills.includes(task.skill)
  const blocked = specialist && active && !task.authorized_response
  const milestones: [string, string | null][] = [
    ['task.assigned', task.created_at],
    ['task.accepted', task.accepted_at],
    ['task.in_progress', task.started_at],
    ['space.arrived', task.arrived_at],
    ['task.' + task.state, task.completed_at],
  ]

  async function run(fn: () => Promise<unknown>, after?: () => void) {
    setBusy(true)
    setError(null)
    setOk(null)
    try {
      await fn()
      after?.()
      onDone()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }
  function transition(action: string, extra: Record<string, string> = {}) {
    if (['accept', 'complete', 'decline', 'request_reassignment'].includes(action) && !window.confirm(t('space.confirm')))
      return
    return run(
      () => api.post('/tasks/' + task.id + '/transition', { expected_version: task.version, action, ...extra }),
      () => {
        setReason('')
        setOk(t('common.saved'))
        if (action === 'complete') onReportSaved?.()
      },
    )
  }

  function custody(path: string, id: string, version: number) {
    if (!window.confirm(t('space.confirm'))) return
    const amount = Number(qty[id])
    const keySlot = path + '/' + version + '/' + amount + '/' + reason
    const key = keys[keySlot] ?? newId()
    setKeys((prev) => ({ ...prev, [keySlot]: key }))
    void run(
      () => api.post(path, { quantity: amount, expected_version: version, reason }, { idempotencyKey: key }),
      () => {
        setQty((prev) => ({ ...prev, [id]: '' }))
        setOk(t('common.saved'))
      },
    )
  }

  function deliver(resId: string) {
    if (!window.confirm(t('space.confirm'))) return
    const key = keys[resId] ?? newId()
    if (!keys[resId]) setKeys((k) => ({ ...k, [resId]: key }))
    void run(
      () => api.post('/deliveries', { task_id: task.id, reservation_id: resId, quantity: Number(qty[resId]) }, { idempotencyKey: key }),
      () => {
        setKeys((k) => {
          const n = { ...k }
          delete n[resId]
          return n
        })
        setQty((q) => ({ ...q, [resId]: '' }))
        setOk(t('tasks.delivered'))
      },
    )
  }

  return (
    <article id={'mission-' + task.id} className={`adm-panel task vol-task-card ${active ? '' : 'inactive'}`}>
      {/* Mission Header */}
      <header className="vol-task-head">
        <div>
          <div className="vol-task-title-row">
            <h2>
              <Id>{task.incident.public_ref}</Id>
            </h2>
            <SeverityBadge severity={task.incident.severity} />
            {task.incident.cancellation_status === 'requested' && <Flag kind="cancel" />}
          </div>
          <p className="vol-task-sub">
            <strong>{t('skill.' + task.skill, task.skill)}</strong> · {t('task.' + task.role, task.role)}
          </p>
        </div>
        <span className={`badge task-${task.state}`}>{t(`task.${task.state}`)}</span>
      </header>

      {blocked && <p className="alert alert-warn">{t('space.noAuth')}</p>}

      {/* Location & Incident Context */}
      <div className="vol-meta-strip">
        <span className="crd-org-inline">
          <MapPin size={14} aria-hidden="true" />
          <strong>{areaName(task.incident.area)}</strong>
          {task.incident.landmark && <UserText as="span" text={` · ${task.incident.landmark}`} />}
        </span>
        {task.incident.condition && (
          <span>
            {t('wire.condition')}: <strong>{t('condition.' + task.incident.condition, task.incident.condition)}</strong>
          </span>
        )}
        {task.incident.latitude != null && (
          <span className="small muted">
            <Id>
              {task.incident.latitude}, {task.incident.longitude}
              {task.incident.accuracy != null && ' ±' + task.incident.accuracy + ' m'}
            </Id>
            {task.incident.fix_at && <> · {fmtTime(task.incident.fix_at)}</>}
          </span>
        )}
      </div>

      {/* Mission Milestones */}
      <ol className="vol-milestones">
        {milestones.map(
          ([label, date]) =>
            date &&
            label && (
              <li key={label}>
                <CheckCircle2 size={13} aria-hidden="true" />
                <span>{t(label)}</span>
                <small>
                  <Clock size={11} aria-hidden="true" /> <Id>{fmtTime(date)}</Id>
                </small>
              </li>
            ),
        )}
      </ol>

      {task.reason && task.reason !== 'Arrived on site' && (
        <div className="crd-report-quote">
          <UserText text={task.reason} />
        </div>
      )}

      {/* Supplies to Bring / Deliver */}
      {!!task.needs.length && (
        <div className="vol-section">
          <h3 className="vol-section-title">
            <Package size={15} aria-hidden="true" />
            {t(task.kind === 'service' ? 'det.needs' : 'tasks.bring')}
          </h3>
          <ul className="vol-needs-list">
            {task.needs.map((n) => (
              <li key={n.id} className="vol-need-item">
                <div className="vol-need-head">
                  <strong>
                    <UserText as="span" text={n.original_label} />
                  </strong>
                  <span className="vol-need-remaining">
                    {t('det.need.still')}{' '}
                    <strong>
                      <Id>{n.still_needed ?? '?'}</Id>
                    </strong>{' '}
                    {n.unit ?? ''}
                  </span>
                </div>
                {task.reservations
                  .filter((r) => r.need_id === n.id && r.remaining > 0)
                  .map((r) => (
                    <div key={r.id} className="deliver-row vol-deliver-row">
                      <span className="small vol-warehouse-tag">
                        {t('tasks.from')} <strong>{r.warehouse}</strong>: <Id>{r.remaining}</Id>
                      </span>
                      {!blocked && (task.state === 'accepted' || task.state === 'in_progress') && (
                        <form
                          className="vol-deliver-form"
                          onSubmit={(e) => {
                            e.preventDefault()
                            deliver(r.id)
                          }}
                        >
                          <Field label={t('req.qty')}>
                            <input
                              type="number"
                              min={1}
                              max={r.remaining}
                              required
                              value={qty[r.id] ?? ''}
                              onChange={(e) => setQty((q) => ({ ...q, [r.id]: e.target.value }))}
                            />
                          </Field>
                          <div className="crd-row-actions">
                            <button type="submit" className="adm-btn adm-btn-primary adm-btn-sm" disabled={busy}>
                              {t('tasks.deliver')}
                            </button>
                            <button
                              type="button"
                              className="adm-btn adm-btn-secondary adm-btn-sm"
                              disabled={busy || !(Number(qty[r.id]) > 0 && Number(qty[r.id]) <= r.remaining)}
                              onClick={() => custody(`/tasks/${task.id}/reservations/${r.id}/issue`, r.id, r.version)}
                            >
                              {t('custody.pickup')}
                            </button>
                          </div>
                        </form>
                      )}
                    </div>
                  ))}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Held Custody */}
      {task.custody.map((c) => (
        <div className="crd-subcard vol-custody" key={c.id}>
          <div className="adm-panel-head" style={{ marginBottom: 8 }}>
            <h3>
              {t('custody.held')} · <bdi>{c.label}</bdi>
            </h3>
            <StatusBadge tone="info">
              <Id>{c.remaining}</Id> {c.unit}
            </StatusBadge>
          </div>
          <div className="grid2">
            <Field label={t('req.qty')}>
              <input
                type="number"
                min={1}
                max={c.remaining}
                value={qty[c.id] ?? ''}
                onChange={(e) => setQty((prev) => ({ ...prev, [c.id]: e.target.value }))}
              />
            </Field>
            <Field label={t('common.reason')}>
              <input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} />
            </Field>
          </div>
          <div className="crd-row-actions" style={{ marginTop: 8 }}>
            <button
              type="button"
              className="adm-btn adm-btn-primary adm-btn-sm"
              disabled={busy || blocked || !active || !(Number(qty[c.id]) > 0 && Number(qty[c.id]) <= c.remaining)}
              onClick={() => custody(`/custody/${c.id}/deliver`, c.id, c.version)}
            >
              {t('tasks.deliver')}
            </button>
            <button
              type="button"
              className="adm-btn adm-btn-secondary adm-btn-sm"
              disabled={busy || !reason.trim() || !(Number(qty[c.id]) > 0 && Number(qty[c.id]) <= c.remaining)}
              onClick={() => custody(`/custody/${c.id}/return`, c.id, c.version)}
            >
              {t('custody.return')}
            </button>
            <button
              type="button"
              className="adm-btn adm-btn-danger-ghost adm-btn-sm"
              disabled={busy || !reason.trim() || !(Number(qty[c.id]) > 0 && Number(qty[c.id]) <= c.remaining)}
              onClick={() => custody(`/custody/${c.id}/loss`, c.id, c.version)}
            >
              {t('custody.loss')}
            </button>
          </div>
        </div>
      ))}

      {/* Clear Step-by-Step Mission Controls */}
      {active && (
        <div className="vol-actions-area">
          {/* Primary Next Step */}
          <div className="vol-primary-bar">
            {!blocked && task.state === 'assigned' && (
              <button
                type="button"
                className="adm-btn adm-btn-primary"
                disabled={busy}
                onClick={() => void transition('accept')}
              >
                {t('tasks.accept')}
              </button>
            )}
            {!blocked && task.state === 'accepted' && (
              <button
                type="button"
                className="adm-btn adm-btn-primary"
                disabled={busy}
                onClick={() => void transition('start')}
              >
                {t('tasks.start')}
              </button>
            )}
            {task.authorized_response && task.state === 'in_progress' && !task.arrived_at && (
              <button
                type="button"
                className="adm-btn adm-btn-primary"
                disabled={busy}
                onClick={() => {
                  if (window.confirm(t('space.arrive') + '?')) void transition('arrive')
                }}
              >
                {t('space.arrive')}
              </button>
            )}
            {!blocked && (task.state === 'accepted' || task.state === 'in_progress') && (
              <div className="vol-complete-inline">
                <Field label={t('det.outcome')}>
                  <input dir="auto" maxLength={2000} value={outcome} onChange={(e) => setOutcome(e.target.value)} />
                </Field>
                <button
                  type="button"
                  className="adm-btn adm-btn-primary"
                  disabled={busy || !outcome.trim()}
                  onClick={() => void transition('complete', { outcome })}
                >
                  {t('tasks.complete')}
                </button>
              </div>
            )}
          </div>

          {/* Secondary Updates & Exception Actions */}
          <div className="vol-secondary-area">
            <Field label={t('common.reason')}>
              <input dir="auto" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <div className="crd-row-actions">
              {!blocked && task.state === 'in_progress' && (
                <button
                  type="button"
                  className="adm-btn adm-btn-secondary adm-btn-sm"
                  disabled={busy || !reason.trim()}
                  onClick={() => void transition('progress', { reason })}
                >
                  {t('task.progress')}
                </button>
              )}
              {task.state !== 'reassign_requested' && (
                <button
                  type="button"
                  className="adm-btn adm-btn-secondary adm-btn-sm"
                  disabled={busy || !reason.trim()}
                  onClick={() => void transition('request_reassignment', { reason })}
                >
                  {t('tasks.reassign')}
                </button>
              )}
              {(task.state === 'assigned' || task.state === 'accepted') && (
                <button
                  type="button"
                  className="adm-btn adm-btn-danger-ghost adm-btn-sm"
                  disabled={busy || !reason.trim()}
                  onClick={() => void transition('decline', { reason })}
                >
                  {t('tasks.decline')}
                </button>
              )}
              {['accepted', 'in_progress'].includes(task.state) && (
                <button
                  type="button"
                  className="adm-btn adm-btn-danger-ghost adm-btn-sm"
                  disabled={busy || !reason.trim()}
                  onClick={() => {
                    if (window.confirm(t('task.confirmFail'))) void transition('fail', { reason })
                  }}
                >
                  {t('task.fail')}
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {task.outcome && (
        <div className="crd-subblock small">
          <strong>{t('det.outcome')}:</strong> <UserText as="span" text={task.outcome} />
        </div>
      )}
      {ok && (
        <p className="alert alert-ok" role="status">
          {ok}
        </p>
      )}
      <ErrorBox error={error} onReload={onDone} />
    </article>
  )
}
