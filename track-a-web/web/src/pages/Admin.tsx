import { useState } from 'react'
import { api } from '../api'
import { ErrorBox, Field, Id, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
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

export default function Admin() {
  const { t, fmtTime } = useI18n()
  const orgs = useLoad((s) => api.get<Org[]>('/admin/organizations', undefined, s), [])
  const accounts = useLoad((s) => api.get<Account[]>('/admin/accounts', undefined, s), [])
  const audit = useLoad((s) => api.get<Page<AuditRow>>('/admin/audit', { limit: 50 }, s), [])
  const [err, setErr] = useState<unknown>(null)
  const [name,setName]=useState(''), [reason,setReason]=useState('')
  const act = async (path: string, reload: () => void, data?: object) => {
    try {
      await api.post(path,data)
      setErr(null)
      reload()
    } catch (e) {
      setErr(e)
    }
  }

  return (
    <section>
      <h1>{t('admin.title')}</h1>
      <ErrorBox error={err} />
      <div className="cols">
        <div className="card">
          <h2>{t('admin.orgs')}</h2>
          <form onSubmit={e=>{e.preventDefault();void act('/organizations',()=>{orgs.reload();setName('')},{name})}}>
            <Field label={t('org.name')}><input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></Field>
            <button>{t('org.register')}</button></form>
          <Field label={t('org.why')}><input value={reason} onChange={e=>setReason(e.target.value)} maxLength={300}/></Field>
          {!orgs.data && <Loading />}
          <ul>
            {(orgs.data ?? []).map((o) => (
              <li key={o.id} className="row spread">
                <span>{o.name}</span>
                {o.approved ? (
                  <><span className="badge state-resolved">{t('admin.approved')}</span>
                  {!o.is_default_intake && <button className="danger" disabled={!reason.trim()} onClick={()=>{
                    if(window.confirm(t('org.confirm'))) void act(`/admin/organizations/${o.id}/suspend`,()=>{orgs.reload();setReason('')},{reason})
                  }}>{t('org.suspend')}</button>}</>
                ) : (
                  <button type="button" onClick={() => act(`/admin/organizations/${o.id}/approve`, orgs.reload)}>
                    {t('admin.approve')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
        <div className="card">
          <h2>{t('admin.accounts')}</h2>
          <ul>
            {(accounts.data ?? []).map((a) => (
              <li key={a.id}>
                <Id>{a.login}</Id> · {a.display_name} {a.is_admin && <span className="badge">admin</span>}
                <ul className="small">
                  {a.memberships.map((m) => (
                    <li key={m.id}>
                      {m.org} · {m.role} ·{' '}
                      {m.status === 'approved' ? (
                        t('admin.approved')
                      ) : (
                        <button type="button" className="link" onClick={() => act(`/admin/memberships/${m.id}/approve`, accounts.reload)}>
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
      <div className="card">
        <h2>{t('admin.audit')}</h2>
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
