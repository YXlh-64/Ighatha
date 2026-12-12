import { useState } from 'react'
import { api, request } from '../api'
import { Empty, ErrorBox, Field, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Area, Me, Org } from '../types'

import { MemberPermissions, type Roster } from './MemberPermissions'

export default function Teams({ me }: { me: Me }) {
  const { t } = useI18n()
  const [org, setOrg] = useState(me.coordinator_orgs[0])
  const [name, setName] = useState('')
  const [invitation,setInvitation]=useState('')
  const [team, setTeam] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>()
  const orgs = useLoad(s => api.get<Org[]>('/organizations', undefined, s), [])
  const offers = useLoad(s => api.get<{id:string;reference:string;target_org:string}[]>('/handoffs',undefined,s), [], 10000)
  const roster = useLoad(s => api.get<Roster>(`/organizations/${org}/roster`, undefined, s), [org])
  async function save(fn: () => Promise<unknown>) {
    setBusy(true)
    setErr(null)
    try { await fn(); roster.reload() } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const current = roster.data?.teams.find(row => row.id === team)
  return <section className="card narrow"><h1>{t('teams.title')}</h1>
    <ErrorBox error={err || orgs.error || roster.error} onRetry={roster.reload}/>
    <h2>{t('handoff.incoming')}</h2><ErrorBox error={offers.error} onRetry={offers.reload}/>
    {offers.data?.length===0 && <Empty/>}{offers.data?.filter(h=>me.coordinator_orgs.includes(h.target_org)).map(h=><div className="row" key={h.id}><bdi>{h.reference}</bdi>
      {(['accept','decline'] as const).map(action=><button disabled={busy} key={action} onClick={()=>window.confirm(t('space.confirm')) && void save(async()=>{
        await api.post(`/handoffs/${h.id}/${action}`); offers.reload()
      })}>{t('tasks.'+action)}</button>)}</div>)}
    <Field label={t('admin.orgs')}><select value={org} onChange={e => {setOrg(e.target.value); setTeam('');setInvitation('')}}>
      {orgs.data?.filter(o => me.coordinator_orgs.includes(o.id)).map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
    </select></Field>
    <OrganizationProfile key={org} org={org}/>
    {invitation && <p role="status" className="user-text">{t('join.token')} · <bdi>{invitation}</bdi></p>}
    <form onSubmit={e => {e.preventDefault(); void save(async () => {
      const row = await api.post<{id:string}>(`/organizations/${org}/teams`, {name}); setName(''); setTeam(row.id)
    })}}>
      <Field label={t('teams.name')}><input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></Field>
      <button disabled={busy || !name.trim()}>{t('teams.create')}</button>
    </form>
    {!roster.data ? <Loading/> : <>
      <Field label={t('teams.team')}><select value={team} onChange={e=>setTeam(e.target.value)}>
        <option value="">—</option>{roster.data.teams.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}
      </select></Field>
      <h2>{t('teams.roster')}</h2>
      {!roster.data.members.length && <Empty/>}
      <ul>{roster.data.members.map(m=><li key={m.id} className="row spread"><bdi>{m.name}</bdi>
        {m.status==='pending' && m.role==='volunteer' && <button disabled={busy} onClick={()=>window.confirm(t('perm.confirm')) && void save(()=>api.post(`/organizations/${org}/members/${m.id}/approve`))}>{t('admin.approve')}</button>}
        {m.status==='pending' && m.role==='volunteer' && <button disabled={busy} onClick={()=>void save(async()=>{
          const r=await api.post<{token:string}>(`/organizations/${org}/members/${m.id}/invite`);setInvitation(r.token)
        })}>{t('join.invite')}</button>}
        {m.status==='approved' && m.user_id!==me.user_id && <MemberPermissions org={org} member={m} sites={roster.data?.warehouses??[]} onSaved={roster.reload}/>}
        {m.user_id!==me.user_id && m.role!=='coordinator' && m.status!=='revoked' && <button className="secondary" disabled={busy} onClick={()=>{
          if(window.confirm(t('perm.confirm'))) void save(()=>api.post(`/organizations/${org}/members/${m.id}/revoke`))
        }}>{t('perm.revoke')}</button>}
        {current && m.status==='approved' && (current.members.includes(m.id) ? <span>{t('teams.inTeam')}</span> :
          <button disabled={busy} onClick={()=>void save(()=>request('PUT',`/teams/${team}/members/${m.id}`))}>{t('teams.add')}</button>)}
      </li>)}</ul>
    </>}
  </section>
}

function OrganizationProfile({org}:{org:string}) {
  const {t,lang}=useI18n()
  const profile=useLoad(s=>api.get<{name:string;legal_name:string|null;contact:string|null;area_ids:string[];version:number}>(`/organizations/${org}/profile`,undefined,s),[org])
  const areas=useLoad(s=>api.get<Area[]>('/areas',undefined,s),[])
  const [busy,setBusy]=useState(false),[err,setErr]=useState<unknown>()
  const d=profile.data
  return <details><summary>{t('org.profile')}</summary><ErrorBox error={err||profile.error||areas.error} onRetry={profile.reload}/>
  {d && <form key={d.version} onSubmit={async e=>{
    e.preventDefault();const form=new FormData(e.currentTarget);setBusy(true);setErr(null)
    try {await api.patch(`/organizations/${org}/profile`,{expected_version:d.version,name:form.get('name'),legal_name:form.get('legal'),
      contact:form.get('contact'),area_ids:form.getAll('area')});profile.reload()} catch(error) {setErr(error)} finally {setBusy(false)}
  }}>
    <Field label={t('org.name')}><input name="name" defaultValue={d.name} required maxLength={120}/></Field>
    <Field label={t('org.legal')}><input name="legal" defaultValue={d.legal_name??''} maxLength={200}/></Field>
    <Field label={t('org.contact')}><input name="contact" defaultValue={d.contact??''} maxLength={160}/></Field>
    <fieldset><legend>{t('res.coverage')}</legend>{areas.data?.map(a=><label className="check" key={a.id}>
      <input type="checkbox" name="area" value={a.id} defaultChecked={d.area_ids.includes(a.id)}/>{lang==='ar'?a.name_ar:a.name}</label>)}</fieldset>
    <button disabled={busy}>{t('common.save')}</button>
  </form>}</details>
}
