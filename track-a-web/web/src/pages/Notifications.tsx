import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'

export default function Notifications() {
  const {t,fmtTime}=useI18n()
  const [offset,setOffset]=useState(0),[error,setError]=useState<unknown>()
  const feed=useLoad(s=>api.get<{items:{id:string;action:string;at:string;read_at:string|null}[];more:boolean}>('/notifications',{offset},s),[offset],15000)
  return <section className="card"><h1>{t('notice.title')}</h1><ErrorBox error={error||feed.error} onRetry={feed.reload}/>
    {feed.loading && !feed.data && <Loading/>}{feed.data?.items.length===0 && <Empty/>}
    <ul>{feed.data?.items.map(n=><li className="row spread" key={n.id}><span>{t('notice.'+n.action,n.action.startsWith('donation.')?t('con.'+n.action.slice(9).toUpperCase()):n.action)} · {fmtTime(n.at)}</span>
      {n.read_at?<span>{t('notice.read')}</span>:<button className="secondary" onClick={async()=>{
        try {await api.post('/notifications/'+n.id+'/acknowledge');setError(null);feed.reload()} catch(e){setError(e)}
      }}>{t('notice.mark')}</button>}</li>)}</ul>
    {(offset>0 || feed.data?.more) && <div className="row"><button disabled={!offset} onClick={()=>setOffset(offset-25)}>{t('stock.prev')}</button>
      <button disabled={!feed.data?.more} onClick={()=>setOffset(offset+25)}>{t('stock.next')}</button></div>}</section>
}
