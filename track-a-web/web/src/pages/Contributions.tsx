import { useRef, useState } from 'react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { DonationDraft, DraftLine } from '../assistant/types'
import type { Item, Me, Org, MyTask } from '../types'

type Line = {id:string; name:string; name_ar:string; unit:string; condition:string; batch:string; expires_at:string|null; offered:number; received:number; accepted:number}
type Offer = {id:string; org_id:string; status:string; version:number; method:string; location:string; availability:string; notes:string; items:Line[]; actions:string[]; history:{status:string; at:string; note:string}[]}
type Site = {id:string; name:string}

// Keep the same key when the response is lost and the operator retries the same form.
function useSubmission() {
  const pending = useRef({signature:'', key:''})
  const [busy,setBusy] = useState(false), [error,setError] = useState<unknown>()
  async function post(path:string, body:object, done:()=>void|Promise<void>) {
    if (busy) return
    const signature = JSON.stringify([path,body])
    if (signature !== pending.current.signature) pending.current = {signature,key:newId()}
    setError(null); setBusy(true)
    try {
      await api.post(path,body,{idempotencyKey:pending.current.key})
      await done(); pending.current.signature=''
    } catch (e) {setError(e)} finally {setBusy(false)}
  }
  return {post,busy,error}
}

export function AssociationApplication() {
  const {t}=useI18n()
  const registration=useSubmission()
  const [submitted,setSubmitted]=useState(false)
  return <section className="card narrow">
    <span className="kicker">{t('space.group')}</span>
    <h1>{t('org.register')}</h1>
    <p>{t('org.instructions')}</p>
    {submitted ? <p role="status" className="alert alert-ok">{t('org.pending')}</p> :
      <form onSubmit={e=>{
        e.preventDefault()
        const name=new FormData(e.currentTarget).get('name')
        void registration.post('/organization-applications',{name},()=>setSubmitted(true))
      }}>
        <Field label={t('org.name')}><input dir="auto" required name="name" maxLength={120}/></Field>
        <button disabled={registration.busy}>{t('con.applyOrg')}</button>
      </form>}
    <ErrorBox error={registration.error}/>
  </section>
}

type Props = {draft:DonationDraft|null;clearDraft:()=>void;me:Me; onUpdate:(me:Me)=>void; personal:boolean; org:string; params:URLSearchParams}

export default function Contributions({me,onUpdate,personal,org,params,draft,clearDraft}:Props) {
  const {t} = useI18n()
  const [offset,setOffset] = useState(0)
  const [association,setAssociation] = useState('')
  const [queue,setQueue] = useState(params.get('queue')??'')
  const site=params.get('site'), record=params.get('record')
  const orgs=useLoad(s=>api.get<Org[]>('/organizations',undefined,s),[])
  const tasks=useLoad(s=>personal && me.volunteer_id ? api.get<MyTask[]>('/tasks',undefined,s) : Promise.resolve([]),[personal,me.volunteer_id])
  const list=useLoad(s=>api.get<{items:Offer[];total:number}>('/donations',
    personal?{view:'mine',offset,record_id:record}:{view:'incoming',offset,org_id:org,warehouse_id:site,queue,record_id:record},s),[personal,org,queue,offset,site,record])
  const join=useSubmission()
  const active=tasks.data?.filter(task=>['accepted','assigned','in_progress','reassign_requested'].includes(task.state))
  return <section>
    {personal && <div className="welcome pattern">
      <span className="kicker">{t('space.hi')} <bdi>{me.display_name}</bdi></span>
      <h1>{t('con.title')}</h1>
      {me.volunteer_status && <a className="btn" href="#/tasks">{t(me.volunteer_id?'nav.tasks':'vol.profile')}
        {me.volunteer_id && active && ' · '+active.length}</a>}
    </div>}
    {!personal && <h1>{t('con.incoming')}</h1>}
    <ErrorBox error={tasks.error} onRetry={tasks.reload}/>
    {personal && !me.volunteer_status && <details id="enroll" className="card"><summary>{t('con.volunteer')}</summary>
      <p>{t('site.volunteerBody')}</p>
      <form onSubmit={e=>{e.preventDefault();void join.post('/organizations/'+association+'/volunteer',{},async()=>onUpdate(await api.get<Me>('/auth/me')))}}>
        <Field label={t('admin.orgs')}><select required value={association} onChange={e=>setAssociation(e.target.value)}><option value="">—</option>
          {orgs.data?.filter(o=>o.approved).map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
        <button disabled={join.busy}>{t('con.apply')}</button></form><ErrorBox error={join.error}/></details>}
    {personal && <OfferForm key={draft ? draft.id+draft.version : "manual"} draft={draft} expanded={!!draft || list.data?.total===0} orgs={orgs.data??[]} onSaved={()=>{clearDraft();setOffset(0);void list.reload()}}/>}
    <div className="page-head">
      <h2 id="donations">{t('con.history')}</h2>
      {!personal && <Field label={t('con.view')}><select value={queue} onChange={e=>{setQueue(e.target.value);setOffset(0)}}>
        <option value="">{t('inbox.filter.all')}</option>
        {me.coordinator_orgs.length>0 && <option value="review">{t('space.review')}</option>}
        <option value="inspection">{t('space.inspection')}</option>
      </select></Field>}
    </div>
    <ErrorBox error={list.error || orgs.error} onRetry={()=>{list.reload();orgs.reload()}}/>
    {list.loading && <Loading/>}
    {list.data?.items.length===0 && <Empty text={t(personal?'space.noOffers':'space.noQueue')}/>}
    {!list.error && list.data?.items.map(o=><OfferCard key={o.id+o.version} offer={o} org={orgs.data?.find(x=>x.id===o.org_id)?.name ?? ''} reload={list.reload}/>)}
    {!!list.data && list.data.total>20 && <div className="row"><button disabled={!offset} onClick={()=>setOffset(offset-20)}>{t('stock.prev')}</button>
      <button disabled={offset+20>=list.data.total} onClick={()=>setOffset(offset+20)}>{t('stock.next')}</button></div>}
  </section>
}

function OfferForm({orgs,onSaved,expanded,draft}:{orgs:Org[];expanded:boolean;onSaved:()=>void;draft:DonationDraft|null}) {
  const {t,lang} = useI18n()
  const products = useLoad(s=>api.get<Item[]>('/items',undefined,s),[])
  const [initial] = useState(()=>new Map<string,DraftLine>((draft?.items??[]).map(line=>[newId(),line])))
  const [preview,setPreview] = useState<string[]|null>(null)
  const [rows,setRows] = useState(()=>initial.size?[...initial.keys()]:[newId()]), [saved,setSaved] = useState(false)
  const submit = useSubmission()
  return <details id="offer" className="card" open={expanded}><summary>{t('con.donate')}</summary>
    <form onChange={e=>{e.currentTarget.dataset.edited="true";setSaved(false);setPreview(null)}} onSubmit={e=>{
      e.preventDefault()
      const form=e.currentTarget, data=new FormData(form)
      const items=rows.map(id=>({item_id:data.get(id+'item'),quantity:Number(data.get(id+'qty')),condition:data.get(id+'condition'),
        batch:data.get(id+'batch'),expires_at:data.get(id+'expiry')?new Date(String(data.get(id+'expiry'))+'T00:00:00Z').toISOString():null}))
      if (draft && !preview) {
        const selected = (name:string)=>form.querySelector<HTMLSelectElement>('select[name="'+name+'"]')?.selectedOptions[0]?.text || ''
        setPreview([...rows.map(id=>[selected(id+'item'),data.get(id+'qty'),selected(id+'condition'),data.get(id+'batch'),data.get(id+'expiry')].filter(Boolean).join(' · ')),
          [selected('org'),selected('method'),data.get('location'),data.get('availability'),data.get('notes')].filter(Boolean).join(' · ')])
        return
      }
      void submit.post('/donations',{org_id:data.get('org')||null,method:data.get('method'),location:data.get('location'),
        availability:data.get('availability'),notes:data.get('notes'),items},()=>{form.reset();delete form.dataset.edited;setRows([newId()]);setSaved(true);onSaved()})
    }}>
      {rows.map((id,i)=><fieldset key={id}><legend>{t('con.product')} {i+1}</legend>
        {initial.has(id) && <p className="muted" dir="auto">{initial.get(id)?.evidence}</p>}
        <Field label={t('con.product')}><select key={products.data ? 'loaded':'loading'} name={id+'item'} required defaultValue={initial.get(id)?.item_id??''}><option value="">—</option>
          {products.data?.map(p=><option key={p.id} value={p.id}>{lang==='ar'?p.name_ar||p.name:p.name} · {t('unit.'+p.unit,p.unit)}</option>)}</select></Field>
        <div className="cols"><Field label={t('req.qty')}><input type="number" name={id+'qty'} defaultValue={initial.get(id)?.quantity??''} min={1} max={1000000} required/></Field>
        <Field label={t('con.condition')}><select required name={id+'condition'} defaultValue={initial.get(id)?.condition??(draft?'':'new')}>{draft && <option value="">—</option>}{['new','used_good','damaged'].map(v=><option value={v} key={v}>{t('con.'+v)}</option>)}</select></Field></div>
        <div className="cols"><Field label={t('con.expiry')}><input type="date" name={id+'expiry'} defaultValue={initial.get(id)?.expires_at??''}/></Field>
        <Field label={t('con.batch')}><input name={id+'batch'} defaultValue={initial.get(id)?.batch??''} maxLength={80}/></Field></div>
        {rows.length>1 && <button className="secondary" type="button" onClick={()=>{setPreview(null);setRows(rows.filter(r=>r!==id))}}>{t('con.remove')}</button>}
      </fieldset>)}
      <button className="secondary" type="button" disabled={rows.length>=30} onClick={()=>{setPreview(null);setRows([...rows,newId()])}}>{t('con.add')}</button>
      <Field label={t('admin.orgs')}><select name="org"><option value="">{t('con.intake')}</option>
        {orgs.filter(o=>o.approved).map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
      <Field label={t('con.handover')}><select name="method" required defaultValue={draft ? draft.method??'' : 'dropoff'}>{draft && <option value="">—</option>}{['dropoff','pickup'].map(m=><option key={m} value={m}>{t('con.'+m)}</option>)}</select></Field>
      <Field label={t('con.location')}><input required defaultValue={draft?.location??''} name="location" maxLength={240}/></Field>
      <Field label={t('con.when')}><input required defaultValue={draft?.availability??''} name="availability" maxLength={160}/></Field>
      <Field label={t('con.notes')}><textarea name="notes" maxLength={500}/></Field>
      <ErrorBox error={submit.error || products.error} onRetry={products.reload}/>
      {preview && <section aria-live="polite"><h3>{t('assistant.preview')}</h3><ul>{preview.map((line,i)=><li key={i}><bdi>{line}</bdi></li>)}</ul></section>}
      <button disabled={submit.busy}>{t(draft && !preview?'assistant.preview':'con.submit')}</button>{saved && <p role="status">{t('con.SUBMITTED')}</p>}
    </form></details>
}

function OfferCard({offer:o,org,reload}:{offer:Offer;org:string;reload:()=>void}) {
  const {t,lang,fmtTime} = useI18n()
  const [action,setAction] = useState(o.actions[0] || '')
  const submit = useSubmission()
  const sites = useLoad(s=>action==='accept'?api.get<Site[]>('/organizations/'+o.org_id+'/receiving-sites',undefined,s):Promise.resolve([]),[action,o.org_id])
  return <article className="card donation" id={'donation-'+o.id}><h3>{org} · {t('con.'+o.status)}</h3>
    <p>{t('con.'+o.method)} · <bdi dir="auto">{o.location}</bdi> · <bdi dir="auto">{o.availability}</bdi></p>{o.notes && <p dir="auto">{o.notes}</p>}
    <ul>{o.items.map(l=><li key={l.id}><strong>{lang==='ar'?l.name_ar||l.name:l.name}</strong> · {t('unit.'+l.unit,l.unit)} · {t('con.promised')} {l.offered}
      {' · '}{t('con.received')} {l.received} · {t('con.acceptedQty')} {l.accepted} · {t('con.'+l.condition)}
      {l.batch && ' · '+l.batch}{l.expires_at && ' · '+fmtTime(l.expires_at)}</li>)}</ul>
    <details><summary>{t('con.timeline')}</summary><ol className="timeline">{o.history.map((h,i)=><li key={i}>{fmtTime(h.at)} · {t('con.'+h.status)} <bdi>{h.note}</bdi></li>)}</ol></details>
    {o.actions.length>0 && <form onSubmit={e=>{
      e.preventDefault(); const f=new FormData(e.currentTarget)
      if (!window.confirm(t('con.confirm'))) return
      const quantities=Object.fromEntries(o.items.filter(l=>f.has(l.id)).map(l=>[l.id,Number(f.get(l.id))]))
      void submit.post('/donations/'+o.id+'/'+action,{expected_version:o.version,note:f.get('note'),warehouse_id:f.get('site')||null,quantities},reload)
    }}>
      <Field label={t('stock.action')}><select value={action} onChange={e=>setAction(e.target.value)}>
        {o.actions.map(a=><option key={a} value={a}>{t('con.'+a)}</option>)}</select></Field>
      {action==='accept' && <Field label={t('stock.site')}><select name="site" defaultValue="" required><option value="">—</option>
        {sites.data?.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>}
      {(action==='receive'||action==='inspect') && o.items.map(l=><Field key={l.id+action} label={(lang==='ar'?l.name_ar||l.name:l.name)+' · '+t(action==='receive'?'con.received':'con.acceptedQty')}>
        <input type="number" name={l.id} min={action==='receive'?l.received:0} max={action==='receive'?l.offered:l.received} required/></Field>)}
      <Field label={t('con.decisionNote')}><input name="note" maxLength={300} required={['reject','arrange'].includes(action)}/></Field>
      <ErrorBox error={submit.error||sites.error} onRetry={reload}/><button disabled={submit.busy}>{t('con.'+action)}</button>
    </form>}
  </article>
}
