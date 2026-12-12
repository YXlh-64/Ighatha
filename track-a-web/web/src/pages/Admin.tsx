import { useState } from 'react'
import { api } from '../api'
import { ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import { MemberPermissions, type Roster } from './MemberPermissions'
import type { Org, Page } from '../types'

interface Account {
  id: string
  login: string
  display_name: string
  status: string
  is_admin: boolean
  memberships: { id: string; org: string; role: string; status: string }[]
}

interface AuditRow {
  at: string
  actor: string
  action: string
  object_type: string
  object_id: string | null
  version: number | null
  has_reason: boolean
}

export default function Admin({userId}:{userId:string}) {
  const { t, fmtTime } = useI18n()
  const orgs = useLoad((s) => api.get<Org[]>('/admin/organizations', undefined, s), [])
  const overview = useLoad(s=>api.get<Record<string,number>>('/admin/overview',undefined,s),[])
  const accounts = useLoad((s) => api.get<Account[]>('/admin/accounts', undefined, s), [])
  const audit = useLoad((s) => api.get<Page<AuditRow>>('/admin/audit', { limit: 50 }, s), [])
  const [err, setErr] = useState<unknown>(null)
  const [search,setSearch]=useState('')
  const [name,setName]=useState(''), [reason,setReason]=useState('')
  const act = async (path: string, reload: () => void, data?: object) => {
    try {
      await api.post(path,data)
      setErr(null)
      reload()
      overview.reload()
      audit.reload()
    } catch (e) {
      setErr(e)
    }
  }

  return (
    <section className="administration">
      <h1>{t('admin.title')}</h1>
      <ErrorBox error={err||orgs.error||accounts.error||overview.error||audit.error} />
      {overview.data && <div className="metrics admin-metrics">{Object.entries(overview.data).map(([k,v])=><span key={k}>{t('admin.'+k)} <b>{v}</b></span>)}</div>}
      <div className="cols">
        <div className="card">
          <h2 id="applications">{t('space.group')}</h2>
          {orgs.data && !orgs.data.some(o=>o.status==='pending') && <p className="muted">{t('space.noApplications')}</p>}
          <details><summary>{t('org.register')}</summary>
          <form onSubmit={e=>{e.preventDefault();void act('/organizations',()=>{orgs.reload();setName('')},{name})}}>
            <Field label={t('org.name')}><input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></Field>
            <button>{t('org.register')}</button></form></details>
          <Field label={t('org.why')}><input value={reason} onChange={e=>setReason(e.target.value)} maxLength={300}/></Field>
          {!orgs.data && <Loading />}
          <ul>
            {[...(orgs.data ?? [])].sort((a,b)=>Number(b.status==='pending')-Number(a.status==='pending')).map((o) => (
              <li key={o.id} className="row spread">
                <bdi>{o.name}</bdi>
                {!o.approved && <span className="badge">{t('org.'+o.status,t('admin.'+o.status,o.status))}</span>}
                {o.approved ? (
                  <><span className="badge state-resolved">{t('admin.approved')}</span>
                  {!o.is_default_intake && <button className="danger" disabled={!reason.trim()} onClick={()=>{
                    if(window.confirm(t('org.confirm'))) void act(`/admin/organizations/${o.id}/suspend`,()=>{orgs.reload();setReason('')},{reason})
                  }}>{t('org.suspend')}</button>}</>
                ) : (
                  <>{o.status==='pending' && <button className="danger" disabled={!reason.trim()} onClick={()=>{
                    if(window.confirm(t('perm.confirm'))) void act(`/admin/organizations/${o.id}/reject`,orgs.reload,{reason})
                  }}>{t('org.reject')}</button>}<button type="button" onClick={() => {if(window.confirm(t('org.approve')+' '+o.name)) void act(`/admin/organizations/${o.id}/approve`, orgs.reload)}}>
                    {t('admin.approve')}
                  </button></>
                )}
              </li>
            ))}
          </ul>
        </div>
        <div className="card">
          <h2 id="accounts">{t('admin.accounts')}</h2>
          <Field label={t('admin.find')}><input type="search" dir="auto" value={search} onChange={e=>setSearch(e.target.value)}/></Field>
          <ul>
            {(accounts.data ?? []).filter(a=>(a.display_name+' '+a.login).toLowerCase().includes(search.trim().toLowerCase())).map((a) => (
              <li key={a.id}>
                <Id>{a.login}</Id> · {a.display_name} {a.is_admin && <span className="badge">{t('admin.role')}</span>}
                {a.id!==userId && <AccountControls key={a.status+String(a.is_admin)} account={a} orgs={orgs.data??[]} reload={accounts.reload}/>}
                <ul className="small">
                  {a.memberships.map((m) => (
                    <li key={m.id}>
                      <bdi>{m.org}</bdi> · {t('perm.'+m.role,m.role)} ·{' '}
                      {m.status === 'approved' || m.status==='revoked' ? (
                        t('admin.'+m.status)
                      ) : (
                        <button type="button" className="link" onClick={() => {if(window.confirm(t('perm.confirm'))) void act(`/admin/memberships/${m.id}/approve`, accounts.reload)}}>
                          {t('admin.approve')}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <AdminDelegations userId={userId} orgs={orgs.data??[]}/>
      <div className="card">
        <h2 id="audit">{t('admin.audit')}</h2>
        <div className="table-wrap">
          <table className="compact">
            <tbody>
              {(audit.data?.items ?? []).map((r, i) => (
                <tr key={i}>
                  <td>
                    <Id>{fmtTime(r.at)}</Id>
                  </td>
                  <td>
                    <Id>{r.actor}</Id>
                  </td>
                  <td>
                    <Id>{r.action}</Id>
                  </td>
                  <td className="small muted">
                    <Id>
                      {r.object_type} {r.object_id?.slice(0, 8)} v{r.version ?? '-'}
                    </Id>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}

function AccountControls({account:a,orgs,reload}:{account:Account;orgs:Org[];reload:()=>void}) {
  const {t}=useI18n()
  const [err,setErr]=useState<unknown>(), [busy,setBusy]=useState(false)
  async function apply(path:string,data:object) {
    if(!window.confirm(t('perm.confirm'))) return
    setErr(null);setBusy(true)
    try {await api.post('/admin/accounts/'+a.id+'/'+path,data);reload()} catch(e){setErr(e)} finally {setBusy(false)}
  }
  return <details><summary>{t('perm.title')}</summary>
    <form onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget)
      void apply('access',{active:f.has('active'),administrator:f.has('administrator')})}}>
      <label className="check"><input type="checkbox" name="active" defaultChecked={a.status==='active'}/>{t('perm.active')}</label>
      <label className="check"><input type="checkbox" name="administrator" defaultChecked={a.is_admin}/>{t('nav.admin')}</label>
      <button disabled={busy}>{t('common.save')}</button></form>
    <form onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);void apply('membership',Object.fromEntries(f))}}>
      <Field label={t('admin.orgs')}><select name="org_id" required defaultValue=""><option value="">—</option>
        {orgs.filter(o=>o.approved).map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
      <Field label={t('perm.role')}><select name="role">{['volunteer','coordinator','warehouse_manager'].map(r=><option key={r} value={r}>{t('perm.'+r)}</option>)}</select></Field>
      <button disabled={busy}>{t('perm.assign')}</button></form><ErrorBox error={err}/></details>
}


function AdminDelegations({userId,orgs}:{userId:string;orgs:Org[]}) {
  const {t}=useI18n()
  const [org,setOrg]=useState('')
  const roster=useLoad(s=>org?api.get<Roster>(`/organizations/${org}/roster`,undefined,s):Promise.resolve(null),[org])
  return <details id="permissions" className="card"><summary>{t('perm.title')}</summary>
    <Field label={t('admin.orgs')}><select value={org} onChange={e=>setOrg(e.target.value)}>
      <option value="">—</option>{orgs.filter(o=>o.approved).map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field>
    <ErrorBox error={roster.error} onRetry={roster.reload}/>
    {org && roster.loading && <Loading/>}
    {roster.data && <ul>{roster.data.members.filter(m=>m.status==='approved' && m.user_id!==userId).map(m=>
      <li key={m.id}><bdi>{m.name}</bdi><MemberPermissions org={org} member={m} sites={roster.data?.warehouses??[]} onSaved={roster.reload}/></li>)}</ul>}
  </details>
}
