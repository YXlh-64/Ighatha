import { useState } from 'react'
import { Building2, Users } from 'lucide-react'
import { api, request } from '../api'
import { Empty, ErrorBox, Field, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'
import type { Area, Me, Org } from '../types'
import { MemberPermissions, type Roster } from './MemberPermissions'
import { StatusBadge } from './admin/AdminUi'

export default function Teams({ me }: { me: Me }) {
  const { t } = useI18n()
  const [tab, setTab] = useState<'roster' | 'profile'>('roster')
  const [org, setOrg] = useState(me.coordinator_orgs[0])
  const [name, setName] = useState('')
  const [invitation, setInvitation] = useState('')
  const [team, setTeam] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>()
  const orgs = useLoad((s) => api.get<Org[]>('/organizations', undefined, s), [])
  const offers = useLoad(
    (s) => api.get<{ id: string; reference: string; target_org: string }[]>('/handoffs', undefined, s),
    [],
    10000,
  )
  const roster = useLoad((s) => api.get<Roster>(`/organizations/${org}/roster`, undefined, s), [org])

  async function save(fn: () => Promise<unknown>) {
    setBusy(true)
    setErr(null)
    try {
      await fn()
      roster.reload()
    } catch (e) {
      setErr(e)
    } finally {
      setBusy(false)
    }
  }

  const current = roster.data?.teams.find((row) => row.id === team)
  const incomingOffers = offers.data?.filter((h) => me.coordinator_orgs.includes(h.target_org)) ?? []

  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('teams.title')}</h1>
        </div>
        {me.coordinator_orgs.length > 1 && (
          <div className="adm-page-actions">
            <Field label={t('admin.orgs')}>
              <select
                value={org}
                onChange={(e) => {
                  setOrg(e.target.value)
                  setTeam('')
                  setInvitation('')
                }}
              >
                {orgs.data
                  ?.filter((o) => me.coordinator_orgs.includes(o.id))
                  .map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
              </select>
            </Field>
          </div>
        )}
      </header>

      <ErrorBox error={err || orgs.error || roster.error || offers.error} onRetry={roster.reload} />

      {incomingOffers.length > 0 && (
        <div className="adm-panel crd-handoff-banner">
          <div className="adm-panel-head">
            <h2>{t('handoff.incoming')}</h2>
            <StatusBadge tone="warn">{incomingOffers.length}</StatusBadge>
          </div>
          <ul className="crd-simple-list">
            {incomingOffers.map((h) => (
              <li key={h.id}>
                <strong>
                  <bdi>{h.reference}</bdi>
                </strong>
                <div className="crd-row-actions">
                  {(['accept', 'decline'] as const).map((action) => (
                    <button
                      type="button"
                      className={`adm-btn adm-btn-sm ${action === 'accept' ? 'adm-btn-primary' : 'adm-btn-danger-ghost'}`}
                      disabled={busy}
                      key={action}
                      onClick={() =>
                        window.confirm(t('space.confirm')) &&
                        void save(async () => {
                          await api.post(`/handoffs/${h.id}/${action}`)
                          offers.reload()
                        })
                      }
                    >
                      {t('tasks.' + action)}
                    </button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="crd-tabs" role="tablist" aria-label={t('teams.title')}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'roster'}
          className={`crd-tab ${tab === 'roster' ? 'is-active' : ''}`}
          onClick={() => setTab('roster')}
        >
          <Users size={15} aria-hidden="true" />
          <span>{t('teams.roster')}</span>
          {roster.data && <span className="crd-tab-badge">{roster.data.members.length}</span>}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'profile'}
          className={`crd-tab ${tab === 'profile' ? 'is-active' : ''}`}
          onClick={() => setTab('profile')}
        >
          <Building2 size={15} aria-hidden="true" />
          <span>{t('org.profile')}</span>
        </button>
      </div>

      {tab === 'roster' && (
        <div className="crd-stack" role="tabpanel">
          {invitation && (
            <p role="status" className="user-text adm-callout adm-callout-info">
              {t('join.token')} · <bdi>{invitation}</bdi>
            </p>
          )}

          <div className="adm-panel">
            <div className="crd-two-col">
              <form
                className="crd-create-team"
                style={{ marginBottom: 0 }}
                onSubmit={(e) => {
                  e.preventDefault()
                  void save(async () => {
                    const row = await api.post<{ id: string }>(`/organizations/${org}/teams`, { name })
                    setName('')
                    setTeam(row.id)
                  })
                }}
              >
                <Field label={t('teams.name')}>
                  <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
                </Field>
                <button type="submit" className="adm-btn adm-btn-primary" disabled={busy || !name.trim()}>
                  {t('teams.create')}
                </button>
              </form>

              {roster.data && (
                <Field label={t('teams.team')}>
                  <select value={team} onChange={(e) => setTeam(e.target.value)}>
                    <option value="">—</option>
                    {roster.data.teams.map((row) => (
                      <option key={row.id} value={row.id}>
                        {row.name}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
            </div>
          </div>

          {!roster.data ? (
            <Loading />
          ) : (
            <div className="adm-panel adm-panel-table">
              <div className="adm-panel-head crd-panel-pad">
                <h2>{t('teams.roster')}</h2>
                <StatusBadge tone="neutral">{roster.data.members.length}</StatusBadge>
              </div>
              {!roster.data.members.length ? (
                <div className="crd-panel-pad">
                  <Empty />
                </div>
              ) : (
                <ul className="crd-roster-list">
                  {roster.data.members.map((m) => (
                    <li key={m.id} className="crd-roster-row">
                      <div className="crd-roster-info">
                        <strong>
                          <bdi>{m.name}</bdi>
                        </strong>
                        <div className="crd-roster-badges">
                          <StatusBadge
                            tone={m.status === 'approved' ? 'ok' : m.status === 'pending' ? 'warn' : 'danger'}
                          >
                            {t(`admin.status.${m.status}`, m.status)}
                          </StatusBadge>
                          <span className="crd-source-pill">{t(`admin.role.${m.role}`, m.role)}</span>
                        </div>
                      </div>
                      <div className="crd-roster-actions">
                        {m.status === 'pending' && m.role === 'volunteer' && (
                          <button
                            type="button"
                            className="adm-btn adm-btn-primary adm-btn-sm"
                            disabled={busy}
                            onClick={() =>
                              window.confirm(t('perm.confirm')) &&
                              void save(() => api.post(`/organizations/${org}/members/${m.id}/approve`))
                            }
                          >
                            {t('admin.approve')}
                          </button>
                        )}
                        {m.status === 'pending' && m.role === 'volunteer' && (
                          <button
                            type="button"
                            className="adm-btn adm-btn-secondary adm-btn-sm"
                            disabled={busy}
                            onClick={() =>
                              void save(async () => {
                                const r = await api.post<{ token: string }>(
                                  `/organizations/${org}/members/${m.id}/invite`,
                                )
                                setInvitation(r.token)
                              })
                            }
                          >
                            {t('join.invite')}
                          </button>
                        )}
                        {m.status === 'approved' && m.user_id !== me.user_id && (
                          <MemberPermissions
                            org={org}
                            member={m}
                            sites={roster.data?.warehouses ?? []}
                            onSaved={roster.reload}
                          />
                        )}
                        {m.user_id !== me.user_id && m.role !== 'coordinator' && m.status !== 'revoked' && (
                          <button
                            type="button"
                            className="adm-btn adm-btn-danger-ghost adm-btn-sm"
                            disabled={busy}
                            onClick={() => {
                              if (window.confirm(t('perm.confirm')))
                                void save(() => api.post(`/organizations/${org}/members/${m.id}/revoke`))
                            }}
                          >
                            {t('perm.revoke')}
                          </button>
                        )}
                        {current &&
                          m.status === 'approved' &&
                          (current.members.includes(m.id) ? (
                            <span className="crd-source-pill">{t('teams.inTeam')}</span>
                          ) : (
                            <button
                              type="button"
                              className="adm-btn adm-btn-secondary adm-btn-sm"
                              disabled={busy}
                              onClick={() => void save(() => request('PUT', `/teams/${team}/members/${m.id}`))}
                            >
                              {t('teams.add')}
                            </button>
                          ))}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}

      {tab === 'profile' && (
        <div className="adm-panel" role="tabpanel">
          <OrganizationProfile key={org} org={org} />
        </div>
      )}
    </section>
  )
}

function OrganizationProfile({ org }: { org: string }) {
  const { t, lang } = useI18n()
  const profile = useLoad(
    (s) =>
      api.get<{ name: string; legal_name: string | null; contact: string | null; area_ids: string[]; version: number }>(
        `/organizations/${org}/profile`,
        undefined,
        s,
      ),
    [org],
  )
  const areas = useLoad((s) => api.get<Area[]>('/areas', undefined, s), [])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>()
  const d = profile.data
  return (
    <div>
      <h2 style={{ marginTop: 0 }}>{t('org.profile')}</h2>
      <ErrorBox error={err || profile.error || areas.error} onRetry={profile.reload} />
      {!d && profile.loading && <Loading />}
      {d && (
        <form
          key={d.version}
          className="crd-form-stack"
          onSubmit={async (e) => {
            e.preventDefault()
            const form = new FormData(e.currentTarget)
            setBusy(true)
            setErr(null)
            try {
              await api.patch(`/organizations/${org}/profile`, {
                expected_version: d.version,
                name: form.get('name'),
                legal_name: form.get('legal'),
                contact: form.get('contact'),
                area_ids: form.getAll('area'),
              })
              profile.reload()
            } catch (error) {
              setErr(error)
            } finally {
              setBusy(false)
            }
          }}
        >
          <Field label={t('org.name')}>
            <input name="name" defaultValue={d.name} required maxLength={120} />
          </Field>
          <div className="grid2">
            <Field label={t('org.legal')}>
              <input name="legal" defaultValue={d.legal_name ?? ''} maxLength={200} />
            </Field>
            <Field label={t('org.contact')}>
              <input name="contact" defaultValue={d.contact ?? ''} maxLength={160} />
            </Field>
          </div>
          <fieldset className="crd-area-checks">
            <legend>{t('res.coverage')}</legend>
            <div className="crd-check-grid">
              {areas.data?.map((a) => (
                <label className="check" key={a.id}>
                  <input type="checkbox" name="area" value={a.id} defaultChecked={d.area_ids.includes(a.id)} />
                  {lang === 'ar' ? a.name_ar : a.name}
                </label>
              ))}
            </div>
          </fieldset>
          <button type="submit" className="adm-btn adm-btn-primary" disabled={busy}>
            {t('common.save')}
          </button>
        </form>
      )}
    </div>
  )
}
