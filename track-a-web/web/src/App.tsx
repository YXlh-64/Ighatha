import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { api, ApiError, setCsrf } from './api'
import { Loading, Field, useLoad, ErrorBox, navigate, useHashRoute } from './components'
import { useI18n } from './i18n'
import Sidebar from './Sidebar'
import AssistantPage, { AssistantLauncher } from './assistant/AssistantPage'
import { destination, type DonationDraft, type WorkflowDraft } from './assistant/types'
import Notifications from './pages/Notifications'
import Contributions, { AssociationApplication } from './pages/Contributions'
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
import type { Me, Org } from './types'

function PendingMembership({ onApproved }: { onApproved: (m: Me) => void }) {
  const { t } = useI18n()
  const [token, setToken] = useState(''),
    [busy, setBusy] = useState(false),
    [error, setError] = useState<unknown>()
  return (
    <div className="card narrow">
      <p>{t('join.pending')}</p>
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          setBusy(true)
          setError(null)
          try {
            await api.post('/invitations/accept', { token: token.trim() })
            onApproved(await api.get<Me>('/auth/me'))
          } catch (err) {
            setError(err)
          } finally {
            setBusy(false)
          }
        }}
      >
        <Field label={t('join.token')}>
          <input dir="ltr" value={token} onChange={(e) => setToken(e.target.value)} required />
        </Field>
        <button disabled={busy}>{t('join.accept')}</button>
      </form>
      <ErrorBox error={error} />
    </div>
  )
}

import { Bell, Building2, ChevronDown, ChevronsUpDown, LogOut, Menu, ShieldCheck } from 'lucide-react'
import { Footer, Home, Language, Logo, PublicHeader } from './pages/Public'

const Operations = lazy(() => import('./pages/Operations'))

const spaces = {
  coordinator: [
    '/operations',
    '/inbox',
    '/resources',
    '/families',
    '/teams',
    '/contributions',
    '/warehouse',
    '/coverage',
    '/personal',
  ],
  responder: ['/emergency'],
  field: ['/field', '/families'],
  warehouse: ['/warehouse', '/transfers', '/contributions'],
  admin: ['/admin', '/personal'],
  personal: ['/personal', '/tasks', '/association'],
}
type Space = keyof typeof spaces

const labels: Record<string, string> = {
  '/assistant': 'assistant.title',
  '/operations': 'space.map',
  '/inbox': 'nav.inbox',
  '/resources': 'nav.resources',
  '/families': 'family.title',
  '/teams': 'teams.title',
  '/contributions': 'con.title',
  '/warehouse': 'stock.manage',
  '/coverage': 'nav.coverage',
  '/emergency': 'space.interventions',
  '/tasks': 'nav.tasks',
  '/field': 'space.fieldTasks',
  '/transfers': 'tr.title',
  '/admin': 'nav.admin',
  '/personal': 'space.personal',
  '/association': 'org.register',
}

function workspaces(me: Me): Space[] {
  const available: Space[] = []
  if (me.coordinator_orgs.length) available.push('coordinator')
  if (me.responder_skills.length) available.push('responder')
  if (me.field_orgs.length) available.push('field')
  if (me.warehouse_ids.length) available.push('warehouse')
  if (me.roles.includes('admin')) available.push('admin')
  available.push('personal')
  return available
}

function paths(me: Me, space: Space) {
  const routes = spaces[space].filter(
    (p) => p !== '/tasks' || me.volunteer_id || me.volunteer_status === 'pending',
  )
  if (space === 'coordinator' && me.warehouse_ids.length) routes.push('/transfers')
  return routes
}

function Workspace({
  me,
  path,
  params,
  onUpdate,
  logout,
}: {
  me: Me
  path: string
  params: URLSearchParams
  onUpdate: (m: Me) => void
  logout: () => void
}) {
  const { t } = useI18n()
  const [handoff, setHandoff] = useState<{ draft: WorkflowDraft; scope: string } | null>(null)
  const [draft, setDraft] = useState<DonationDraft | null>(null)
  const options = workspaces(me)
  const [chosen, setChosen] = useState<Space>(() => sessionStorage.getItem('space') as Space)
  const [association, setAssociation] = useState(() => sessionStorage.getItem('association') ?? '')
  const [menu, setMenu] = useState(false)
  const assistantOrigin = useRef('')
  const assistantOpen = path === '/assistant'
  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])
  const current = options.includes(chosen) ? chosen : options[0]
  const match = options.find((k) => paths(me, k).includes(path))
  const incident = path.startsWith('/incidents/')
  const space =
    incident && me.coordinator_orgs.length
      ? 'coordinator'
      : paths(me, current).includes(path)
        ? current
        : (match ?? current)
  const scopes =
    space === 'coordinator'
      ? me.coordinator_orgs
      : space === 'field'
        ? me.field_orgs
        : space === 'warehouse'
          ? me.warehouse_orgs
          : (space === 'responder' || space === 'personal') && me.volunteer_org_id
            ? [me.volunteer_org_id]
            : []
  const org = scopes.length === 1 ? scopes[0] : scopes.includes(association) ? association : ''
  const orgName = (id: string) => orgs.data?.find((o) => o.id === id)?.name
  const personalChat = path === '/personal' || (assistantOpen && assistantOrigin.current.split('?')[0] === '#/personal')
  const chatSpace = personalChat ? 'personal' : space
  const chatOrg = chatSpace === space && scopes.length > 1 ? org : ''
  const scoped = {
    ...me,
    coordinator_orgs: space === 'coordinator' ? (org ? [org] : me.coordinator_orgs) : [],
    field_orgs: space === 'field' ? (org ? [org] : me.field_orgs) : [],
  }
  const grantKey = [
    chatSpace,
    personalChat ? me.volunteer_org_id ?? '' : org,
    me.volunteer_id,
    me.volunteer_status,
    me.field_orgs,
    me.coordinator_orgs,
    me.warehouse_ids,
    me.responder_skills,
  ].join('|')
  const work = handoff?.scope === grantKey ? handoff.draft : null
  const formDraft = work && destination(work.target)?.split('?')[0] === path ? work : null
  useEffect(() => {
    if (!formDraft) return
    return () => setHandoff((current) => (current?.draft.id === formDraft.id ? null : current))
  }, [formDraft, path])
  useEffect(() => {
    if (path === '/personal') return () => setDraft(null)
  }, [space, org, path])
  const stockAccess = org ? me.warehouse_orgs.includes(org) : me.warehouse_ids.length > 0
  const routes = paths(me, space).filter((route) => route !== '/transfers' || stockAccess)
  const home = routes[0]
  const personal = space === 'personal' || path === '/personal'
  useEffect(() => {
    sessionStorage.setItem('space', space)
    setChosen(space)
  }, [space])
  useEffect(() => setMenu(false), [path, params])
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 1021px)')
    const closeDrawer = () => {
      if (desktop.matches) setMenu(false)
    }
    desktop.addEventListener('change', closeDrawer)
    return () => desktop.removeEventListener('change', closeDrawer)
  }, [])

  function changeSpace(next: Space) {
    setDraft(null)
    setHandoff(null)
    setMenu(false)
    setAssociation('')
    sessionStorage.removeItem('association')
    assistantOrigin.current = ''
    setChosen(next)
    navigate(spaces[next][0])
  }

  const switcherOptions =
    space === 'admin' || space === 'coordinator' ? options.filter((key) => key !== 'personal') : options
  const switcher = switcherOptions.length > 1 && (
    <label className="workspace-switch">
      <span aria-hidden="true">
        <small>{t('rail.switch')}</small>
        <b>{t('space.' + space)}</b>
      </span>
      <ChevronsUpDown size={18} aria-hidden />
      <select aria-label={t('space.label')} value={space} onChange={(e) => changeSpace(e.target.value as Space)}>
        {switcherOptions.map((key) => (
          <option key={key} value={key}>
            {t('space.' + key)}
          </option>
        ))}
      </select>
    </label>
  )

  let page: JSX.Element
  if (assistantOpen)
    page = (
      <AssistantPage
        key={grantKey}
        workspace={chatSpace}
        org={chatOrg}
        backHref={assistantOrigin.current || '#' + home}
        onWorkflow={(next) => {
          const route = destination(next.target)
          if (!route) return
          setHandoff({ draft: next, scope: grantKey })
          const section = {
            profile: 'profile',
            availability: 'profile',
            assessment: 'assessment',
            report: 'mission-' + next.mission_id,
            transfer: 'proposal',
          }[next.kind]
          navigate(route.split('?')[0], { section })
        }}
        onReview={(next) => {
          setDraft(next)
          navigate('/personal?section=offer')
        }}
      />
    )
  else if (path === '/request') page = <RequestHelp />
  else if (path === '/notifications') page = <Notifications />
  else if (incident && (me.coordinator_orgs.length || me.volunteer_id))
    page = <IncidentDetail key={path} id={path.split('/')[2]} me={me} />
  else if (!routes.includes(path)) page = <Redirect to={home} />
  else if (path === '/operations')
    page = (
      <Suspense fallback={<Loading />}>
        <Operations org={org} me={me} />
      </Suspense>
    )
  else if (path === '/inbox') page = <Inbox params={params} org={org} />
  else if (path === '/resources') page = <Resources org={org} canManageStock={stockAccess} />
  else if (path === '/coverage') page = <Coverage me={scoped} />
  else if (path === '/teams') page = <Teams me={scoped} />
  else if (path === '/families')
    page = (
      <Households draft={formDraft} clearDraft={() => setHandoff(null)} me={scoped} />
    )
  else if (path === '/admin') page = <Admin userId={me.user_id} params={params} />
  else if (path === '/warehouse')
    page = <Warehouse key={params.get('site')} initialSite={params.get('site') ?? ''} me={scoped} org={org} />
  else if (path === '/transfers')
    page = (
      <Transfers
        draft={formDraft}
        clearDraft={() => setHandoff(null)}
        org={org}
        site={params.get('site') ?? ''}
      />
    )
  else if (path === '/tasks' || path === '/emergency' || path === '/field')
    page = (
      <MyTasks
        key={path + (formDraft?.id ?? '')}
        draft={formDraft}
        clearDraft={() => setHandoff(null)}
        view={path === '/field' ? 'field' : path === '/emergency' ? 'emergency' : 'personal'}
        pending={!me.volunteer_id || (path === '/field' && !!org && org !== me.volunteer_org_id)}
      />
    )
  else if (path === '/association') page = <AssociationApplication />
  else
    page = (
      <Contributions
        key={path + params.get('site') + params.get('queue') + params.get('record')}
        draft={personal ? draft : null}
        clearDraft={() => setDraft(null)}
        personal={personal}
        org={org}
        params={params}
        me={scoped}
        onUpdate={onUpdate}
      />
    )

  return (
    <>
      <header className="staff-header">
        <Logo />
        {scopes.length > 1 ? (
          <select
            className="association-filter"
            aria-label={t('space.org')}
            value={org}
            onChange={(e) => {
              setDraft(null)
              setAssociation(e.target.value)
              sessionStorage.setItem('association', e.target.value)
              if (incident || params.has('site')) navigate(home)
            }}
          >
            <option value="">{t('space.all')}</option>
            {scopes.map((id) => (
              <option key={id} value={id}>
                {orgName(id) ?? '…'}
              </option>
            ))}
          </select>
        ) : (
          org && (
            <span className="association-name">
              <Building2 size={16} aria-hidden />
              <bdi>{orgName(org)}</bdi>
            </span>
          )
        )}
        <Language />
        <a href="#/notifications" aria-label={t('notice.title')} title={t('notice.title')}>
          <Bell size={20} />
        </a>
        {space === 'admin' ? (
          <AdminProfileMenu me={me} logout={logout} />
        ) : space === 'coordinator' ? (
          <>
            <CoordinatorProfileBadge me={me} />
            <button className="logout" aria-label={t('nav.logout')} onClick={logout}>
              <LogOut size={18} />
              <span>{t('nav.logout')}</span>
            </button>
          </>
        ) : (
          <>
            <bdi className="user-name">{me.display_name}</bdi>
            <button className="logout" aria-label={t('nav.logout')} onClick={logout}>
              <LogOut size={18} />
              <span>{t('nav.logout')}</span>
            </button>
          </>
        )}
        <button
          className="toggle-nav"
          aria-expanded={menu}
          aria-label={t('nav.menu')}
          onClick={() => setMenu(!menu)}
        >
          <Menu />
        </button>
      </header>
      <div className={assistantOpen ? 'workspace chat-workspace' : 'workspace'}>
        <Sidebar
          space={space}
          switcher={switcher}
          path={path}
          routes={routes}
          params={params}
          open={menu}
          close={() => setMenu(false)}
        />
        <main
          id="main"
          tabIndex={-1}
          key={space + org}
          onChangeCapture={(e) => {
            if (!assistantOpen && e.target instanceof HTMLElement && !e.target.closest('dialog')) {
              const form = e.target.closest('form')
              if (form) form.dataset.edited = 'true'
            }
          }}
        >
          <ErrorBox error={orgs.error} onRetry={orgs.reload} />
          {!assistantOpen && personal && me.volunteer_status === 'pending' && (
            <PendingMembership onApproved={onUpdate} />
          )}
          {page}
          {!assistantOpen &&
            (routes.includes(path) || path === '/notifications' || incident || path === '/request') && (
              <AssistantLauncher
                key={grantKey}
                workspace={chatSpace}
                org={chatOrg}
                onOpen={() => {
                  assistantOrigin.current = window.location.hash
                }}
                restoreFocus={assistantOrigin.current === window.location.hash}
              />
            )}
        </main>
      </div>
    </>
  )
}

export default function App() {
  const { t } = useI18n()
  const [me, setMe] = useState<Me | null>(null)
  const [checked, setChecked] = useState(false)
  const [error, setError] = useState<unknown>()
  const [offline, setOffline] = useState(!navigator.onLine)
  const [path, params] = useHashRoute()
  const home = ['/', '/give', '/how', '/about'].includes(path)
  const association =
    path === '/association' || (['/login', '/register'].includes(path) && params.get('association') === '1')
  function update(m: Me) {
    setCsrf(m.csrf_token)
    setMe(m)
    setError(null)
  }
  useEffect(() => {
    const connection = () => setOffline(!navigator.onLine)
    const expire = () => {
      setCsrf('')
      setMe(null)
      navigate('/login')
    }
    window.addEventListener('online', connection)
    window.addEventListener('offline', connection)
    window.addEventListener('session-ended', expire)
    const controller = new AbortController()
    api
      .get<Me>('/auth/me', undefined, controller.signal)
      .then(update)
      .catch((e) => {
        if (!controller.signal.aborted && !(e instanceof ApiError && e.status === 401)) setError(e)
      })
      .finally(() => {
        if (!controller.signal.aborted) setChecked(true)
      })
    return () => {
      controller.abort()
      window.removeEventListener('online', connection)
      window.removeEventListener('offline', connection)
      window.removeEventListener('session-ended', expire)
    }
  }, [])
  // Grants may change during a shift. Re-check on return and while the tab is active.
  useEffect(() => {
    if (!me) return
    const controller = new AbortController()
    let pending = false
    async function recheck() {
      if (document.hidden || pending) return
      pending = true
      try {
        const next = await api.get<Me>('/auth/me', undefined, controller.signal)
        if (controller.signal.aborted) return
        if (next.user_id !== me?.user_id || next.csrf_token !== me.csrf_token) {
          window.location.reload()
        } else if (JSON.stringify(next) !== JSON.stringify(me)) update(next)
      } catch {
        // The API client handles expiration. A temporary outage should preserve drafts.
      } finally {
        pending = false
      }
    }
    const timer = window.setInterval(recheck, 60000)
    document.addEventListener('visibilitychange', recheck)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', recheck)
    }
  }, [me])
  useEffect(() => {
    if (!home && !me) window.scrollTo(0, 0)
  }, [path, home, me])
  useEffect(() => {
    document.title = t('app.name') + ' · ' + t(labels[path] ?? 'site.label')
  }, [path, t])

  function login(m: Me, join = false) {
    sessionStorage.removeItem('space')
    sessionStorage.removeItem('association')
    update(m)
    navigate(join ? '/association' : spaces[workspaces(m)[0]][0])
  }
  async function logout() {
    try {
      await api.post('/auth/logout')
      setCsrf('')
      setMe(null)
      sessionStorage.removeItem('space')
      sessionStorage.removeItem('association')
      navigate('/')
    } catch (err) {
      setError(err)
    }
  }

  let page: JSX.Element
  if (!checked) page = <Loading />
  else if (me)
    page = (
      <Workspace key={me.user_id} me={me} path={path} params={params} onUpdate={update} logout={logout} />
    )
  else
    page = (
      <>
        <PublicHeader path={path} association={association} />
        <main id="main" tabIndex={-1} className={home ? 'public-home' : 'public-page pattern'}>
          {home ? (
            <Home path={path} />
          ) : path === '/request' ? (
            <RequestHelp />
          ) : path === '/privacy' ? (
            <section className="card narrow">
              <h1>{t('site.privacy')}</h1>
              <p>{t('site.private')}</p>
            </section>
          ) : path === '/association' ? (
            <section className="card auth">
              <Building2 size={32} />
              <h1>{t('org.register')}</h1>
              <p>{t('site.apply')}</p>
              <div className="join-links">
                <a className="btn" href="#/login?association=1">
                  {t('nav.login')}
                </a>
                <a className="btn secondary" href="#/register?association=1">
                  {t('con.register')}
                </a>
              </div>
            </section>
          ) : path === '/login' || path === '/register' ? (
            <Login
              key={path + params.toString()}
              register={path === '/register'}
              association={association}
              initialMode={params.get('mode')}
              onLogin={login}
            />
          ) : (
            <Redirect
              to={
                Object.keys(labels).includes(path) ||
                path.startsWith('/incidents/') ||
                path === '/notifications'
                  ? '/login'
                  : '/'
              }
            />
          )}
        </main>
        <Footer />
      </>
    )
  return (
    <div className="app">
      <a
        className="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault()
          document.getElementById('main')?.focus()
        }}
      >
        {t('nav.skip')}
      </a>
      {offline && (
        <div className="alert alert-warn" role="status">
          {t('space.connect')}
        </div>
      )}
      <ErrorBox error={error} onRetry={() => window.location.reload()} />
      {page}
    </div>
  )
}

function AdminProfileMenu({ me, logout }: { me: Me; logout: () => void }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const initials = me.display_name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0])
    .join('')
    .toUpperCase()

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    const onClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null
      if (!target?.closest('.adm-profile')) setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('click', onClick)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('click', onClick)
    }
  }, [open])

  return (
    <div className="adm-profile">
      <button
        type="button"
        className="adm-profile-trigger"
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((v) => !v)}
      >
        <span className="adm-avatar" aria-hidden="true">
          {initials || 'A'}
        </span>
        <span className="adm-profile-meta">
          <bdi className="adm-profile-name">{me.display_name}</bdi>
          <small>{t('admin.role')}</small>
        </span>
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {open && (
        <div className="adm-profile-menu" role="menu">
          <div className="adm-profile-card">
            <div className="adm-cell-row">
              <ShieldCheck size={15} aria-hidden="true" />
              <strong>
                <bdi>{me.display_name}</bdi>
              </strong>
            </div>
            <span className="adm-muted-code">@{me.login}</span>
          </div>
          <a
            href="#/notifications"
            role="menuitem"
            className="adm-profile-item"
            onClick={() => setOpen(false)}
          >
            <Bell size={15} aria-hidden="true" />
            {t('notice.title')}
          </a>
          <button
            type="button"
            role="menuitem"
            className="adm-profile-item adm-profile-logout"
            onClick={() => {
              setOpen(false)
              logout()
            }}
          >
            <LogOut size={15} aria-hidden="true" />
            {t('nav.logout')}
          </button>
        </div>
      )}
    </div>
  )
}

function CoordinatorProfileBadge({ me }: { me: Me }) {
  const { t } = useI18n()
  const initials = me.display_name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0])
    .join('')
    .toUpperCase()
  return (
    <div className="crd-header-profile">
      <span className="adm-avatar" aria-hidden="true">
        {initials || 'C'}
      </span>
      <span className="adm-profile-meta">
        <bdi className="adm-profile-name">{me.display_name}</bdi>
        <small>{t('space.coordinator')}</small>
      </span>
    </div>
  )
}

function Redirect({ to }: { to: string }) {
  useEffect(() => navigate(to), [to])
  return null
}
