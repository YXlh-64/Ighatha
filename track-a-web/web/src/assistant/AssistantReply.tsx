import { Sparkles } from 'lucide-react'
import { Field } from '../components'
import { useI18n } from '../i18n'
import { targets, type DonationDraft, type Result, type WorkflowDraft } from './types'

const fieldLabels: Record<string, string> = {
  item_id: 'con.product',
  quantity: 'req.qty',
  condition: 'con.condition',
  method: 'con.handover',
  availability: 'con.when',
  location: 'con.location',
  batch: 'con.batch',
  expires_at: 'con.expiry',
  items: 'con.product',
  skill: 'res.skills',
  available: 'tasks.available',
  source: 'tr.from',
  destination: 'tr.to',
  mission_id: 'nav.tasks',
  area: 'req.area',
}

type Props = {
  result: Result
  editable: boolean
  disabled: boolean
  mission: string
  setMission: (id: string) => void
  onDraftChange: (draft: DonationDraft) => void
  onReview: (draft: DonationDraft) => void
  onWorkflow: (draft: WorkflowDraft) => void
  go: (target: string, id?: string | null) => void
}

export default function AssistantReply({
  result,
  editable,
  disabled,
  mission,
  setMission,
  onDraftChange,
  onReview,
  onWorkflow,
  go,
}: Props) {
  const { t, lang, fmtTime } = useI18n()
  const { draft } = result
  return (
    <div className="chat-reply">
      <span className="chat-avatar">
        <Sparkles size={17} aria-hidden />
      </span>
      <div className="chat-reply-body">
        {result.type !== 'answer' && <strong>{t('assistant.' + result.type)}</strong>}
        <p dir="auto">{result.message}</p>
        {result.as_of && (
          <small>
            {t('assistant.asOf')} <bdi>{fmtTime(result.as_of)}</bdi>
          </small>
        )}
        {result.count !== null && (
          <p>
            {t('assistant.matches')} <bdi>{result.count}</bdi>
          </p>
        )}
        {result.cards.map((c) => (
          <div className="assistant-record" key={c.evidence_id}>
            <bdi>{t(c.label, c.label)}</bdi> · <bdi>{t(c.value, c.value)}</bdi>
            {c.facts.map((f, i) => (
              <div key={i}>
                <bdi>{t(f.label, f.label)}</bdi> · <bdi>{f.value}</bdi>{' '}
                {f.unit && t('unit.' + f.unit, f.unit)}
              </div>
            ))}
            {c.record_id && c.target && (
              <button className="secondary" onClick={() => go(c.target!, c.record_id)}>
                {t('assistant.details')}
              </button>
            )}
          </div>
        ))}
        {draft && (
          <>
            <ul>
              {draft.items.map((l, i) => (
                <li key={i}>
                  <bdi>{l.evidence}</bdi>
                  {editable && l.candidates.length > 0 && (
                    <Field label={t('con.product')}>
                      <select
                        value={l.item_id ?? ''}
                        onChange={(e) =>
                          onDraftChange({
                            ...draft,
                            items: draft.items.map((row, j) =>
                              i === j ? { ...row, item_id: e.target.value || null } : row,
                            ),
                          })
                        }
                      >
                        <option value="">—</option>
                        {l.candidates.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                    </Field>
                  )}
                </li>
              ))}
            </ul>
            {draft.missing.length > 0 && (
              <p>
                {t('assistant.complete')}{' '}
                {draft.missing
                  .map((k) => {
                    const parts = k.split('.')
                    return (
                      (parts.length === 2 ? parts[0] + ' · ' : '') + t(fieldLabels[parts[parts.length - 1]])
                    )
                  })
                  .join(lang === 'en' ? ', ' : '، ')}
              </p>
            )}
            {editable && (
              <button disabled={disabled} onClick={() => onReview(draft)}>
                {t('assistant.review')}
              </button>
            )}
          </>
        )}
        {result.workflow && (
          <div className="assistant-workflow">
            <p dir="auto">{result.workflow.evidence}</p>
            {result.workflow.received && (
              <p>
                {t('assistant.received')} · <bdi>{result.workflow.received}</bdi>
              </p>
            )}
            {result.workflow.quantity != null && (
              <p>
                {t('req.qty')} · {result.workflow.quantity}
              </p>
            )}
            {result.workflow.skill && (
              <p>
                {t('res.skills')} · {t('skill.' + result.workflow.skill)}
              </p>
            )}
            {editable && result.workflow.kind === 'report' && (
              <Field label={t('nav.tasks')}>
                <select value={mission} onChange={(e) => setMission(e.target.value)}>
                  <option value="">—</option>
                  {result.workflow.missions.map((m) => (
                    <option value={m.id} key={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {result.workflow.missing.length > 0 && (
              <p>
                {t('assistant.complete')}{' '}
                {result.workflow.missing.map((k) => t(fieldLabels[k])).join(lang === 'en' ? ', ' : '، ')}
              </p>
            )}
            {editable && (
              <button
                disabled={disabled || (result.workflow.kind === 'report' && !mission)}
                onClick={() => onWorkflow(result.workflow!)}
              >
                {t('assistant.reviewForm')}
              </button>
            )}
          </div>
        )}
        {!draft &&
          !result.workflow &&
          result.actions.map(
            (a) =>
              targets[a] && (
                <button className="secondary" key={a} onClick={() => go(a)}>
                  {t(targets[a][1])}
                </button>
              ),
          )}
      </div>
    </div>
  )
}
