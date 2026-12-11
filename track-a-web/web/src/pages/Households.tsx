import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Me, Org } from '../types'

interface Row {id:string; opaque_ref:string; household_size:number|null}
interface History {id:string;can_edit:boolean;verified_at:string|null;reference:string;version:number;delivered:{item:string;unit:string;quantity:number}[]}

export default function Households({me}:{me:Me}) {
  const {t,fmtNum}=useI18n()
  const [query,setQuery]=useState(''), [fid,setFid]=useState(''), [token,setToken]=useState('')
  const [size,setSize]=useState('1'), [org,setOrg]=useState(me.coordinator_orgs[0])
  const [shareOrg,setShareOrg]=useState('')
  const [qr,setQr]=useState<{image:string;token:string}|null>(null), [err,setErr]=useState<unknown>()
  const [busy,setBusy]=useState(false), [other,setOther]=useState(''), [reason,setReason]=useState('')
  const orgs=useLoad(s=>api.get<Org[]>('/organizations',undefined,s),[])
  const list=useLoad(s=>api.get<Row[]>('/families',{q:query},s),[query])
  const detail=useLoad(s=>fid?api.get<History>(`/families/${fid}/aid-history`,undefined,s):Promise.resolve(null),[fid])
  const h=detail.data?.id===fid?detail.data:null
  function select(id:string) {setFid(id);setQr(null);setOther('');setReason('')}
  async function save(fn:()=>Promise<void>) {
    setErr(null); setBusy(true)
    try { await fn(); list.reload(); detail.reload() } catch(e) {setErr(e)} finally {setBusy(false)}
  }
  return <section><h1>{t('family.title')}</h1><ErrorBox error={err||list.error||detail.error||orgs.error} onRetry={list.reload}/>
    <div className="cols"><div className="card">
    <Field label={t('family.find')}><input value={query} onChange={e=>setQuery(e.target.value)}/></Field>
    {list.loading && !list.data && <Loading/>}{list.data?.length===0 && <Empty/>}
    <ul>{list.data?.map(r=><li key={r.id}><button className="secondary" onClick={()=>select(r.id)}><Id>{r.opaque_ref}</Id> · {fmtNum(r.household_size)}</button></li>)}</ul>
    <form onSubmit={e=>{e.preventDefault();void save(async()=>{
      const row=await api.post<History>('/families/qr/lookup',{token:token.trim()});select(row.id)
    })}}><Field label={t('family.token')}><input dir="ltr" value={token} onChange={e=>setToken(e.target.value)} required/></Field>
    <button disabled={busy}>{t('family.lookup')}</button></form>
    </div><div className="card"><h2>{t('family.create')}</h2>
    <form onSubmit={e=>{e.preventDefault();void save(async()=>{
      const row=await api.post<{id:string}>('/families',{org_id:org,household_size:Number(size)});select(row.id)
    })}}>
      <Field label={t('admin.orgs')}><select value={org} onChange={e=>setOrg(e.target.value)}>{orgs.data?.filter(o=>me.coordinator_orgs.includes(o.id)).map(o=><option value={o.id} key={o.id}>{o.name}</option>)}</select></Field>
      <Field label={t('family.size')}><input type="number" min={1} max={200} value={size} onChange={e=>setSize(e.target.value)} required/></Field>
      <button disabled={busy}>{t('common.save')}</button>
    </form></div></div>
    {h && <div className="card"><h2><Id>{h.reference}</Id></h2><h3>{t('family.history')}</h3>
    {h.delivered.length===0?<Empty/>:<ul>{h.delivered.map(d=><li key={d.item+d.unit}>{d.item} · {fmtNum(d.quantity)} {d.unit}</li>)}</ul>}
    {h.can_edit && <>{!h.verified_at && <button disabled={busy} onClick={()=>void save(async()=>{await api.post(`/families/${fid}/verify`,{expected_version:h.version})})}>{t('family.verify')}</button>}
    <details><summary>{t('family.share')}</summary><Field label={t('admin.orgs')}><select value={shareOrg} onChange={e=>setShareOrg(e.target.value)}>
    <option value="">—</option>{orgs.data?.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
    <Field label={t('common.reason')}><input value={reason} maxLength={300} onChange={e=>setReason(e.target.value)}/></Field>
    <button disabled={busy || !reason.trim() || !shareOrg} onClick={()=>void save(async()=>{await api.post(`/families/${fid}/share`,{destination:shareOrg,reason,expected_version:h.version})})}>{t('family.share')}</button></details>
    <button disabled={busy} onClick={()=>{if(window.confirm(t('family.revoke'))) void save(async()=>{
      setQr(await api.post(`/families/${fid}/qr/rotate`,{expected_version:h.version}))
    })}}>{t('family.rotate')}</button>
    {qr && <div><img src={qr.image} alt={t('family.token')} width={180} height={180}/><p className="user-text"><Id>{qr.token}</Id></p><a href={qr.image} download={h.reference+".svg"}>{t('family.download')}</a></div>}
    <details><summary>{t('family.merge')}</summary><form onSubmit={e=>{e.preventDefault();if(window.confirm(t('family.confirmMerge'))) void save(async()=>{
      const row=await api.post<History>(`/families/${fid}/merge`,{destination:other,reason,expected_version:h.version});select(row.id)
    })}}><Field label={t('family.keep')}><select value={other} onChange={e=>setOther(e.target.value)} required><option value="">—</option>{list.data?.filter(r=>r.id!==fid).map(r=><option key={r.id} value={r.id}>{r.opaque_ref}</option>)}</select></Field>
    <Field label={t('family.reason')}><input required maxLength={300} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
    <button disabled={busy || !other}>{t('family.merge')}</button></form></details></>}</div>}
  </section>
}
