import { useState } from 'react'
import { request } from '../api'
import { ErrorBox } from '../components'
import { useI18n } from '../i18n'

export type Roster = {
  warehouses: { id: string; name: string }[]
  teams: { id: string; name: string; members: string[] }[]
  members: {
    id: string
    name: string
    role: string
    status: string
    user_id: string
    field_authorized: boolean
    responder_authorized: boolean
    warehouse_ids: string[]
  }[]
}

export function MemberPermissions({
  org,
  member,
  sites,
  onSaved,
}: {
  org: string
  member: Roster['members'][number]
  sites: Roster['warehouses']
  onSaved: () => void
}) {
  const { t } = useI18n()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [saved, setSaved] = useState(false)
  return (
    <details className="crd-perm-details">
      <summary>{t('perm.title')}</summary>
      <form
        className="crd-form-stack"
        style={{ marginTop: 8 }}
        onChange={() => setSaved(false)}
        onSubmit={async (e) => {
          e.preventDefault()
          if (!window.confirm(t('perm.confirm'))) return
          const f = new FormData(e.currentTarget)
          setError(null)
          setBusy(true)
          setSaved(false)
          try {
            await request('PUT', `/organizations/${org}/members/${member.id}/responsibilities`, {
              field_authorized: f.has('field'),
              responder_authorized: f.has('responder'),
              warehouse_ids: f.getAll('site'),
            })
            setSaved(true)
            onSaved()
          } catch (err) {
            setError(err)
          } finally {
            setBusy(false)
          }
        }}
      >
        <label className="check">
          <input type="checkbox" name="field" defaultChecked={member.field_authorized} />
          {t('perm.field')}
        </label>
        <label className="check">
          <input type="checkbox" name="responder" defaultChecked={member.responder_authorized} />
          {t('perm.responder')}
        </label>
        {sites.length > 0 && (
          <fieldset className="crd-area-checks">
            <legend>{t('stock.manage')}</legend>
            {sites.map((w) => (
              <label key={w.id} className="check">
                <input name="site" type="checkbox" value={w.id} defaultChecked={member.warehouse_ids.includes(w.id)} />
                {w.name}
              </label>
            ))}
          </fieldset>
        )}
        <div className="row">
          <button type="submit" className="adm-btn adm-btn-primary adm-btn-sm" disabled={busy}>
            {t('common.save')}
          </button>
          {saved && (
            <span role="status" className="small muted">
              {t('common.saved')}
            </span>
          )}
        </div>
        <ErrorBox error={error} />
      </form>
    </details>
  )
}
