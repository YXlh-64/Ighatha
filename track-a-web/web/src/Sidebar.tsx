import { useEffect, useReducer, useRef, type ReactNode } from 'react'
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
  Landmark,
  ListChecks,
  MapPinned,
  PackageOpen,
  ShieldCheck,
  Siren,
  Truck,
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
        ['/operations', 'map.title', MapPinned],
        ['/inbox', 'nav.inbox', Inbox],
        ['/families', 'family.title', House],
      ],
    ],
    [
      'network',
      [
        ['/teams', 'teams.title', Users],
        ['/resources', 'nav.resources', Boxes],
      ],
    ],
    [
      'supplies',
      [
        ['/contributions', 'con.title', HandHeart],
        ['/warehouse', 'stock.manage', Warehouse],
        ['/transfers', 'tr.title', Truck],
      ],
    ],
    ['insight', [['/coverage', 'nav.coverage', ChartColumn]]],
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
        ['/admin', 'nav.admin', Landmark],
        ['/admin?section=applications', 'space.group', Building2],
        ['/admin?section=accounts', 'admin.accounts', Users],
        ['/admin?section=permissions', 'perm.title', ShieldCheck],
        ['/admin?section=audit', 'admin.audit', History],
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

  const active =
    [...groups[space], account]
      .flatMap(([, links]) => links)
      .find(([href]) => {
        const [base, query] = href.split('?')
        return current === base && query && [...new URLSearchParams(query)].every(([k, v]) => params.get(k) === v)
      })?.[0] ?? current
  const content = (
    <nav className="staff-nav" aria-label={t('nav.menu')}>
      {[...groups[space], account].map(([title, links]) => {
        const visible = links.filter(([href]) => title === 'account' || routes.includes(href.split('?')[0]))
        if (!visible.length) return null
        return (
          <div key={title}>
            <strong>{t('rail.' + title)}</strong>
            {visible.map(([href, label, Icon]) => (
              <a
                key={href}
                href={'#' + href}
                onClick={() => {
                  close()
                  if (window.location.hash === '#' + href) revisit()
                }}
                aria-current={active === href ? 'page' : undefined}
              >
                <Icon size={19} aria-hidden />
                {t(label)}
              </a>
            ))}
          </div>
        )
      })}
    </nav>
  )
  return (
    <>
      <aside className="sidebar">
        {content}
        {switcher && <div className="sidebar-footer">{switcher}</div>}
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
          {open && content}
        </div>
      </dialog>
    </>
  )
}
