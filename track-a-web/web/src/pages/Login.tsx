import { useState } from 'react'
import { api, ApiError } from '../api'
import { ErrorBox, Field } from '../components'
import { useI18n } from '../i18n'
import type { Me } from '../types'

export default function Login({ onLogin }: { onLogin: (me: Me) => void }) {
  const { t } = useI18n()
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onLogin(await api.post<Me>('/auth/login', { login, password }))
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card narrow">
      <h1>{t('login.title')}</h1>
      <form onSubmit={submit}>
        <Field label={t('login.login')}>
          <input dir="ltr" autoComplete="username" value={login} onChange={(e) => setLogin(e.target.value)} required />
        </Field>
        <Field label={t('login.password')}>
          <input dir="ltr" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <button type="submit" disabled={busy}>
          {t('login.submit')}
        </button>
      </form>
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
