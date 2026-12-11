import {useMemo,useState} from 'react'
import {api,newId} from '../api'
import {Empty,ErrorBox,Field,useLoad} from '../components'
import {useI18n} from '../i18n'
import type {NeedRow,WarehouseRow} from '../types'

type Row={id:string;item_id:string;item:string;item_ar:string;quantity:number;unit:string;status:string;reason:string;warehouse_id:string}

export function RequestReservation({needs}:{needs:NeedRow[]}) {
  const {t}=useI18n()
  const [need,setNeed]=useState(''),[wid,setWid]=useState(''),[qty,setQty]=useState(''),[busy,setBusy]=useState(false),[err,setErr]=useState<unknown>()
  const sites=useLoad(s=>api.get<{id:string;name:string}[]>('/stock-request-sites',undefined,s),[])
  const history=useLoad(s=>need?api.get<Row[]>('/stock-requests',{need_id:need},s):Promise.resolve([]),[need])
  const key=useMemo(newId,[wid,need,qty])
  return <details><summary>{t('sr.request')}</summary><form onSubmit={async e=>{
    e.preventDefault();setBusy(true);setErr(null)
    try {await api.post('/needs/'+need+'/stock-requests',{warehouse_id:wid,quantity:Number(qty)},{idempotencyKey:key});setQty('');history.reload()}
    catch(error){setErr(error)} finally{setBusy(false)}
  }}>
    <Field label={t('req.label')}><select required value={need} onChange={e=>setNeed(e.target.value)}><option value="">—</option>
      {needs.filter(n=>n.item && n.review_status==='confirmed').map(n=><option key={n.id} value={n.id}>{n.original_label} · {n.unit}</option>)}</select></Field>
    <Field label={t('stock.site')}><select required value={wid} onChange={e=>setWid(e.target.value)}><option value="">—</option>
      {sites.data?.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
    <Field label={t('req.qty')}><input required type="number" min={1} max={1000000} value={qty} onChange={e=>setQty(e.target.value)}/></Field>
    <button disabled={busy}>{t('sr.request')}</button></form>
    <ErrorBox error={err||sites.error||history.error} onRetry={history.reload}/>
    <ul>{history.data?.map(r=><li key={r.id}>{t('sr.'+r.status)} · {r.quantity} {r.unit} <bdi>{r.reason}</bdi></li>)}</ul></details>
}

export function ReviewReservations({site,reload}:{site:WarehouseRow;reload:()=>void}) {
  const {t,lang}=useI18n()
  const [offset,setOffset]=useState(0),[busy,setBusy]=useState(false),[err,setErr]=useState<unknown>()
  const rows=useLoad(s=>api.get<Row[]>('/stock-requests',{warehouse_id:site.id,offset},s),[site.id,offset],15000)
  return <details className="card"><summary>{t('sr.review')}</summary><ErrorBox error={err||rows.error} onRetry={rows.reload}/>
    {rows.data?.length===0 && <Empty/>}
    {rows.data?.map(r=><div key={r.id}><h3>{lang==='ar'?r.item_ar:r.item} · {r.quantity} {r.unit} · {t('sr.'+r.status)}</h3>
      {r.status==='pending' && <form onSubmit={async e=>{e.preventDefault();const f=new FormData(e.currentTarget);const action=f.get('decision')
        if(!window.confirm(t('perm.confirmDecision'))) return
        setBusy(true);setErr(null)
        try {await api.post('/stock-requests/'+r.id+'/'+action,{lot_id:f.get('lot')||null,reason:f.get('reason')},
          {idempotencyKey:[r.id,action,f.get('lot')||'none'].join('-')});rows.reload();reload()} catch(error){setErr(error)} finally{setBusy(false)}
      }}><Field label={t('stock.action')}><select name="decision"><option value="approve">{t('admin.approve')}</option><option value="reject">{t('sr.reject')}</option></select></Field>
        <Field label={t('stock.batch')}><select name="lot"><option value="">—</option>
          {site.lots.filter(l=>l.item_id===r.item_id && l.available>=r.quantity).map(l=><option value={l.id} key={l.id}>{l.item} · {l.id.slice(0,8)} · {l.available}</option>)}</select></Field>
        <Field label={t('common.reason')}><input name="reason" maxLength={300}/></Field><button disabled={busy}>{t('common.save')}</button></form>}</div>)}
    {(offset>0||rows.data?.length===25) && <div className="row"><button disabled={!offset} onClick={()=>setOffset(offset-25)}>{t('stock.prev')}</button>
      <button disabled={rows.data?.length!==25} onClick={()=>setOffset(offset+25)}>{t('stock.next')}</button></div>}
  </details>
}
