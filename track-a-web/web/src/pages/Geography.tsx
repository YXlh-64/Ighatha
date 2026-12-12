import {useEffect,useRef,useState} from 'react'
import {api} from '../api'
import {Empty,ErrorBox,Field,useLoad} from '../components'
import {useI18n} from '../i18n'
import type {Area} from '../types'

type Place={id:string;label:string;area_id:string|null;latitude:number|null;longitude:number|null;accuracy:number|null;at:string|null;state:string|null}
type Fix=Place & {latitude:number;longitude:number}
function located(p:Place):p is Fix {return p.latitude!==null && p.longitude!==null}
function distance(a:Fix,b:Fix) {
  const rad=Math.PI/180
  const h=Math.sin((a.latitude-b.latitude)*rad/2)**2+
    Math.cos(a.latitude*rad)*Math.cos(b.latitude*rad)*Math.sin((a.longitude-b.longitude)*rad/2)**2
  return 12742*Math.asin(Math.sqrt(Math.min(1,h)))
}

function CoordinateMap({points,label}:{points:Fix[];label:string}) {
  const ref=useRef<HTMLCanvasElement>(null)
  useEffect(()=>{
    const c=ref.current?.getContext('2d')
    if(!c || !points.length) return
    const xs=points.map(p=>p.longitude),ys=points.map(p=>p.latitude)
    const x=(Math.max(...xs)+Math.min(...xs))/2, y=(Math.max(...ys)+Math.min(...ys))/2
    const lonScale=Math.max(0.01,Math.cos(y*Math.PI/180))
    const scale=Math.min(560/Math.max(.01,(Math.max(...xs)-Math.min(...xs))*lonScale),
                         210/Math.max(.01,Math.max(...ys)-Math.min(...ys)))
    c.fillStyle='#f5f7f2';c.fillRect(0,0,640,260);c.fillStyle='#164c42'
    c.font='14px sans-serif';c.direction='ltr';c.textAlign='left'
    points.forEach((p,i)=>{const px=320+(p.longitude-x)*lonScale*scale,py=130-(p.latitude-y)*scale
      c.beginPath();c.arc(px,py,5,0,2*Math.PI);c.fill();c.fillText(String(i+1),px+7,py-4)})
  },[points])
  return <canvas ref={ref} width={640} height={260} style={{maxWidth:'100%',height:'auto'}} role="img" aria-label={label}/>
}

export default function Geography({org}:{org:string}) {
  const {t,fmtTime,lang}=useI18n()
  const [kind,setKind]=useState('case'),[area,setArea]=useState(''),[offset,setOffset]=useState(0),[origin,setOrigin]=useState('')
  const areas=useLoad(s=>api.get<Area[]>('/areas',undefined,s),[])
  const places=useLoad(s=>api.get<{items:Place[];more:boolean}>('/geography',{kind,org_id:org,area_id:area||undefined,offset},s),[org,kind,area,offset])
  const rows=places.data?.items??[],fixes=rows.filter(located),base=fixes.find(p=>p.id===origin)
  const ordered=base?[...rows].sort((a,b)=>(located(a)?distance(base,a):Infinity)-(located(b)?distance(base,b):Infinity)):rows
  const points=ordered.filter(located)
  return <details className="card"><summary>{t('geo.title')}</summary><div className="cols">
    <Field label={t('geo.show')}><select value={kind} onChange={e=>{setKind(e.target.value);setOffset(0);setOrigin('')}}>
      {['case','warehouse','volunteer','mission','household','area'].map(k=><option key={k} value={k}>{t('geo.'+k)}</option>)}</select></Field>
    <Field label={t('req.area')}><select value={area} onChange={e=>{setArea(e.target.value);setOffset(0)}}><option value="">—</option>
      {areas.data?.map(a=><option key={a.id} value={a.id}>{lang==='ar'?a.name_ar:a.name}</option>)}</select></Field></div>
    <ErrorBox error={places.error||areas.error} onRetry={places.reload}/>
    {fixes.length>0 && <><Field label={t('geo.from')}><select value={origin} onChange={e=>setOrigin(e.target.value)}><option value="">—</option>
      {fixes.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></Field><CoordinateMap points={points} label={t('geo.map')}/></>}
    {places.data && !rows.length && <Empty/>}<ol>{ordered.map(p=><li key={p.id}><bdi>{p.label}</bdi> · {located(p)?
      <><bdi>{p.latitude}, {p.longitude}</bdi> {p.accuracy!==null && <bdi>±{p.accuracy} m</bdi>} {p.at && fmtTime(p.at)}
      {base && <bdi> · {distance(base,p).toFixed(1)} km</bdi>}</>:t('geo.noFix')}
      {p.state && ' · '+t('state.'+p.state,t('vol.'+p.state,t('task.'+p.state,p.state)))}</li>)}</ol>
    {(offset>0||places.data?.more) && <div className="row"><button disabled={offset===0} onClick={()=>setOffset(offset-100)}>{t('stock.prev')}</button>
      <button disabled={!places.data?.more} onClick={()=>setOffset(offset+100)}>{t('stock.next')}</button></div>}
  </details>
}
