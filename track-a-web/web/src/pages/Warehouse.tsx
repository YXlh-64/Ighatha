import {ReviewReservations} from './StockRequests'
import { useRef, useState } from 'react'
import { api, newId, request } from '../api'
import { Empty, ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Item, Me, Org, WarehouseRow } from '../types'

type Movement = {id:string; kind:string; item:string; item_ar:string; unit:string; quantity:number; at:string}
export default function Warehouse({me,org,initialSite=""}:{me:Me;org:string;initialSite?:string}) {
  const {t,lang,fmtTime}=useI18n()
  const delegated=me.roles.includes('warehouse_manager')
  const stock=useLoad(s=>delegated?api.get<WarehouseRow[]>('/warehouses',undefined,s):Promise.resolve([]),[delegated])
  const [site,setSite]=useState(initialSite), [batch,setBatch]=useState(''), [offset,setOffset]=useState(0)
  const [action,setAction]=useState('receipt'), [qty,setQty]=useState(''), [reason,setReason]=useState('')
  const [busy,setBusy]=useState(false), [error,setError]=useState<unknown>()
  const pending=useRef({payload:'',key:''})
  const managed=stock.data?.filter(w=>!org||w.org_id===org)
  const warehouse=managed?.find(w=>w.id===site) ?? managed?.[0]
  const lot=warehouse?.lots.find(l=>l.id===batch) ?? warehouse?.lots[0]
  const wid=warehouse?.id
  const history=useLoad(s=>wid?api.get<{items:Movement[];total:number}>(`/warehouses/${wid}/movements`,{offset},s):Promise.resolve(null),[wid,offset])
  const inspection=useLoad(s=>wid?api.get<{total:number}>('/donations',{view:'incoming',warehouse_id:wid,queue:'inspection',limit:1},s):Promise.resolve(null),[wid])
  const transfers=useLoad(s=>wid?api.get<{source_wh:string;destination_wh:string;state:string}[]>('/transfers',undefined,s):Promise.resolve([]),[wid])
  const pendingCount=transfers.data?.filter(r=>(r.source_wh===wid||r.destination_wh===wid)&&
    ['requested','awaiting_destination','reserved','dispatched','partially_received','discrepancy'].includes(r.state)).length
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
    {stock.loading && !stock.data && <Loading/>}{managed?.length===0 && <Empty text={t('space.noStock')}/>}
    {warehouse && <div className="card">
      <Field label={t('stock.site')}><select value={warehouse.id} onChange={e=>{setSite(e.target.value);setBatch('');setOffset(0)}}>
        {managed?.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
      <ErrorBox error={inspection.error||transfers.error} onRetry={()=>{inspection.reload();transfers.reload()}}/>
      <div className="work-queue warehouse-links">
        <a href={'#/contributions?site='+wid}>{t('con.incoming')}</a>
        <a href={'#/contributions?queue=inspection&site='+wid}>{t('space.inspection')}<b>{inspection.data?.total}</b></a>
        <a href="#/transfers">{t('space.pending')}<b>{pendingCount}</b></a>
      </div>
      <h2>{t('cov.stock')}</h2>
      <div className="table-wrap stock-levels" tabIndex={0} role="region" aria-label={t('cov.stock')}><table>
        <thead><tr><th>{t('con.product')}</th>{['onHand','available','reserved','expiring'].map(k=><th key={k}>{t('res.'+k)}</th>)}<th>{t('cov.expired')}</th></tr></thead>
        <tbody>{warehouse.stock.map(row=><tr key={row.item_id}>
          <td>{lang==='ar'?row.name_ar:row.name} · {t('unit.'+row.unit,row.unit)}</td>
          <td>{row.on_hand}</td><td><strong>{row.available}</strong></td><td>{row.reserved}</td><td>{row.expiring_7d}</td><td>{row.expired}</td>
        </tr>)}</tbody>
      </table></div>
      {lot ? <details><summary>{t('stock.action')}</summary><form onSubmit={e=>{e.preventDefault();if (window.confirm(t('stock.confirm'))) void save()}}>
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
      </form></details> : <Empty/>}
    </div>}
    {warehouse && <ReviewReservations key={warehouse.id} site={warehouse} reload={stock.reload}/>}
    <WarehouseControls key={wid} me={me} site={warehouse} reload={stock.reload}/>
    {warehouse && history.data && <div className="card"><h2 id="ledger">{t('stock.ledger')}</h2>{history.data.items.length===0 && <Empty/>}
      <div className="table-wrap"><table><thead><tr><th>{t('common.updated')}</th><th>{t('stock.action')}</th><th>{t('con.product')}</th><th>{t('req.qty')}</th></tr></thead>
        <tbody>{history.data.items.map(m=><tr key={m.id}><td><Id>{fmtTime(m.at)}</Id></td><td>{t('move.'+m.kind,m.kind)}</td>
          <td>{lang==='ar'?m.item_ar:m.item}</td><td><Id>{m.quantity} {t('unit.'+m.unit,m.unit)}</Id></td></tr>)}</tbody></table></div>
      <button disabled={!offset} onClick={()=>setOffset(offset-25)}>{t('stock.prev')}</button>
      <button disabled={offset+25>=history.data.total} onClick={()=>setOffset(offset+25)}>{t('stock.next')}</button>
    </div>}
  </section>
}


type AlertRow={kind:string;item:string;item_ar:string;quantity:number;unit:string;threshold?:number;batch?:string}

function WarehouseControls({me,site,reload}:{me:Me;site?:WarehouseRow;reload:()=>void}) {
  const {t,lang}=useI18n()
  const items=useLoad(s=>api.get<Item[]>('/items',undefined,s),[])
  const orgs=useLoad(s=>api.get<Org[]>('/organizations',undefined,s),[])
  const alerts=useLoad(s=>site?api.get<AlertRow[]>('/warehouses/'+site.id+'/alerts',undefined,s):Promise.resolve([]),[site?.id,site?.version,site?.lots.map(l=>l.version).join(',')])
  const [error,setError]=useState<unknown>(),[busy,setBusy]=useState(false),[notice,setNotice]=useState('')
  const pendingReceipt=useRef({body:'',key:''})
  function receiptKey(f:FormData) {
    const body=JSON.stringify([site?.id,...f.entries()])
    if(pendingReceipt.current.body!==body) pendingReceipt.current={body,key:newId()}
    return pendingReceipt.current.key
  }
  async function save(e:React.FormEvent<HTMLFormElement>,fn:(f:FormData)=>Promise<unknown>) {
    e.preventDefault();const form=e.currentTarget, f=new FormData(form)
    setError(null);setNotice('');setBusy(true)
    try {await fn(f);pendingReceipt.current.body='';form.reset();reload();items.reload();alerts.reload();setNotice(t('common.saved'))} catch(err){setError(err)} finally {setBusy(false)}
  }
  const products=<Field label={t('con.product')}><select name="item" required defaultValue=""><option value="">—</option>{items.data?.map(i=><option value={i.id} key={i.id}>{lang==='ar'?i.name_ar:i.name} · {i.unit}</option>)}</select></Field>
  return <section className="card"><ErrorBox error={error||items.error||alerts.error||orgs.error} onRetry={()=>{items.reload();alerts.reload();orgs.reload()}}/>
    {site && <><h2 id="alerts">{t('stock.alerts')}</h2>{alerts.data?.length===0?<Empty/>:<ul>{alerts.data?.map((a,i)=>
      <li key={i}>{t('stock.'+a.kind)} · {lang==='ar'?a.item_ar:a.item} · {a.quantity} {a.unit} {a.threshold!==undefined && ' / '+a.threshold}</li>)}</ul>}
    <details><summary>{t('stock.threshold')}</summary><form onSubmit={e=>void save(e,f=>request('PUT','/warehouses/'+site.id+'/threshold',{
       item_id:f.get('item'),minimum:Number(f.get('min')),maximum:Number(f.get('max'))}))}>{products}
       <Field label={t('stock.min')}><input type="number" name="min" min={0} max={1000000} required/></Field>
       <Field label={t('stock.max')}><input type="number" name="max" min={0} max={1000000} required/></Field>
       <button disabled={busy}>{t('common.save')}</button></form></details>
    <details><summary>{t('stock.newLot')}</summary><form onSubmit={e=>void save(e,f=>api.post('/lots',{
      warehouse_id:site.id,item_id:f.get('item'),quantity:Number(f.get('qty')),expires_at:f.get('expiry')?new Date(String(f.get('expiry'))+'T00:00:00Z').toISOString():null},
      {idempotencyKey:receiptKey(f)}))}>{products}
      <Field label={t('req.qty')}><input type="number" name="qty" min={1} max={1000000} required/></Field>
      <Field label={t('con.expiry')}><input type="date" name="expiry"/></Field><button disabled={busy}>{t('common.save')}</button></form></details>
    <details><summary>{t('stock.operatingDetails')}</summary><form key={site.id+site.version} onSubmit={e=>void save(e,f=>api.patch('/warehouses/'+site.id+'/location',{
      expected_version:site.version,capacity_note:f.get('capacity'),operational_status:f.get('status'),address:f.get('address'),latitude:f.get('lat')?Number(f.get('lat')):null,longitude:f.get('lon')?Number(f.get('lon')):null}))}>
      <Field label={t('stock.siteStatus')}><select name="status" defaultValue={site.operational_status}>
        {['unknown','open','limited','closed'].map(v=><option key={v} value={v}>{t('site.'+v)}</option>)}</select></Field>
      <Field label={t('stock.capacityNote')}><input name="capacity" maxLength={200} defaultValue={site.capacity_note??''}/></Field>
      <Field label={t('stock.address')}><input name="address" maxLength={240} defaultValue={site.address??''}/></Field>
      <Field label={t('vol.lat')}><input type="number" step="any" min={-90} max={90} name="lat" defaultValue={site.latitude??''}/></Field>
      <Field label={t('vol.lon')}><input type="number" step="any" min={-180} max={180} name="lon" defaultValue={site.longitude??''}/></Field>
      <button disabled={busy}>{t('common.save')}</button></form></details></>}
    {me.roles.includes('warehouse_manager') && <details><summary>{t('stock.newItem')}</summary><form onSubmit={e=>void save(e,f=>api.post('/items',Object.fromEntries(f)))}>
      {['code','name','name_ar','unit'].map(k=><Field key={k} label={t('stock.'+k)}><input name={k} required maxLength={k==='unit'?20:k==='code'?40:120}/></Field>)}
      <Field label={t('req.category')}><select name="category">{['water','food','shelter','health','hygiene','clothing','other'].map(c=><option key={c} value={c}>{t('cat.'+c,c)}</option>)}</select></Field>
      <button disabled={busy}>{t('common.save')}</button></form></details>}
    {me.coordinator_orgs.length>0 && <details><summary>{t('stock.newSite')}</summary><form onSubmit={e=>void save(e,f=>api.post('/warehouses',Object.fromEntries(f)))}>
      <Field label={t('admin.orgs')}><select name="org_id">{orgs.data?.filter(o=>me.coordinator_orgs.includes(o.id)).map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
      <Field label={t('stock.name')}><input name="name" required maxLength={120}/></Field><button disabled={busy}>{t('common.save')}</button></form></details>}
    {notice && <p role="status">{notice}</p>}
  </section>
}
