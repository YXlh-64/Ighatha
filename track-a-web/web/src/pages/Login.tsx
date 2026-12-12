import { useState } from 'react'
import { ArrowRight, Building2, Eye, EyeOff } from 'lucide-react'
import { api, ApiError } from '../api'
import { ErrorBox, Field, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Me, Org } from '../types'

type Props = {
  onLogin: (me: Me, association?: boolean) => void
  register: boolean
  association: boolean
  initialMode: string | null
}

export default function Login({ onLogin, register, association, initialMode }: Props) {
  const { t } = useI18n()
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [name, setName] = useState('')
  const [org, setOrg] = useState('')
  const [pending, setPending] = useState(false)
  const [mode, setMode] = useState(initialMode === 'donate' || initialMode === 'volunteer' ? initialMode : 'both')
  const signup = register && !pending
  const volunteer = !association && mode !== 'donate'
  const organizations = useLoad(
    (s) => (signup && volunteer ? api.get<Org[]>('/organizations', undefined, s) : Promise.resolve([])),
    [signup, volunteer],
  )

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (signup) {
        await api.post('/auth/signup', { login, password, display_name: name, org_id: volunteer ? org : null })
        setPending(true)
        setVisible(false)
        setPassword('')
      } else onLogin(await api.post<Me>('/auth/login', { login, password }), association)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const destination = signup ? '/login' : '/register'
  if (pending)
    return (
      <section className="card auth">
        <h1>{t('auth.created')}</h1>
        <p role="status">{t(association ? 'auth.nextOrg' : volunteer ? 'join.pending' : 'con.accountReady')}</p>
        <a className="btn" href={association ? '#/login?association=1' : '#/login'}>
          {t('nav.login')}
        </a>
      </section>
    )
  return (
    <section className="card auth">
      {association && (
        <div className="association-intro">
          <Building2 />
          <h2>{t('org.register')}</h2>
          <p>{t('site.apply')}</p>
        </div>
      )}
      <h1>{t(signup ? 'con.register' : 'login.title')}</h1>
      {!signup && <p>{t('auth.one')}</p>}
      <form onSubmit={submit}>
        {signup && (
          <>
            {!association && (
              <Field label={t('con.mode')}>
                <select value={mode} onChange={(e) => setMode(e.target.value)}>
                  {['volunteer', 'donate', 'both'].map((k) => (
                    <option key={k} value={k}>
                      {t('con.' + k)}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {volunteer && (
              <Field label={t('admin.orgs')}>
                <select required value={org} onChange={(e) => setOrg(e.target.value)}>
                  <option value="">—</option>
                  {organizations.data
                    ?.filter((o) => o.approved)
                    .map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                </select>
              </Field>
            )}
            <Field label={t('join.name')}>
              <input
                required
                maxLength={120}
                autoComplete="name"
                dir="auto"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
          </>
        )}
        <Field label={t('login.login')} hint={signup && t('site.loginHint')}>
          <input
            dir="ltr"
            aria-label={t('login.login')}
            autoComplete="username"
            pattern={signup ? '[a-zA-Z0-9._\\-]{3,80}' : undefined}
            value={login}
            onChange={(e) => setLogin(e.target.value)}
            required
          />
        </Field>
        <div className="password">
          <Field label={t('login.password')} hint={signup && t('site.cred')}>
            <input
              dir="ltr"
              aria-label={t('login.password')}
              type={visible ? 'text' : 'password'}
              minLength={signup ? 10 : undefined}
              maxLength={200}
              autoComplete={signup ? 'new-password' : 'current-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </Field>
          <button
            type="button"
            aria-label={t('site.reveal')}
            aria-pressed={visible}
            onClick={() => setVisible(!visible)}
          >
            {visible ? <EyeOff size={19} /> : <Eye size={19} />}
          </button>
        </div>
        <ErrorBox error={organizations.error} onRetry={organizations.reload} />
        {error instanceof ApiError && error.code === 'invalid_credentials' ? (
          <p className="alert alert-error" role="alert">
            {t('login.failed')}
          </p>
        ) : (
          <ErrorBox error={error} />
        )}
        <button disabled={busy}>
          {t(busy ? 'common.loading' : signup ? 'con.register' : 'login.submit')}{' '}
          <ArrowRight className="forward" size={19} />
        </button>
      </form>
      <p>
        {t(signup ? 'site.return' : 'site.new')}{' '}
        <a href={'#' + destination + (association ? '?association=1' : '')}>
          {t(signup ? 'nav.login' : 'con.register')}
        </a>
      </p>
      {signup && !association && <a href="#/association">{t('org.register')}</a>}
    </section>
  )
}
