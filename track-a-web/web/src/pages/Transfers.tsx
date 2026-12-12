import { useRef, useState } from 'react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Item, WarehouseRow } from '../types'

import type { WorkflowDraft } from '../assistant/types'

interface Site {id:string;name:string;managed:boolean}
interface Transfer {id:string;state:string;source_wh:string;destination_wh:string;item_id:string;requested:number;approved:number;received:number;in_transit:number;version:number}

export default function Transfers({org,site,draft,clearDraft}:{org:string;site:string;draft:WorkflowDraft|null;clearDraft:()=>void}) {
  const {t, lang, fmtNum}=useI18n()
  const sites=useLoad(s=>api.get<Site[]>('/transfer-sites',undefined,s),[])
  const items=useLoad(s=>api.get<Item[]>('/items',undefined,s),[])
  const stock=useLoad(s=>api.get<WarehouseRow[]>('/warehouses',undefined,s),[])
  const rows=useLoad(s=>api.get<Transfer[]>('/transfers',undefined,s),[],10000)
  const [src,setSrc]=useState(draft?.source??''),[dst,setDst]=useState(draft?.destination??''),[sku,setSku]=useState(draft?.item_id??'')
  const [qty,setQty]=useState(draft?String(draft.quantity??''):'1'),[amount,setAmount]=useState('1'),[batch,setBatch]=useState('')
  const [selected,setSelected]=useState(''),[reason,setReason]=useState(''),[busy,setBusy]=useState(false)
  const [error,setError]=useState<unknown>()
  const retry=useRef({body:'',key:''})
  const localSites=stock.data?.filter(w=>!org||w.org_id===org).map(w=>w.id)??[]
  const filtered=rows.data?.filter(r=>(!org||localSites.includes(r.source_wh)||localSites.includes(r.destination_wh)) && (!site||[r.source_wh,r.destination_wh].includes(site)))
  const sel=filtered?.find(r=>r.id===selected)
  const name=(id:string)=>sites.data?.find(s=>s.id===id)?.name
  const label=(id:string)=>{const i=items.data?.find(i=>i.id===id);return i && (lang==='ar'?i.name_ar:i.name)}
  async function post(path:string,body:object){
    if (busy) return
    const signature=JSON.stringify([path,body])
    if(retry.current.body!==signature) retry.current={body:signature,key:newId()}
    setBusy(true); setError(null)
    try { const result=await api.post<Transfer>(path,body,{idempotencyKey:retry.current.key})
      retry.current={body:'',key:''};setSelected(result.id);rows.reload();stock.reload();if(draft && path==='/transfers') clearDraft()
    } catch(e){setError(e)} finally{setBusy(false)}
  }
  function action(step:string,extra:object={}) {
    if(sel && window.confirm(t('tr.confirm')+' '+t('tr.'+step)+' · '+label(sel.item_id)+'?'))
      void post(`/transfers/${sel.id}/${step}`,{expected_version:sel.version,...extra})
  }
  return <section><h1>{t('tr.title')}</h1><ErrorBox error={error||sites.error||items.error||stock.error||rows.error} onRetry={rows.reload}/>
    <div className="cols"><form id="proposal" className="card" onSubmit={e=>{e.preventDefault();void post('/transfers',{source_wh:src,destination_wh:dst,item_id:sku,quantity:Number(qty)})}}>
      <h2>{t('tr.new')}</h2>
      <Field label={t('tr.from')}><select required value={src} onChange={e=>setSrc(e.target.value)}><option value="">—</option>{sites.data?.map(s=><option value={s.id} key={s.id}>{s.name}</option>)}</select></Field>
      <Field label={t('tr.to')}><select required value={dst} onChange={e=>setDst(e.target.value)}><option value="">—</option>{sites.data?.filter(s=>s.id!==src&&(s.managed||sites.data?.find(w=>w.id===src)?.managed)).map(s=><option value={s.id} key={s.id}>{s.name}</option>)}</select></Field>
      <Field label={t('con.product')}><select name="product" required value={sku} onChange={e=>setSku(e.target.value)}><option value="">—</option>{items.data?.map(i=><option key={i.id} value={i.id}>{label(i.id)} ({i.unit})</option>)}</select></Field>
      <Field label={t('req.qty')}><input required type="number" min={1} max={1000000} value={qty} onChange={e=>setQty(e.target.value)}/></Field><button disabled={busy||src===dst}>{t('tr.new')}</button>
    </form><div className="card"><h2>{t('tr.title')}</h2>
      {!filtered?<Loading/>:filtered.length===0?<Empty/>:<ul>{filtered.map(r=><li key={r.id}><button className="secondary" onClick={()=>{setSelected(r.id);setBatch('');setAmount(String(r.in_transit||r.requested));setReason('')}}>
        {name(r.source_wh)} {lang==='ar'?'←':'→'} {name(r.destination_wh)} · {label(r.item_id)} · {t('tr.'+r.state)}
      </button></li>)}</ul>}
    </div></div>
    {sel&&<div className="card"><h2>{label(sel.item_id)} · {t('tr.'+sel.state)}</h2>
      <p>{t('tr.requested')} {fmtNum(sel.requested)} · {t('tr.transit')} {fmtNum(sel.in_transit)} · {t('tr.received')} {fmtNum(sel.received)}</p>
      {['requested','dispatched','partially_received','discrepancy'].includes(sel.state)&&<Field label={t('req.qty')}><input type="number" min={1} value={amount} onChange={e=>setAmount(e.target.value)}/></Field>}
      {sel.state==='requested'&&sites.data?.find(s=>s.id===sel.source_wh)?.managed && <>
        <Field label={t('tr.batch')}><select value={batch} onChange={e=>setBatch(e.target.value)}><option value="">—</option>
        {stock.data?.find(w=>w.id===sel.source_wh)?.lots.filter(l=>l.item_id===sel.item_id&&l.available>0).map(l=><option key={l.id} value={l.id}>{l.item} · {fmtNum(l.available)} · {l.id.slice(-8)}</option>)}</select></Field>
        <button disabled={!batch||busy||Number(amount)<1} onClick={()=>action('approve',{quantity:Number(amount),lot_id:batch})}>{t('tr.approve')}</button></>}
      {sel.state==='awaiting_destination' && sites.data?.find(s=>s.id===sel.destination_wh)?.managed &&
        <button disabled={busy} onClick={()=>action('endorse')}>{t('tr.endorse')}</button>}
      {['requested','awaiting_destination'].includes(sel.state) && <><Field label={t('common.reason')}><input value={reason} onChange={e=>setReason(e.target.value)} maxLength={300}/></Field>
        <button className="secondary" disabled={busy||!reason.trim()} onClick={()=>action('reject',{reason})}>{t('tr.reject')}</button></>}
      {sel.state==='reserved' &&sites.data?.find(s=>s.id===sel.source_wh)?.managed&&<button disabled={busy} onClick={()=>action('dispatch')}>{t('tr.dispatch')}</button>}
      {['awaiting_destination','requested','reserved'].includes(sel.state)&&<button className="secondary" disabled={busy} onClick={()=>action('cancel')}>{t('tr.cancel')}</button>}
      {sel.in_transit>0&&sites.data?.find(s=>s.id===sel.destination_wh)?.managed&&<>
        <button disabled={busy||Number(amount)<1||Number(amount)>sel.in_transit} onClick={()=>action('receive',{quantity:Number(amount)})}>{t('tr.receive')}</button>
        <Field label={t('family.reason')}><input value={reason} onChange={e=>setReason(e.target.value)}/></Field>
        <button className="secondary" disabled={busy||!reason.trim()||Number(amount)<1} onClick={()=>action('loss',{quantity:Number(amount),reason})}>{t('tr.loss')}</button></>}
    </div>}
  </section>
}
