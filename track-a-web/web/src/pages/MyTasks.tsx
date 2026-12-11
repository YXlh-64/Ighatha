import { useState } from 'react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Flag, Id, Loading, SeverityBadge, useAreaName, useLoad, UserText } from '../components'
import { useI18n } from '../i18n'
import type { MyTask } from '../types'

export default function MyTasks() {
  const { t } = useI18n()
  const tasks = useLoad((s) => api.get<MyTask[]>('/tasks', undefined, s), [], 10000)
  const me = useLoad((s) => api.get<{ id: string; available: boolean; version: number }>('/volunteers/me', undefined, s), [])
  const [err, setErr] = useState<unknown>(null)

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

  return (
    <section>
      <header className="page-head">
        <h1>{t('tasks.title')}</h1>
        <div className="row">
          {me.data && (
            <label className="check">
              <input type="checkbox" checked={me.data.available} onChange={(e) => toggleAvailable(e.target.checked)} />
              {t('tasks.available')}
            </label>
          )}
          <button type="button" className="secondary" onClick={tasks.reload}>
            {t('common.refresh')}
          </button>
        </div>
      </header>
      <ErrorBox error={err || tasks.error} onRetry={tasks.reload} />
      {!tasks.data && <Loading />}
      {tasks.data?.length === 0 && <Empty text={t('tasks.empty')} />}
      <div className="cards">
        {(tasks.data ?? []).map((task) => (
          <TaskCard key={task.id} task={task} onDone={tasks.reload} />
        ))}
      </div>
    </section>
  )
}

function TaskCard({ task, onDone }: { task: MyTask; onDone: () => void }) {
  const { t } = useI18n()
  const areaName = useAreaName()
  const [reason, setReason] = useState('')
  const [outcome, setOutcome] = useState('')
  const [qty, setQty] = useState<Record<string, string>>({})
  // One idempotency key per pending delivery attempt; kept across retries until it succeeds.
  const [keys, setKeys] = useState<Record<string, string>>({})
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [ok, setOk] = useState<string | null>(null)
  const active = ['assigned', 'accepted', 'in_progress', 'reassign_requested'].includes(task.state)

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
  const transition = (action: string, extra: Record<string, string> = {}) =>
    run(() => api.post(`/tasks/${task.id}/transition`, { expected_version: task.version, action, ...extra }))

  function deliver(resId: string) {
    const key = keys[resId] ?? newId()
    if (!keys[resId]) setKeys((k) => ({ ...k, [resId]: key }))
    run(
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
    <article className={`card inner task ${active ? '' : 'inactive'}`}>
      <header className="row spread">
        <h2>
          <Id>{task.incident.public_ref}</Id>
        </h2>
        <span className={`badge task-${task.state}`}>{t(`task.${task.state}`)}</span>
      </header>
      <p>
        <SeverityBadge severity={task.incident.severity} /> {areaName(task.incident.area)}
        {task.incident.landmark && <UserText as="span" text={` · ${task.incident.landmark}`} />}
        {task.incident.cancellation_status === 'requested' && <Flag kind="cancel" />}
      </p>
      <h3>{t('tasks.bring')}</h3>
      <ul>
        {task.needs.map((n) => (
          <li key={n.id}>
            <UserText as="span" text={n.original_label} /> — {t('det.need.still')}{' '}
            <strong>
              <Id>{n.still_needed ?? '?'}</Id>
            </strong>{' '}
            {n.unit ?? ''}
            {task.reservations
              .filter((r) => r.need_id === n.id && r.remaining > 0)
              .map((r) => (
                <div key={r.id} className="deliver-row">
                  <span className="small">
                    {t('tasks.from')} {r.warehouse}: <Id>{r.remaining}</Id>
                  </span>
                  {(task.state === 'accepted' || task.state === 'in_progress') && (
                    <form
                      className="row tight"
                      onSubmit={(e) => {
                        e.preventDefault()
                        deliver(r.id)
                      }}
                    >
                      <Field label={t('req.qty')}>
                        <input type="number" min={1} max={r.remaining} required value={qty[r.id] ?? ''} onChange={(e) => setQty((q) => ({ ...q, [r.id]: e.target.value }))} />
                      </Field>
                      <button type="submit" disabled={busy}>
                        {t('tasks.deliver')}
                      </button>
                    </form>
                  )}
                </div>
              ))}
          </li>
        ))}
      </ul>
      {active && (
        <>
          <div className="grid2">
            <Field label={t('common.reason')}>
              <input dir="auto" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <Field label={t('det.outcome')}>
              <input dir="auto" maxLength={2000} value={outcome} onChange={(e) => setOutcome(e.target.value)} />
            </Field>
          </div>
          <div className="row">
            {task.state === 'assigned' && (
              <button type="button" disabled={busy} onClick={() => transition('accept')}>
                {t('tasks.accept')}
              </button>
            )}
            {task.state === 'accepted' && (
              <button type="button" disabled={busy} onClick={() => transition('start')}>
                {t('tasks.start')}
              </button>
            )}
            {(task.state === 'accepted' || task.state === 'in_progress') && (
              <button type="button" className="secondary" disabled={busy || !outcome.trim()} onClick={() => transition('complete', { outcome })}>
                {t('tasks.complete')}
              </button>
            )}
            {(task.state === 'assigned' || task.state === 'accepted') && (
              <button type="button" className="danger" disabled={busy || !reason.trim()} onClick={() => transition('decline', { reason })}>
                {t('tasks.decline')}
              </button>
            )}
            {task.state !== 'reassign_requested' && (
              <button type="button" className="secondary" disabled={busy || !reason.trim()} onClick={() => transition('request_reassignment', { reason })}>
                {t('tasks.reassign')}
              </button>
            )}
          </div>
        </>
      )}
      {task.outcome && (
        <p className="small">
          {t('det.outcome')}: <UserText as="span" text={task.outcome} />
        </p>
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
