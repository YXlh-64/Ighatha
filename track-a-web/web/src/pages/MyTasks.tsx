import { useState } from 'react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Flag, Id, Loading, SeverityBadge, useAreaName, useLoad, UserText } from '../components'
import { useI18n } from '../i18n'
import type { Area, MyTask } from '../types'

export default function MyTasks({pending=false}:{pending?:boolean}) {
  const { t } = useI18n()
  const tasks = useLoad((s) => pending?Promise.resolve([]):api.get<MyTask[]>('/tasks', undefined, s), [pending], 10000)
  const areas = useLoad(s=>api.get<Area[]>('/areas',undefined,s),[])
  const me = useLoad((s) => api.get<{ id: string; available: boolean; version: number; contact:string|null; experience:string|null; area_id:string|null; available_until:string|null }>('/volunteers/me', undefined, s), [])
  const [err, setErr] = useState<unknown>(null)
  const [credential,setCredential]=useState(''), [lat,setLat]=useState(''), [lon,setLon]=useState(''), [skill,setSkill]=useState('first_aid')
  const [profileBusy,setProfileBusy]=useState(false), [notice,setNotice]=useState('')
  async function update(fn:()=>Promise<unknown>) {
    setProfileBusy(true);setErr(null);setNotice('')
    try {await fn();me.reload();setNotice(t('common.saved'))} catch(e) {setErr(e)} finally {setProfileBusy(false)}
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

  return (
    <section>
      <header className="page-head">
        <h1>{t(pending?'vol.profile':'tasks.title')}</h1>
        <div className="row">
          {me.data && !pending && (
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
      {me.data && <details className="card" open={pending || undefined}><summary>{t('vol.profile')}</summary>
        <form onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);void update(()=>api.patch('/volunteers/me',{expected_version:me.data!.version,
          contact:f.get('contact'),experience:f.get('experience'),area_id:f.get('area')||null,
          available_until:f.get('until')?new Date(String(f.get('until'))).toISOString():null}))}}>
          <Field label={t('vol.contact')}><input name="contact" maxLength={160} defaultValue={me.data.contact??''}/></Field>
          <Field label={t('vol.experience')}><input name="experience" maxLength={300} defaultValue={me.data.experience??''}/></Field>
          <Field label={t('req.area')}><select name="area" defaultValue={me.data.area_id??''}><option value="">—</option>
            {areas.data?.map(a=><option value={a.id} key={a.id}>{a.name}</option>)}</select></Field><Field label={t('vol.until')}><input type="datetime-local" name="until" defaultValue={me.data.available_until?new Date(new Date(me.data.available_until).getTime()-new Date(me.data.available_until).getTimezoneOffset()*60000).toISOString().slice(0,16):''}/></Field>
          <button disabled={profileBusy}>{t('common.save')}</button></form>
        <form onSubmit={e=>{e.preventDefault();void update(()=>api.post(`/volunteers/me/skills/${skill}`,credential?{qualification_ref:credential}:{}))}}>
          <Field label={t('res.skills')}><select value={skill} onChange={e=>setSkill(e.target.value)}>{['first_aid','medical','delivery','driving','assessment','repair','childcare','rescue'].map(k=><option key={k} value={k}>{t('skill.'+k,k)}</option>)}</select></Field>
          <Field label={t('vol.credential')}><input maxLength={160} value={credential} onChange={e=>setCredential(e.target.value)}/></Field>
          <button disabled={profileBusy}>{t('vol.declare')}</button></form>
        {!pending && <form onSubmit={e=>{e.preventDefault();void update(()=>api.post('/volunteers/me/position',{expected_version:me.data!.version,
          consent:true,latitude:Number(lat),longitude:Number(lon)}))}}>
          <Field label={t('vol.lat')}><input type="number" step="any" min={-90} max={90} required value={lat} onChange={e=>setLat(e.target.value)}/></Field>
          <Field label={t('vol.lon')}><input type="number" step="any" min={-180} max={180} required value={lon} onChange={e=>setLon(e.target.value)}/></Field>
          <button disabled={profileBusy}>{t('vol.share')}</button>
          <button type="button" disabled={profileBusy} onClick={()=>void update(()=>api.post('/volunteers/me/position',{expected_version:me.data!.version,consent:false}))}>{t('vol.withdraw')}</button>
        </form>}{notice && <p role="status">{notice}</p>}</details>}
      <ErrorBox error={err || me.error || tasks.error} onRetry={tasks.reload} />
      {!tasks.data && <Loading />}
      {!pending && tasks.data?.length === 0 && <Empty text={t('tasks.empty')} />}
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

  function custody(path: string, id: string, version: number) {
    const amount = Number(qty[id])
    const keySlot = path + '/' + version + '/' + amount + '/' + reason
    const key = keys[keySlot] ?? newId()
    setKeys(prev => ({...prev, [keySlot]: key}))
    void run(() => api.post(path, {quantity:amount, expected_version:version, reason}, {idempotencyKey:key}),
      () => {setQty(prev => ({...prev,[id]:''})); setOk(t('common.saved'))})
  }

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
        {task.incident.condition && <span> · {t('wire.condition')} · {t('condition.'+task.incident.condition,task.incident.condition)}</span>}
        {task.incident.latitude!=null && <span> · <Id>{task.incident.latitude}, {task.incident.longitude} {task.incident.accuracy!=null && '±'+task.incident.accuracy+' m'}</Id> {task.incident.fix_at && new Date(task.incident.fix_at).toLocaleString()}</span>}
        {task.incident.cancellation_status === 'requested'  && <Flag kind="cancel" />}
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
                      <button type="button" className="secondary" disabled={busy || !(Number(qty[r.id]) > 0 && Number(qty[r.id]) <= r.remaining)}
                        onClick={()=>custody(`/tasks/${task.id}/reservations/${r.id}/issue`, r.id, r.version)}>{t('custody.pickup')}</button>
                    </form>
                  )}
                </div>
              ))}
          </li>
        ))}
      </ul>
      {task.custody.map(c => <div className="card" key={c.id}><h3>{t('custody.held')} · <bdi>{c.label}</bdi></h3>
        <p><Id>{c.remaining}</Id> {c.unit}</p>
        <Field label={t('req.qty')}><input type="number" min={1} max={c.remaining} value={qty[c.id] ?? ''}
          onChange={e => setQty(prev => ({...prev,[c.id]:e.target.value}))}/></Field>
        <Field label={t('common.reason')}><input value={reason} maxLength={300} onChange={e=>setReason(e.target.value)}/></Field>
        <button disabled={busy || !active || !(Number(qty[c.id])>0 && Number(qty[c.id])<=c.remaining)}
          onClick={()=>custody(`/custody/${c.id}/deliver`,c.id,c.version)}>{t('tasks.deliver')}</button>
        <button className="secondary" disabled={busy || !reason.trim() || !(Number(qty[c.id])>0 && Number(qty[c.id])<=c.remaining)}
          onClick={()=>custody(`/custody/${c.id}/return`,c.id,c.version)}>{t('custody.return')}</button>
        <button className="secondary" disabled={busy||!reason.trim()||!(Number(qty[c.id])>0 && Number(qty[c.id])<=c.remaining)}
          onClick={()=>custody(`/custody/${c.id}/loss`,c.id,c.version)}>{t('custody.loss')}</button>
      </div>)}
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
            {task.state==='in_progress' && <button disabled={busy||!reason.trim()} onClick={()=>transition('progress',{reason})}>{t('task.progress')}</button>}
            {['accepted','in_progress'].includes(task.state) && <button className="danger" disabled={busy||!reason.trim()}
              onClick={()=>{if(window.confirm(t('task.confirmFail'))) void transition('fail',{reason})}}>{t('task.fail')}</button>}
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
