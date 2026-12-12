import { useEffect, useReducer, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  Archive,
  Bell,
  Boxes,
  Building2,
  ChartColumn,
  ClipboardList,
  FileCheck,
  HandHeart,
  History,
  House,
  Inbox,
  LayoutDashboard,
  ListChecks,
  MapPinned,
  PackageOpen,
  PanelLeftClose,
  PanelLeftOpen,
  Siren,
  Truck,
  UserCheck,
  UserRound,
  Users,
  Warehouse,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useI18n } from './i18n'

type Link = [string, string, LucideIcon]
type Group = [string, Link[]]
const groups: Record<string, Group[]> = {
  coordinator: [
    [
      'work',
      [
        ['/operations', 'space.map', MapPinned],
        ['/inbox', 'nav.inbox', Inbox],
        ['/families', 'family.title', House],
      ],
    ],
    [
      'network',
      [
        ['/resources', 'nav.resources', Boxes],
        ['/teams', 'teams.title', Users],
      ],
    ],
    [
      'supplies',
      [
        ['/contributions', 'con.incoming', PackageOpen],
        ['/warehouse', 'stock.manage', Warehouse],
        ['/transfers', 'tr.title', Truck],
      ],
    ],
    ['insight', [['/coverage', 'nav.coverage', ChartColumn]]],
    ['activity', [['/personal', 'space.personal', HandHeart]]],
  ],
  field: [
    [
      'work',
      [
        ['/field', 'space.fieldTasks', ClipboardList],
        ['/field?section=history', 'space.history', History],
      ],
    ],
    [
      'network',
      [
        ['/families', 'family.title', House],
        ['/families?new=1', 'family.create', Users],
        ['/families?assessment=1', 'field.title', FileCheck],
      ],
    ],
  ],
  responder: [
    [
      'work',
      [
        ['/emergency', 'space.interventions', Activity],
        ['/emergency?section=history', 'space.history', History],
      ],
    ],
  ],
  warehouse: [
    [
      'supplies',
      [
        ['/warehouse', 'stock.manage', Warehouse],
        ['/warehouse?section=alerts', 'space.alerts', Boxes],
        ['/warehouse?section=ledger', 'stock.ledger', Archive],
      ],
    ],
    [
      'work',
      [
        ['/contributions', 'con.incoming', PackageOpen],
        ['/contributions?queue=inspection', 'space.inspection', ListChecks],
        ['/transfers', 'tr.title', Truck],
      ],
    ],
  ],
  admin: [
    [
      'manage',
      [
        ['/admin', 'admin.nav.overview', LayoutDashboard],
        ['/admin?section=associations', 'admin.nav.associations', Building2],
        ['/admin?section=accounts', 'admin.nav.accounts', Users],
        ['/admin?section=memberships', 'admin.nav.memberships', UserCheck],
        ['/admin?section=audit', 'admin.nav.audit', History],
      ],
    ],
    [
      'activity',
      [
        ['/personal', 'space.personal', HandHeart],
      ],
    ],
  ],
  personal: [
    [
      'activity',
      [
        ['/personal', 'space.personal', HandHeart],
        ['/personal?section=offer', 'space.offer', PackageOpen],
        ['/personal?section=donations', 'con.history', History],
        ['/tasks', 'nav.tasks', ClipboardList],
        ['/tasks?section=profile', 'rail.profile', UserRound],
      ],
    ],
    ['network', [['/association', 'org.register', Building2]]],
  ],
}
const account: Group = [
  'account',
  [
    ['/notifications', 'notice.title', Bell],
    ['/request', 'nav.request', Siren],
  ],
]
type Props = {
  space: string
  switcher: ReactNode
  routes: string[]
  path: string
  params: URLSearchParams
  open: boolean
  close: () => void
}

export default function Sidebar({ space, switcher, routes, path, params, open, close }: Props) {
  const { t } = useI18n()
  const dialog = useRef<HTMLDialogElement>(null)
  const current = path.startsWith('/incidents/') ? '/inbox' : path
  const section = params.get('section')
  const [visit, revisit] = useReducer((previous: number) => previous + 1, 0)
  const [collapsed, setCollapsed] = useState(() => sessionStorage.getItem('admin-rail-collapsed') === '1')
  const isAdminSpace = space === 'admin'
  const isCoordSpace = space === 'coordinator'
  const isEnhancedRail = isAdminSpace || isCoordSpace
  const isCollapsed = isEnhancedRail && collapsed
  function toggleCollapse() {
    setCollapsed((prev) => {
      const next = !prev
      sessionStorage.setItem('admin-rail-collapsed', next ? '1' : '0')
      return next
    })
  }
  useEffect(() => {
    const panel = dialog.current!
    if (open) panel.showModal()
    else panel.close()
  }, [open])
  useEffect(() => {
    const target = section || (params.has('new') ? 'new-household' : params.has('assessment') ? 'assessment' : '')
    if (!target) {
      window.scrollTo(0, 0)
      return
    }
    const main = document.getElementById('main')!
    // The profile and stock sections arrive asynchronously after the route changes.
    const observer = new MutationObserver(jump)
    function jump() {
      const element = document.getElementById(target)
      if (!element || !main.contains(element)) return
      observer.disconnect()
      const details=element.closest("details")
      if (details) details.open = true
      element.scrollIntoView({ block: 'start' })
      element.tabIndex = -1
      element.focus({ preventScroll: true })
    }
    observer.observe(main, { childList: true, subtree: true })
    const frame = requestAnimationFrame(jump)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [params, path, section, space, visit])

  const accountGroup: Group = isAdminSpace || isCoordSpace
    ? ['account', account[1].filter(([href]) => href !== '/request')]
    : account
  const normalizedSection =
    isAdminSpace && (section === 'applications' || section === 'permissions') ? 'associations' : section
  const active =
    [...groups[space], accountGroup]
      .flatMap(([, links]) => links)
      .find(([href]) => {
        const [base, query] = href.split('?')
        if (current !== base || !query) return false
        return [...new URLSearchParams(query)].every(([k, v]) =>
          k === 'section' ? normalizedSection === v : params.get(k) === v,
        )
      })?.[0] ?? current
  const renderNav = (compact: boolean) => (
    <nav className="staff-nav" aria-label={t('nav.menu')}>
      {[...groups[space], accountGroup].map(([title, links]) => {
        const visible = links.filter(([href]) => title === 'account' || routes.includes(href.split('?')[0]))
        if (!visible.length) return null
        return (
          <div key={title}>
            {!compact && <strong>{t('rail.' + title)}</strong>}
            {visible.map(([href, label, Icon]) => (
              <a
                key={href}
                href={'#' + href}
                title={compact ? t(label) : undefined}
                onClick={() => {
                  close()
                  if (window.location.hash === '#' + href) revisit()
                }}
                aria-current={active === href ? 'page' : undefined}
              >
                <Icon size={19} aria-hidden />
                {!compact && <span>{t(label)}</span>}
              </a>
            ))}
          </div>
        )
      })}
    </nav>
  )
  return (
    <>
      <aside className={`sidebar ${isEnhancedRail ? 'sidebar-admin' : ''} ${isCollapsed ? 'is-collapsed' : ''}`}>
        {isEnhancedRail && (
          <div className="sidebar-admin-head">
            {!isCollapsed && <span className="sidebar-admin-badge">{t('space.' + space)}</span>}
            <button
              type="button"
              className="sidebar-collapse-btn"
              aria-label={isCollapsed ? t('admin.ui.expandNav') : t('admin.ui.collapseNav')}
              title={isCollapsed ? t('admin.ui.expandNav') : t('admin.ui.collapseNav')}
              onClick={toggleCollapse}
            >
              {isCollapsed ? <PanelLeftOpen size={17} className="forward" /> : <PanelLeftClose size={17} className="forward" />}
            </button>
          </div>
        )}
        {renderNav(isCollapsed)}
        {switcher && !isCollapsed && <div className="sidebar-footer">{switcher}</div>}
      </aside>
      <dialog
        ref={dialog}
        className="drawer"
        aria-label={t('nav.menu')}
        onCancel={close}
        onClick={(e) => {
          if (e.target === e.currentTarget) close()
        }}
      >
        <div>
          <div className="drawer-title">
            {(open && switcher) || <strong>{t('space.' + space)}</strong>}
            <button aria-label={t('rail.close')} onClick={close}>
              <X size={20} />
            </button>
          </div>
          {open && renderNav(false)}
        </div>
      </dialog>
    </>
  )
}
