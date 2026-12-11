import { useRef, useState } from 'react'
import { api, newId } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { WarehouseRow } from '../types'

type Movement = {id:string; kind:string; item:string; item_ar:string; unit:string; quantity:number; at:string}
export default function Warehouse() {
  const {t,lang,fmtTime}=useI18n()
  const stock=useLoad(s=>api.get<WarehouseRow[]>('/warehouses',undefined,s),[])
  const [site,setSite]=useState(''), [batch,setBatch]=useState(''), [offset,setOffset]=useState(0)
  const [action,setAction]=useState('receipt'), [qty,setQty]=useState(''), [reason,setReason]=useState('')
  const [busy,setBusy]=useState(false), [error,setError]=useState<unknown>()
  const pending=useRef({payload:'',key:''})
  const warehouse=stock.data?.find(w=>w.id===site) ?? stock.data?.[0]
  const lot=warehouse?.lots.find(l=>l.id===batch) ?? warehouse?.lots[0]
  const wid=warehouse?.id
  const history=useLoad(s=>wid?api.get<{items:Movement[];total:number}>(`/warehouses/${wid}/movements`,{offset},s):Promise.resolve(null),[wid,offset])
  async function save() {
    if (!lot || busy || !reason.trim()) return
    setError(null); setBusy(true)
    const path=action==='quarantine'?`/stock/lots/${lot.id}/quarantine`:'/stock/movements'
    const body=action==='quarantine'?{expected_version:lot.version,quarantined:!lot.quarantined,reason}:
      {expected_version:lot.version,kind:action,lot_id:lot.id,quantity:Number(qty),reason}
    const payload=JSON.stringify([path,body])
    if (pending.current.payload!==payload) pending.current={payload,key:newId()}
    try {
      await api.post(path,body,{idempotencyKey:pending.current.key})
      stock.reload(); history.reload(); setQty(''); setReason('')
    } catch(e) {setError(e)} finally {setBusy(false)}
  }
  return <section><h1>{t('stock.manage')}</h1><ErrorBox error={stock.error||history.error||error} onRetry={()=>{stock.reload();history.reload()}}/>
    {stock.loading && !stock.data && <Loading/>}{stock.data?.length===0 && <Empty/>}
    {warehouse && <div className="card">
      <Field label={t('stock.site')}><select value={warehouse.id} onChange={e=>{setSite(e.target.value);setBatch('');setOffset(0)}}>
        {stock.data?.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
      {lot ? <form onSubmit={e=>{e.preventDefault();if (window.confirm(t('stock.confirm'))) void save()}}>
        <Field label={t('stock.batch')}><select value={lot.id} onChange={e=>setBatch(e.target.value)}>{warehouse.lots.map(l=>
          <option key={l.id} value={l.id}>{l.item} · {l.id.slice(0,8)} · {l.expires_at?.slice(0,10) ?? '—'}</option>)}</select></Field>
        <p>{t('res.onHand')} <Id>{lot.on_hand}</Id> · {t('res.available')} <Id>{lot.available}</Id>
          {lot.quarantined && ' · '+t('cov.quarantined')}</p>
        <Field label={t('stock.action')}><select value={action} onChange={e=>setAction(e.target.value)}>
          <option value="receipt">{t('stock.receipt')}</option><option value="correction">{t('stock.correction')}</option>
          <option value="quarantine">{t(lot.quarantined?'stock.clear':'stock.quarantine')}</option></select></Field>
        {action!=='quarantine' && <Field label={t('req.qty')}><input type="number" step={1} min={action==='receipt'?1:-1000000}
          max={1000000} required value={qty} onChange={e=>setQty(e.target.value)}/></Field>}
        <Field label={t('common.reason')}><input value={reason} required maxLength={300} onChange={e=>setReason(e.target.value)}/></Field>
        <button disabled={busy || !reason.trim() || (action!=='quarantine' && !Number(qty))}>{t('common.save')}</button>
      </form> : <Empty/>}
    </div>}
    {history.data && <div className="card"><h2>{t('stock.ledger')}</h2>{history.data.items.length===0 && <Empty/>}
      <ul>{history.data.items.map(m=><li key={m.id}><bdi>{fmtTime(m.at)}</bdi> · {t('move.'+m.kind)} ·
        {' '}{lang==='ar'?m.item_ar:m.item} · <Id>{m.quantity} {m.unit}</Id></li>)}</ul>
      <button disabled={!offset} onClick={()=>setOffset(offset-25)}>{t('stock.prev')}</button>
      <button disabled={offset+25>=history.data.total} onClick={()=>setOffset(offset+25)}>{t('stock.next')}</button>
    </div>}
  </section>
}
