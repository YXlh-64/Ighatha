import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  Building2,
  Check,
  Eye,
  Plus,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react'
import { api, request } from '../../api'
import { ErrorBox, Field, Id, Loading, useAreaName, useLoad } from '../../components'
import { useI18n } from '../../i18n'
import type { Area, Org } from '../../types'
import { MemberPermissions, type Roster } from '../MemberPermissions'
import {
  AdminDrawer,
  ConfirmDialog,
  EmptyState,
  PageHeader,
  StatusBadge,
  TableSkeleton,
} from './AdminUi'
import { orgStatus, type OrgProfile } from './types'

type OrgFilter = 'all' | 'pending' | 'approved' | 'suspended' | 'rejected'

type PendingAction =
  | { kind: 'approve'; org: Org }
  | { kind: 'reject'; org: Org }
  | { kind: 'suspend'; org: Org }

export default function AdminAssociations({
  userId,
  orgs,
  loading,
  initialFilter,
  onMutate,
}: {
  userId: string
  orgs: Org[]
  loading: boolean
  initialFilter?: string
  onMutate: (message: string) => void
}) {
  const { t } = useI18n()
  const areaName = useAreaName()
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const [filter, setFilter] = useState<OrgFilter>(() =>
    initialFilter === 'pending' ||
    initialFilter === 'approved' ||
    initialFilter === 'suspended' ||
    initialFilter === 'rejected'
      ? initialFilter
      : 'all',
  )
  const [search, setSearch] = useState('')
  const [profiles, setProfiles] = useState<Record<string, OrgProfile>>({})
  const [selectedOrg, setSelectedOrg] = useState<Org | null>(null)
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null)
  const [registerOpen, setRegisterOpen] = useState(false)
  const [newName, setNewName] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)

  useEffect(() => {
    if (
      initialFilter === 'pending' ||
      initialFilter === 'approved' ||
      initialFilter === 'suspended' ||
      initialFilter === 'rejected'
    ) {
      setFilter(initialFilter)
    }
  }, [initialFilter])

  // Enrich associations with contact & legal details using the existing admin-accessible profile endpoint.
  useEffect(() => {
    if (!orgs.length) return
    const controller = new AbortController()
    let active = true
    Promise.all(
      orgs.map((o) =>
        api
          .get<OrgProfile>(`/organizations/${o.id}/profile`, undefined, controller.signal)
          .then((p) => [o.id, p] as const)
          .catch(() => null),
      ),
    ).then((entries) => {
      if (!active || controller.signal.aborted) return
      const next: Record<string, OrgProfile> = {}
      for (const item of entries) if (item) next[item[0]] = item[1]
      setProfiles(next)
    })
    return () => {
      active = false
      controller.abort()
    }
  }, [orgs])

  const counts = useMemo(() => {
    const c = { all: orgs.length, pending: 0, approved: 0, suspended: 0, rejected: 0 }
    for (const o of orgs) c[orgStatus(o)] += 1
    return c
  }, [orgs])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return [...orgs]
      .filter((o) => {
        const st = orgStatus(o)
        if (filter !== 'all' && st !== filter) return false
        if (!q) return true
        const prof = profiles[o.id]
        const hay = `${o.name} ${prof?.legal_name ?? ''} ${prof?.contact ?? ''}`.toLowerCase()
        return hay.includes(q)
      })
      .sort((a, b) => {
        const rank = (o: Org) => (orgStatus(o) === 'pending' ? 0 : o.approved ? 1 : 2)
        return rank(a) - rank(b) || a.name.localeCompare(b.name)
      })
  }, [orgs, filter, search, profiles])

  async function runAction(reason: string) {
    if (!pendingAction) return
    setBusy(true)
    setErr(null)
    try {
      if (pendingAction.kind === 'approve') {
        await api.post(`/admin/organizations/${pendingAction.org.id}/approve`)
        onMutate(t('admin.org.approvedToast').replace('{name}', pendingAction.org.name))
      } else if (pendingAction.kind === 'reject') {
        await api.post(`/admin/organizations/${pendingAction.org.id}/reject`, { reason })
        onMutate(t('admin.org.rejectedToast').replace('{name}', pendingAction.org.name))
      } else if (pendingAction.kind === 'suspend') {
        await api.post(`/admin/organizations/${pendingAction.org.id}/suspend`, { reason })
        onMutate(t('admin.org.suspendedToast').replace('{name}', pendingAction.org.name))
      }
      setPendingAction(null)
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  async function registerAssociation(e: React.FormEvent) {
    e.preventDefault()
    if (!newName.trim()) return
    setBusy(true)
    setErr(null)
    try {
      await api.post('/organizations', { name: newName.trim() })
      const created = newName.trim()
      setNewName('')
      setRegisterOpen(false)
      onMutate(t('admin.org.createdToast').replace('{name}', created))
    } catch (error) {
      setErr(error)
    } finally {
      setBusy(false)
    }
  }

  const activeOrg = selectedOrg ? orgs.find((o) => o.id === selectedOrg.id) ?? selectedOrg : null

  return (
    <div className="adm-view">
      <PageHeader
        title={t('admin.org.title')}
        subtitle={t('admin.org.subtitle')}
        actions={
          <button type="button" className="adm-btn adm-btn-primary" onClick={() => setRegisterOpen(true)}>
            <Plus size={16} aria-hidden="true" />
            {t('org.register')}
          </button>
        }
      />

      <ErrorBox error={err} />

      <div className="adm-toolbar">
        <div className="adm-search">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            dir="auto"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('admin.org.searchPlaceholder')}
            aria-label={t('admin.org.searchPlaceholder')}
          />
        </div>
        <div className="adm-pills" role="tablist" aria-label={t('admin.ui.filterStatus')}>
          {(
            [
              ['all', t('inbox.filter.all'), counts.all],
              ['pending', t('admin.pending'), counts.pending],
              ['approved', t('admin.approved'), counts.approved],
              ['suspended', t('org.suspended'), counts.suspended],
              ['rejected', t('org.rejected'), counts.rejected],
            ] as const
          ).map(([key, label, count]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={filter === key}
              className={`adm-pill ${filter === key ? 'active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {label}
              <span className="adm-pill-count">{count}</span>
            </button>
          ))}
        </div>
      </div>

      <section className="adm-panel adm-panel-table">
        {loading && orgs.length === 0 ? (
          <TableSkeleton rows={5} cols={4} />
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={Building2}
            title={search || filter !== 'all' ? t('admin.ui.noMatches') : t('admin.org.emptyTitle')}
            description={search || filter !== 'all' ? t('admin.ui.adjustFilters') : t('admin.org.emptyDesc')}
            action={
              (search || filter !== 'all') && (
                <button
                  type="button"
                  className="adm-btn adm-btn-secondary"
                  onClick={() => {
                    setSearch('')
                    setFilter('all')
                  }}
                >
                  {t('admin.ui.clearFilters')}
                </button>
              )
            }
          />
        ) : (
          <div className="adm-table-wrap">
            <table className="adm-table">
              <thead>
                <tr>
                  <th>{t('org.name')}</th>
                  <th>{t('org.contact')}</th>
                  <th>{t('admin.ui.status')}</th>
                  <th className="adm-col-actions">{t('admin.ui.action')}</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((org) => {
                  const st = orgStatus(org)
                  const prof = profiles[org.id]
                  return (
                    <tr key={org.id}>
                      <td>
                        <div className="adm-cell-stack">
                          <div className="adm-cell-row">
                            <strong className="adm-cell-primary">
                              <bdi>{org.name}</bdi>
                            </strong>
                            {org.is_default_intake && (
                              <StatusBadge tone="info">{t('admin.org.defaultIntake')}</StatusBadge>
                            )}
                          </div>
                          {prof?.legal_name && (
                            <span className="adm-cell-sub">
                              <bdi>{prof.legal_name}</bdi>
                            </span>
                          )}
                        </div>
                      </td>
                      <td>
                        {prof?.contact ? (
                          <span className="adm-cell-text">
                            <bdi>{prof.contact}</bdi>
                          </span>
                        ) : (
                          <span className="adm-cell-muted">{t('admin.org.noContact')}</span>
                        )}
                      </td>
                      <td>
                        <StatusBadge
                          tone={st === 'approved' ? 'ok' : st === 'pending' ? 'warn' : 'danger'}
                        >
                          {t('org.' + st, st)}
                        </StatusBadge>
                      </td>
                      <td className="adm-col-actions">
                        <div className="adm-row-actions">
                          <button
                            type="button"
                            className="adm-btn adm-btn-sm adm-btn-ghost"
                            onClick={() => setSelectedOrg(org)}
                          >
                            <Eye size={14} aria-hidden="true" />
                            {t('admin.ui.details')}
                          </button>
                          {!org.approved && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-primary"
                              onClick={() => setPendingAction({ kind: 'approve', org })}
                            >
                              <Check size={14} aria-hidden="true" />
                              {t('admin.approve')}
                            </button>
                          )}
                          {st === 'pending' && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-danger-ghost"
                              onClick={() => setPendingAction({ kind: 'reject', org })}
                            >
                              {t('org.reject')}
                            </button>
                          )}
                          {org.approved && !org.is_default_intake && (
                            <button
                              type="button"
                              className="adm-btn adm-btn-sm adm-btn-danger-ghost"
                              onClick={() => setPendingAction({ kind: 'suspend', org })}
                            >
                              {t('org.suspend')}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <RegisterOrgDialog
        open={registerOpen}
        name={newName}
        busy={busy}
        onChange={setNewName}
        onSubmit={registerAssociation}
        onClose={() => !busy && setRegisterOpen(false)}
      />

      <ConfirmDialog
        open={pendingAction !== null}
        title={
          pendingAction?.kind === 'approve'
            ? t('org.approve')
            : pendingAction?.kind === 'reject'
              ? t('org.reject')
              : t('org.confirm')
        }
        description={
          pendingAction
            ? pendingAction.kind === 'approve'
              ? t('admin.org.confirmApproveDesc').replace('{name}', pendingAction.org.name)
              : pendingAction.kind === 'reject'
                ? t('admin.org.confirmRejectDesc').replace('{name}', pendingAction.org.name)
                : t('admin.org.confirmSuspendDesc').replace('{name}', pendingAction.org.name)
            : ''
        }
        warning={
          pendingAction?.kind === 'suspend' ? t('admin.org.suspendWarning') : undefined
        }
        confirmLabel={
          pendingAction?.kind === 'approve'
            ? t('admin.approve')
            : pendingAction?.kind === 'reject'
              ? t('org.reject')
              : t('org.suspend')
        }
        tone={pendingAction?.kind === 'approve' ? 'primary' : 'danger'}
        requireReason={pendingAction?.kind === 'reject' || pendingAction?.kind === 'suspend'}
        reasonLabel={t('org.why')}
        reasonPlaceholder={t('admin.org.reasonPlaceholder')}
        busy={busy}
        onConfirm={runAction}
        onClose={() => setPendingAction(null)}
      />

      <AssociationDetailDrawer
        org={activeOrg}
        userId={userId}
        areas={areas.data ?? []}
        areaName={areaName}
        onClose={() => setSelectedOrg(null)}
        onAction={(action) => setPendingAction(action)}
        onSaved={(updated) => {
          setProfiles((prev) => ({ ...prev, [updated.id]: updated }))
          onMutate(t('admin.org.profileSaved'))
        }}
      />
    </div>
  )
}

function RegisterOrgDialog({
  open,
  name,
  busy,
  onChange,
  onSubmit,
  onClose,
}: {
  open: boolean
  name: string
  busy: boolean
  onChange: (v: string) => void
  onSubmit: (e: React.FormEvent) => void
  onClose: () => void
}) {
  const { t } = useI18n()
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open) {
      if (!d.open) d.showModal()
    } else if (d.open) {
      d.close()
    }
  }, [open])

  if (!open) return <dialog ref={ref} className="adm-modal" />
  return (
    <dialog
      ref={ref}
      className="adm-modal"
      aria-labelledby="adm-reg-org-title"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <form className="adm-modal-panel" onSubmit={onSubmit}>
        <div className="adm-modal-head">
          <h2 id="adm-reg-org-title">{t('org.register')}</h2>
          <button type="button" className="adm-icon-btn" aria-label={t('admin.ui.close')} onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="adm-modal-body">
          <p>{t('admin.org.registerDesc')}</p>
          <Field label={t('org.name')}>
            <input
              required
              maxLength={120}
              value={name}
              onChange={(e) => onChange(e.target.value)}
              placeholder={t('admin.org.namePlaceholder')}
            />
          </Field>
        </div>
        <div className="adm-modal-foot">
          <button type="button" className="adm-btn adm-btn-ghost" disabled={busy} onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="adm-btn adm-btn-primary" disabled={busy || !name.trim()}>
            {busy ? t('common.loading') : t('org.register')}
          </button>
        </div>
      </form>
    </dialog>
  )
}

function AssociationDetailDrawer({
  org,
  userId,
  areas,
  areaName,
  onClose,
  onAction,
  onSaved,
}: {
  org: Org | null
  userId: string
  areas: Area[]
  areaName: (a: Area) => string
  onClose: () => void
  onAction: (action: PendingAction) => void
  onSaved: (profile: OrgProfile) => void
}) {
  const { t } = useI18n()
  const profile = useLoad(
    (s) => (org ? api.get<OrgProfile>(`/organizations/${org.id}/profile`, undefined, s) : Promise.resolve(null)),
    [org?.id],
  )
  const roster = useLoad(
    (s) => (org?.approved ? api.get<Roster>(`/organizations/${org.id}/roster`, undefined, s) : Promise.resolve(null)),
    [org?.id, org?.approved],
  )
  const [name, setName] = useState('')
  const [legalName, setLegalName] = useState('')
  const [contact, setContact] = useState('')
  const [selectedAreas, setSelectedAreas] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<unknown>(null)

  useEffect(() => {
    if (profile.data) {
      setName(profile.data.name)
      setLegalName(profile.data.legal_name ?? '')
      setContact(profile.data.contact ?? '')
      setSelectedAreas(profile.data.area_ids ?? [])
      setErr(null)
    }
  }, [profile.data])

  const st = org ? orgStatus(org) : 'pending'

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault()
    if (!org || !profile.data?.version) return
    setSaving(true)
    setErr(null)
    try {
      const res = await request<{ id: string; version: number }>('PATCH', `/organizations/${org.id}/profile`, {
        expected_version: profile.data.version,
        name: name.trim(),
        legal_name: legalName.trim() || null,
        contact: contact.trim() || null,
        area_ids: selectedAreas,
      })
      onSaved({
        id: org.id,
        name: name.trim(),
        legal_name: legalName.trim() || null,
        contact: contact.trim() || null,
        area_ids: selectedAreas,
        version: res.version,
      })
      profile.reload()
    } catch (error) {
      setErr(error)
    } finally {
      setSaving(false)
    }
  }

  return (
    <AdminDrawer
      open={org !== null}
      title={org?.name ?? ''}
      subtitle={
        org && (
          <div className="adm-cell-row">
            <StatusBadge tone={st === 'approved' ? 'ok' : st === 'pending' ? 'warn' : 'danger'}>
              {t('org.' + st, st)}
            </StatusBadge>
            {org.is_default_intake && <StatusBadge tone="info">{t('admin.org.defaultIntake')}</StatusBadge>}
            <span className="adm-muted-code">
              <Id>{org.id.slice(0, 8)}</Id>
            </span>
          </div>
        )
      }
      onClose={onClose}
    >
      {org && (
        <div className="adm-drawer-stack">
          {(st === 'suspended' || st === 'rejected') && (
            <div className="adm-callout adm-callout-warn">
              <AlertTriangle size={17} aria-hidden="true" />
              <span>
                {st === 'suspended' ? t('admin.org.suspendedNotice') : t('admin.org.rejectedNotice')}
              </span>
            </div>
          )}

          <div className="adm-drawer-actions">
            {!org.approved && (
              <button
                type="button"
                className="adm-btn adm-btn-primary"
                onClick={() => onAction({ kind: 'approve', org })}
              >
                <Check size={15} aria-hidden="true" />
                {t('admin.approve')}
              </button>
            )}
            {st === 'pending' && (
              <button
                type="button"
                className="adm-btn adm-btn-danger-ghost"
                onClick={() => onAction({ kind: 'reject', org })}
              >
                {t('org.reject')}
              </button>
            )}
            {org.approved && !org.is_default_intake && (
              <button
                type="button"
                className="adm-btn adm-btn-danger-ghost"
                onClick={() => onAction({ kind: 'suspend', org })}
              >
                {t('org.suspend')}
              </button>
            )}
          </div>

          <section className="adm-drawer-section">
            <h3>{t('org.profile')}</h3>
            <ErrorBox error={err || profile.error} onRetry={profile.reload} />
            {profile.loading && !profile.data ? (
              <Loading />
            ) : (
              profile.data && (
                <form className="adm-form" onSubmit={saveProfile}>
                  <Field label={t('org.name')}>
                    <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
                  </Field>
                  <Field label={t('org.legal')}>
                    <input maxLength={200} value={legalName} onChange={(e) => setLegalName(e.target.value)} />
                  </Field>
                  <Field label={t('org.contact')}>
                    <input maxLength={160} value={contact} onChange={(e) => setContact(e.target.value)} />
                  </Field>
                  {areas.length > 0 && (
                    <fieldset className="adm-fieldset">
                      <legend>{t('admin.org.serviceAreas')}</legend>
                      <div className="adm-check-grid">
                        {areas.map((a) => (
                          <label key={a.id} className="check">
                            <input
                              type="checkbox"
                              checked={selectedAreas.includes(a.id)}
                              onChange={(e) =>
                                setSelectedAreas((prev) =>
                                  e.target.checked ? [...prev, a.id] : prev.filter((id) => id !== a.id),
                                )
                              }
                            />
                            <span>{areaName(a)}</span>
                          </label>
                        ))}
                      </div>
                    </fieldset>
                  )}
                  <button type="submit" className="adm-btn adm-btn-primary" disabled={saving || !name.trim()}>
                    {saving ? t('common.loading') : t('common.save')}
                  </button>
                </form>
              )
            )}
          </section>

          {org.approved && (
            <section className="adm-drawer-section">
              <div className="adm-section-title">
                <ShieldCheck size={16} aria-hidden="true" />
                <h3>{t('perm.title')}</h3>
              </div>
              <p className="adm-panel-sub">{t('admin.org.permissionsSub')}</p>
              <ErrorBox error={roster.error} onRetry={roster.reload} />
              {roster.loading && !roster.data && <Loading />}
              {roster.data && (
                <ul className="adm-roster-list">
                  {roster.data.members
                    .filter((m) => m.status === 'approved' && m.user_id !== userId)
                    .map((m) => (
                      <li key={m.id} className="adm-roster-item">
                        <div className="adm-roster-head">
                          <strong>
                            <bdi>{m.name}</bdi>
                          </strong>
                          <span className="adm-cell-sub">{t('perm.' + m.role, m.role)}</span>
                        </div>
                        <MemberPermissions
                          org={org.id}
                          member={m}
                          sites={roster.data?.warehouses ?? []}
                          onSaved={roster.reload}
                        />
                      </li>
                    ))}
                  {roster.data.members.filter((m) => m.status === 'approved' && m.user_id !== userId).length === 0 && (
                    <li className="adm-cell-muted">{t('admin.org.noDelegableMembers')}</li>
                  )}
                </ul>
              )}
            </section>
          )}
        </div>
      )}
    </AdminDrawer>
  )
}
