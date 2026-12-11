import { useState } from 'react'
import { api, ApiError } from '../api'
import { ErrorBox, Field, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Me, Org } from '../types'

export default function Login({ onLogin }: { onLogin: (me: Me) => void }) {
  const { t } = useI18n()
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [register,setRegister]=useState(false), [name,setName]=useState(''), [org,setOrg]=useState(''), [pending,setPending]=useState(false)
  const organizations=useLoad(s=>register?api.get<Org[]>('/organizations',undefined,s):Promise.resolve([]),[register])

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (register) {
        await api.post('/auth/signup',{login,password,display_name:name,org_id:org})
        setRegister(false); setPending(true); setPassword('')
      } else onLogin(await api.post<Me>('/auth/login', { login, password }))
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card narrow">
      <h1>{t(register?'join.title':'login.title')}</h1>
      {pending && <p role="status">{t('join.pending')}</p>}
      <form onSubmit={submit}>
        {register && <><Field label={t('join.name')}><input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></Field>
          <Field label={t('admin.orgs')}><select required value={org} onChange={e=>setOrg(e.target.value)}><option value="">—</option>
          {organizations.data?.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select></Field></>}
        <Field label={t('login.login')}>
          <input dir="ltr" autoComplete="username" value={login} onChange={(e) => setLogin(e.target.value)} required />
        </Field>
        <Field label={t('login.password')}>
          <input dir="ltr" type="password" minLength={register?10:undefined} autoComplete={register?"new-password":"current-password"} value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <button type="submit" disabled={busy}>
          {t(register?'join.title':'login.submit')}
        </button>
      </form>
      <button className="secondary" onClick={()=>{setRegister(!register); setPending(false);setError(null)}}>{t(register?'login.title':'join.title')}</button>
      <ErrorBox error={organizations.error} onRetry={organizations.reload}/>
      {error instanceof ApiError && error.code === 'invalid_credentials' ? (
        <p className="alert alert-error" role="alert">
          {t('login.failed')}
        </p>
      ) : (
        <ErrorBox error={error} />
      )}
    </section>
  )
}
