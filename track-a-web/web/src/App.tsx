import { useEffect, useState } from 'react'
import { api, ApiError, setCsrf } from './api'
import { Loading, Field, ErrorBox, navigate, useHashRoute } from './components'
import { useI18n } from './i18n'
import Households from './pages/Households'
import Warehouse from './pages/Warehouse'
import Transfers from './pages/Transfers'
import Teams from './pages/Teams'
import Admin from './pages/Admin'
import Coverage from './pages/Coverage'
import IncidentDetail from './pages/IncidentDetail'
import Inbox from './pages/Inbox'
import Login from './pages/Login'
import MyTasks from './pages/MyTasks'
import RequestHelp from './pages/RequestHelp'
import Resources from './pages/Resources'
import type { Me } from './types'

function homeFor(me: Me | null): string {
  if (!me) return '/request'
  if (me.roles.includes('coordinator')) return '/inbox'
  if (me.roles.includes('volunteer')) return '/tasks'
  if (me.roles.includes('warehouse_manager')) return '/warehouse'
  if (me.roles.includes('admin')) return '/admin'
  return '/request'
}

function PendingMembership({onApproved}:{onApproved:(m:Me)=>void}) {
  const {t}=useI18n()
  const [token,setToken]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState<unknown>()
  return <div className="card narrow"><p>{t('join.pending')}</p><form onSubmit={async e=>{
    e.preventDefault();setBusy(true);setError(null)
    try {await api.post('/invitations/accept',{token:token.trim()});onApproved(await api.get<Me>('/auth/me'))}
    catch(err) {setError(err)} finally {setBusy(false)}
  }}><Field label={t('join.token')}><input dir="ltr" value={token} onChange={e=>setToken(e.target.value)} required/></Field>
    <button disabled={busy}>{t('join.accept')}</button></form><ErrorBox error={error}/></div>
}

export default function App() {
  const { t, lang, setLang } = useI18n()
  const [me, setMe] = useState<Me | null>(null)
  const [checked, setChecked] = useState(false)
  const [path, params] = useHashRoute()

  useEffect(() => {
    api
      .get<Me>('/auth/me')
      .then((m) => {
        setCsrf(m.csrf_token)
        setMe(m)
      })
      .catch((e) => {
        if (!(e instanceof ApiError && e.status === 401)) console.warn('session check failed')
      })
      .finally(() => setChecked(true))
  }, [])

  const onLogin = (m: Me) => {
    setCsrf(m.csrf_token)
    setMe(m)
    navigate(homeFor(m))
  }
  const logout = async () => {
    try {
      await api.post('/auth/logout')
    } finally {
      setCsrf('')
      setMe(null)
      navigate('/request')
    }
  }

  const roles = me?.roles ?? []
  const isCoord = roles.includes('coordinator')
  const isVol = roles.includes('volunteer')
  const isAdmin = roles.includes('admin')

  let page: JSX.Element
  if (!checked) page = <Loading />
  else if (path === '/' || path === '') page = me ? <Redirect to={homeFor(me)} /> : <RequestHelp />
  else if (path === '/request') page = <RequestHelp />
  else if (path === '/login') page = me ? <Redirect to={homeFor(me)} /> : <Login onLogin={onLogin} />
  else if (!me) page = <Login onLogin={onLogin} />
  else if (path === '/inbox' && isCoord) page = <Inbox params={params} />
  else if (path.startsWith('/incidents/') && (isCoord || isVol)) page = <IncidentDetail key={path} id={path.split('/')[2]} me={me} />
  else if (path === '/families' && isCoord) page = <Households me={me} />
  else if (path === '/warehouse' && (isCoord || roles.includes('warehouse_manager'))) page = <Warehouse />
  else if (path === '/transfers' && (isCoord || roles.includes('warehouse_manager'))) page = <Transfers />
  else if (path === '/teams' && isCoord) page = <Teams me={me} />
  else if (path === '/resources' && isCoord) page = <Resources />
  else if (path === '/coverage' && isCoord) page = <Coverage />
  else if (path === '/tasks' && isVol) page = <MyTasks />
  else if (path === '/admin' && isAdmin) page = <Admin />
  else page = <Redirect to={homeFor(me)} />

  const link = (to: string, label: string) => (
    <a href={`#${to}`} aria-current={path.startsWith(to) ? 'page' : undefined}>
      {label}
    </a>
  )

  return (
    <div className="app">
      <a className="skip" href="#main" onClick={(e) => (e.preventDefault(), document.getElementById('main')?.focus())}>
        {t('nav.skip')}
      </a>
      <header className="topbar">
        <a className="brand" href="#/">
          <span aria-hidden="true">✚</span> {t('app.name')}
        </a>
        <nav aria-label="main">
          {link('/request', t('nav.request'))}
          {isCoord && link('/inbox', t('nav.inbox'))}
          {isCoord && link('/resources', t('nav.resources'))}
          {isCoord && link('/families', t('family.title'))}
          {(isCoord || roles.includes('warehouse_manager')) && link('/warehouse', t('stock.manage'))}
          {(isCoord || roles.includes('warehouse_manager')) && link('/transfers', t('tr.title'))}
          {isCoord && link('/teams', t('teams.title'))}
          {isCoord && link('/coverage', t('nav.coverage'))}
          {isVol && link('/tasks', t('nav.tasks'))}
          {isAdmin && link('/admin', t('nav.admin'))}
        </nav>
        <div className="row">
          <button type="button" className="secondary small" onClick={() => setLang(lang === 'ar' ? 'en' : 'ar')} lang={lang === 'ar' ? 'en' : 'ar'}>
            {t('lang.switch')}
          </button>
          {me ? (
            <>
              <span className="small">{me.display_name}</span>
              <button type="button" className="secondary small" onClick={logout}>
                {t('nav.logout')}
              </button>
            </>
          ) : (
            <a href="#/login" className="small">
              {t('nav.login')}
            </a>
          )}
        </div>
      </header>
      <div className="demo-banner">{t('app.demo')}</div>
      <main id="main" tabIndex={-1}>
        {me && !me.roles.length && <PendingMembership onApproved={onLogin}/>}
        {page}
      </main>
    </div>
  )
}

function Redirect({ to }: { to: string }) {
  useEffect(() => navigate(to), [to])
  return null
}
