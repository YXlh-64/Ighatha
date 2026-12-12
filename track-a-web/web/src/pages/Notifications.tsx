import { useState } from 'react'
import { api } from '../api'
import { Empty, ErrorBox, Loading, useLoad } from '../components'
import { useI18n } from '../i18n'

export default function Notifications() {
  const { t, fmtTime } = useI18n()
  const [offset, setOffset] = useState(0)
  const [error, setError] = useState<unknown>()
  const feed = useLoad(
    (s) =>
      api.get<{ items: { id: string; action: string; at: string; read_at: string | null }[]; more: boolean }>(
        '/notifications',
        { offset },
        s,
      ),
    [offset],
    15000,
  )
  return (
    <section className="crd-root">
      <header className="page-head crd-page-head">
        <div className="adm-page-head-text">
          <h1>{t('notice.title')}</h1>
        </div>
      </header>
      <ErrorBox error={error || feed.error} onRetry={feed.reload} />
      <div className="adm-panel adm-panel-table">
        {feed.loading && !feed.data && (
          <div className="crd-panel-pad">
            <Loading />
          </div>
        )}
        {feed.data?.items.length === 0 && (
          <div className="crd-panel-pad">
            <Empty />
          </div>
        )}
        {feed.data && feed.data.items.length > 0 && (
          <ul className="crd-notice-list">
            {feed.data.items.map((n) => (
              <li className={`crd-notice-row ${n.read_at ? 'is-read' : 'is-unread'}`} key={n.id}>
                <div className="crd-notice-body">
                  <span className={`crd-unread-dot ${!n.read_at ? 'is-active' : ''}`} aria-hidden="true" />
                  <span className="crd-notice-title">
                    {t(
                      'notice.' + n.action,
                      n.action.startsWith('donation.') ? t('con.' + n.action.slice(9).toUpperCase()) : n.action,
                    )}{' '}
                    · <span className="muted small">{fmtTime(n.at)}</span>
                  </span>
                </div>
                {n.read_at ? (
                  <span className="crd-source-pill">{t('notice.read')}</span>
                ) : (
                  <button
                    type="button"
                    className="adm-btn adm-btn-secondary adm-btn-sm"
                    onClick={async () => {
                      try {
                        await api.post('/notifications/' + n.id + '/acknowledge')
                        setError(null)
                        feed.reload()
                      } catch (e) {
                        setError(e)
                      }
                    }}
                  >
                    {t('notice.mark')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      {(offset > 0 || feed.data?.more) && (
        <div className="row crd-pager">
          <button
            type="button"
            className="adm-btn adm-btn-secondary adm-btn-sm"
            disabled={!offset}
            onClick={() => setOffset(offset - 25)}
          >
            {t('stock.prev')}
          </button>
          <button
            type="button"
            className="adm-btn adm-btn-secondary adm-btn-sm"
            disabled={!feed.data?.more}
            onClick={() => setOffset(offset + 25)}
          >
            {t('stock.next')}
          </button>
        </div>
      )}
    </section>
  )
}
