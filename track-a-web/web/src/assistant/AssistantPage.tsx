import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowUp, ArrowUpRight, MessageCircle, SquarePen, Sparkles, Square } from 'lucide-react'
import { api, ApiError, newId, request } from '../api'
import { ErrorBox, Loading, navigate, useLoad } from '../components'
import { useI18n, type Lang } from '../i18n'
import AssistantReply from './AssistantReply'
import { type WorkflowDraft, destination, type Capabilities, type DonationDraft, type Result } from './types'

type Props = {
  workspace: string
  org: string
  backHref: string
  onReview: (draft: DonationDraft) => void
  onWorkflow: (draft: WorkflowDraft) => void
}
type Input = { message?: string; quick_action?: string }
type Turn = { id: string; question: string; result?: Result }
function useCapabilities(workspace: string, org: string) {
  return useLoad(
    (signal) =>
      api.get<Capabilities>('/assistant/capabilities', { workspace, org_id: org }, signal),
    [workspace, org],
  )
}

export function AssistantLauncher({
  workspace,
  org,
  onOpen,
  restoreFocus,
}: {
  workspace: string
  org: string
  onOpen: () => void
  restoreFocus: boolean
}) {
  const { t } = useI18n()
  const caps = useCapabilities(workspace, org)
  const launcher = useRef<HTMLAnchorElement>(null)
  useEffect(() => {
    if (restoreFocus && caps.data?.enabled && document.activeElement === document.body)
      launcher.current?.focus({ preventScroll: true })
  }, [restoreFocus, caps.data?.enabled])
  if (!caps.data?.enabled) return null
  return (
    <a
      ref={launcher}
      className="assistant-launch"
      href="#/assistant"
      aria-label={t('assistant.title')}
      title={t('assistant.title')}
      onClick={(event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
        if (
          document.querySelector('main form[data-edited="true"]') &&
          !window.confirm(t('assistant.leaveForm'))
        ) {
          event.preventDefault()
          return
        }
        onOpen()
      }}
    >
      <MessageCircle size={25} aria-hidden />
    </a>
  )
}

export default function AssistantPage(props: Props) {
  useEffect(() => {
    // Some mobile keyboards shrink only the visual viewport.
    const viewport = window.visualViewport
    if (!viewport) return
    const fit = () => {
      if (viewport.scale === 1)
        document.documentElement.style.setProperty('--chat-viewport-height', viewport.height + 'px')
    }
    fit()
    viewport.addEventListener('resize', fit)
    return () => {
      viewport.removeEventListener('resize', fit)
      document.documentElement.style.removeProperty('--chat-viewport-height')
    }
  }, [])
  const { t } = useI18n()
  const caps = useCapabilities(props.workspace, props.org)
  if (caps.loading && !caps.data) return <Loading />
  if (caps.error || !caps.data?.enabled)
    return (
      <section className="chat-unavailable">
        <a href={props.backHref}>{t('assistant.back')}</a>
        <h1>{t('assistant.unavailable')}</h1>
        <ErrorBox error={caps.error} onRetry={caps.reload} />
      </section>
    )
  return <Conversation {...props} caps={caps.data} />
}

function Conversation({
  workspace,
  org,
  caps,
  onReview,
  onWorkflow,
  backHref,
}: Props & { caps: Capabilities }) {
  const { t, lang } = useI18n()
  const heading = useRef<HTMLHeadingElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const scrollArea = useRef<HTMLDivElement>(null)
  const latestTurn = useRef<HTMLElement>(null)
  const conversation = useRef<string | null>(null)
  const current = useRef<AbortController | null>(null)
  const retry = useRef<{ input: Input; id: string; language: Lang; question: string } | null>(null)
  const [message, setMessage] = useState(''),
    [busy, setBusy] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const latest = turns[turns.length - 1]
  const result = latest?.result
  const [mission, setMission] = useState('')
  const [error, setError] = useState<unknown>()
  const [online, setOnline] = useState(navigator.onLine)
  const [clearing, setClearing] = useState(false)
  const scope = { workspace, org_id: org || null }

  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    const connection = () => setOnline(navigator.onLine)
    window.addEventListener('online', connection)
    window.addEventListener('offline', connection)
    return () => {
      window.removeEventListener('online', connection)
      window.removeEventListener('offline', connection)
      current.current?.abort()
      if (conversation.current)
        void request('DELETE', '/assistant/conversations/' + conversation.current).catch(() => {})
    }
  }, [])

  useEffect(() => {
    if (!turns.length) return
    function discard() {
      const id = conversation.current
      conversation.current = null
      current.current?.abort()
      current.current = null
      setBusy(false)
      setMessage('')
      setTurns([])
      setMission('')
      setError(null)
      retry.current = null
      if (id) void request('DELETE', '/assistant/conversations/' + id).catch(() => {})
    }
    // Reopening a background tab must fetch live records and grants again.
    const hide = () => {
      if (document.hidden && turns.some((turn) => turn.result?.type === 'information')) discard()
    }
    const timer = window.setTimeout(discard, caps.idle_seconds * 1000)
    hide()
    document.addEventListener('visibilitychange', hide)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', hide)
    }
  }, [turns, caps.idle_seconds])

  useEffect(() => {
    const area = scrollArea.current
    const turn = latestTurn.current
    if (area && turn)
      area.scrollTop += turn.getBoundingClientRect().top - area.getBoundingClientRect().top - 16
  }, [latest?.id, result])

  async function reset() {
    current.current?.abort()
    current.current = null
    setBusy(false)
    setClearing(true)
    try {
      if (conversation.current) await request('DELETE', '/assistant/conversations/' + conversation.current)
      conversation.current = null
      setTurns([])
      setMission('')
      setMessage('')
      setError(null)
      retry.current = null
    } catch (e) {
      setError(e)
    } finally {
      setClearing(false)
      inputRef.current?.focus({ preventScroll: true })
    }
  }

  async function send(input: Input, language = lang) {
    if (current.current || clearing || !online) return
    const controller = new AbortController()
    current.current = controller
    const id =
      retry.current?.language === language && JSON.stringify(retry.current.input) === JSON.stringify(input)
        ? retry.current.id
        : newId()
    const question =
      (retry.current?.id === id && retry.current.question) ||
      input.message ||
      t('assistant.' + input.quick_action)
    setTurns((previous) => [...previous.filter((turn) => turn.id !== id).slice(-19), { id, question }])
    if (input.message) setMessage((typed) => (typed.trim() === input.message ? '' : typed))
    retry.current = { input, id, language, question }
    setBusy(true)
    setError(null)
    try {
      if (!conversation.current) {
        // Keep the ID even if cancel races the response, so server state can be cleared.
        const conv = await api.post<{ id: string }>('/assistant/conversations', scope)
        if (controller.signal.aborted) {
          await request('DELETE', '/assistant/conversations/' + conv.id)
          return
        }
        conversation.current = conv.id
      }
      const response = await api.post<Result>(
        '/assistant/chat',
        { ...scope, ...input, language, turn_id: id, conversation_id: conversation.current },
        { signal: controller.signal },
      )
      if (!controller.signal.aborted) {
        setTurns((previous) =>
          previous.map((turn) => (turn.id === id ? { ...turn, result: response } : turn)),
        )
        setMission(response.workflow?.mission_id ?? '')
        if (response.type !== 'unavailable') retry.current = null
      }
    } catch (e) {
      if (!controller.signal.aborted) {
        setError(e)
        if (e instanceof ApiError && (e.status === 403 || e.code === 'conversation_expired')) {
          conversation.current = null
          setTurns([])
          retry.current = null
        }
      }
    } finally {
      if (current.current === controller) {
        current.current = null
        setBusy(false)
      }
    }
  }

  async function review(draft: DonationDraft) {
    if (current.current || clearing) return
    const controller = new AbortController()
    current.current = controller
    setBusy(true)
    setError(null)
    try {
      const checked = await api.post<DonationDraft>(
        '/assistant/drafts/' + draft.id + '/validate',
        {
          ...scope,
          conversation_id: conversation.current,
          version: draft.version,
          items: draft.items.length
            ? draft.items.map(({ item_id, quantity, condition }) => ({ item_id, quantity, condition }))
            : undefined,
        },
        { signal: controller.signal },
      )
      if (!controller.signal.aborted) {
        onReview(checked)
      }
    } catch (e) {
      if (!controller.signal.aborted) setError(e)
    } finally {
      if (current.current === controller) {
        current.current = null
        setBusy(false)
      }
    }
  }

  async function openWorkflow(work: WorkflowDraft) {
    if (current.current || clearing) return
    const controller = new AbortController()
    current.current = controller
    setBusy(true)
    setError(null)
    try {
      const checked = await api.post<WorkflowDraft>(
        '/assistant/drafts/' + work.id + '/handoff',
        {
          ...scope,
          conversation_id: conversation.current,
          version: work.version,
          mission_id: mission || null,
        },
        { signal: controller.signal },
      )
      if (!controller.signal.aborted) {
        onWorkflow(checked)
      }
    } catch (e) {
      if (!controller.signal.aborted) setError(e)
    } finally {
      if (current.current === controller) {
        current.current = null
        setBusy(false)
      }
    }
  }

  function go(target: string, id?: string | null, site?: string) {
    const path = destination(target, id, site)
    if (path) navigate(path)
  }

  const suggestions = (
    <>
      <div className="assistant-actions">
        {caps.suggestions.map((s) => (
          <button
            className="secondary"
            key={s}
            disabled={busy || clearing || !online}
            onClick={() => void send({ quick_action: s })}
          >
            {t('assistant.' + s)} <ArrowUpRight size={16} className="forward" aria-hidden />
          </button>
        ))}
      </div>
    </>
  )
  return (
    <section className="chat-page" aria-labelledby="assistant-name">
      <header className="chat-toolbar">
        <a className="chat-back" href={backHref} aria-label={t('assistant.back')} title={t('assistant.back')}>
          <ArrowLeft size={20} className="forward" aria-hidden />
        </a>
        <h1 id="assistant-name" ref={heading} tabIndex={-1}>
          {t('assistant.title')}
        </h1>
        <button
          className="chat-new"
          type="button"
          onClick={() => void reset()}
          disabled={clearing || (!turns.length && !message && !error)}
        >
          <SquarePen size={17} aria-hidden />
          {t('assistant.clear')}
        </button>
      </header>
      <div className="chat-scroll" ref={scrollArea}>
        {!turns.length ? (
          <div className="chat-welcome">
            <div className="chat-welcome-icon">
              <Sparkles size={30} aria-hidden />
            </div>
            <h2>{t('assistant.welcome')}</h2>
            {suggestions}
          </div>
        ) : (
          <div className="chat-thread" role="log" aria-label={t('assistant.title')} aria-live="polite">
            {turns.map((turn) => {
              const result = turn.result
              const isLatest = turn.id === latest.id
              return (
                <article className="chat-turn" key={turn.id} ref={isLatest ? latestTurn : undefined}>
                  <div className="chat-question">
                    <p dir="auto">{turn.question}</p>
                  </div>
                  {result && (
                    <AssistantReply
                      result={result}
                      editable={isLatest}
                      disabled={busy || clearing || !online}
                      mission={mission}
                      setMission={setMission}
                      onDraftChange={(next) => {
                        setTurns((previous) =>
                          previous.map((entry) =>
                            entry.id === turn.id && entry.result
                              ? { ...entry, result: { ...entry.result, draft: next } }
                              : entry,
                          ),
                        )
                      }}
                      onReview={review}
                      onWorkflow={openWorkflow}
                      go={(target, id) => go(target, id, result.site_id ?? undefined)}
                    />
                  )}
                  {isLatest && busy && !result && (
                    <p className="chat-pending" role="status">
                      {t('assistant.thinking')}
                    </p>
                  )}
                </article>
              )
            })}
          </div>
        )}
        <div className="chat-feedback">
          <ErrorBox error={error} />
          {retry.current && (!!error || result?.type === 'unavailable') && (
            <button
              className="secondary"
              disabled={busy || clearing || !online}
              onClick={() => void send(retry.current!.input, retry.current!.language)}
            >
              {t('assistant.retry')}
            </button>
          )}
          {!!turns.length && (
            <details>
              <summary>{t('assistant.suggestions')}</summary>
              {suggestions}
            </details>
          )}
        </div>
      </div>
      <footer className="chat-footer">
        {!online && <p role="status">{t('common.offline')}</p>}
        <form
          className="chat-composer"
          onSubmit={(event) => {
            event.preventDefault()
            if (message.trim()) void send({ message: message.trim() })
          }}
        >
          <textarea
            ref={inputRef}
            dir={message ? 'auto' : lang === 'ar' ? 'rtl' : 'ltr'}
            rows={2}
            maxLength={4000}
            value={message}
            aria-label={t('assistant.message')}
            placeholder={t('assistant.message')}
            onChange={(event) => setMessage(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === 'Enter' &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing &&
                event.nativeEvent.keyCode !== 229
              ) {
                event.preventDefault()
                event.currentTarget.form?.requestSubmit()
              }
            }}
          />
          {busy ? (
            <button
              type="button"
              onClick={() => void reset()}
              aria-label={t('assistant.cancel')}
              title={t('assistant.cancel')}
            >
              <Square size={17} aria-hidden />
            </button>
          ) : (
            <button
              type="submit"
              disabled={clearing || !message.trim() || !online}
              aria-label={t('assistant.send')}
              title={t('assistant.send')}
            >
              <ArrowUp size={22} aria-hidden />
            </button>
          )}
        </form>
        <p className="chat-notice">
          {t('assistant.notice')} <a href="#/request">{t('assistant.help')}</a>
        </p>
      </footer>
    </section>
  )
}
