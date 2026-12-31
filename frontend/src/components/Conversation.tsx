import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowUp, Check, FileText, Image as ImageIcon, Pin, RotateCcw, Square, Workflow } from 'lucide-react'
import { api, demo, type Ask } from '../api'
import { isRecorded, recordedQuestions } from '../api/demo'
import { load, send, stop, useConversation } from '../state/conversations'
import type { Message, Thread } from '../types'
import Figures from './Figures'
import FlowDiagram from './FlowDiagram'
import Prose from './Prose'

export interface ConversationProps {
  thread: Thread
  placeholder: string
  /** Shown before the first question. */
  intro: ReactNode
  suggestions: string[]
  /** Explains why asking is not possible yet, for example while a paper is being read. */
  blocked?: string
  pinned(content: string): boolean
  pin(content: string): void
}

const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`

function Reply({ thread, message, question, live, ask, pinned, pin }: {
  thread: Thread
  message: Message
  question: string
  live: boolean
  ask(ask: Ask): void
  pinned: boolean
  pin(): void
}) {
  const { content, visual, sources, error, stats } = message
  const can = (next: Ask) => !live && (!demo || isRecorded(thread, next))
  const sketch: Ask = { question: `Draw a flowchart: ${question}`.slice(0, 2000), mode: 'diagram' }
  return (
    <article className="min-w-0">
      {live && !content && (
        <div role="status" className="space-y-2 text-dim">
          {message.status || 'Searching'}…
          <div className="h-1 w-24 overflow-hidden rounded bg-raised">
            <div className="sweep h-full w-1/3 bg-dim" />
          </div>
        </div>
      )}
      <Prose text={content} sources={sources} />
      {visual?.kind === 'figures' && (
        <Figures
          items={visual.items}
          explain={(figure) => {
            const next: Ask = { question: 'Explain this figure', mode: 'explain', figure: { paper_id: figure.paper_id, index: figure.index } }
            return can(next) ? () => ask(next) : undefined
          }}
        />
      )}
      {visual?.kind === 'diagram' && <FlowDiagram title={visual.title} links={visual.links} />}
      {visual?.kind === 'missing' && can(sketch) && (
        <button className="btn mt-4" onClick={() => ask(sketch)}>
          <Workflow size={16} /> Sketch it as a flowchart
        </button>
      )}
      {error && (
        <p role="alert" className="mt-2 flex flex-wrap items-center gap-4 text-bad">
          {error}
          <button className="text-btn" onClick={() => ask({ question })}>
            <RotateCcw size={16} /> Ask again
          </button>
        </p>
      )}
      {!live && !!content && (
        <footer className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-small text-faint">
          {!!sources?.length && (
            <details className="basis-full">
              <summary className="w-fit cursor-pointer hover:text-ink">
                {sources.length} {sources.length === 1 ? 'source' : 'sources'}
              </summary>
              <ul className="mt-2 space-y-2">
                {sources.map((source) => (
                  <li key={source.paper_id + source.page}>
                    <a className="inline-flex items-center gap-2 text-dim hover:text-mark" href={api.pdf(source.paper_id, source.page)} target="_blank" rel="noreferrer">
                      <FileText size={16} /> {source.label.replace(/^\[|\]$/g, '')}
                    </a>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <button className="text-btn" disabled={pinned} onClick={pin}>
            {pinned ? <Check size={16} /> : <Pin size={16} />} {pinned ? 'Pinned' : 'Pin insight'}
          </button>
          {stats && (
            <span className="ml-auto text-micro" title={`Search took ${stats.search_ms} ms. ${stats.model}`}>
              Started in {seconds(stats.first_token_ms)}, done in {seconds(stats.total_ms)}
            </span>
          )}
        </footer>
      )}
    </article>
  )
}

export default function Conversation({ thread, placeholder, intro, suggestions, blocked, pinned, pin }: ConversationProps) {
  const { messages, loading, busy, error } = useConversation(thread)
  const [question, setQuestion] = useState('')
  const [findFigure, setFindFigure] = useState(false)
  const input = useRef<HTMLTextAreaElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const follow = useRef(true)

  useEffect(() => {
    if (list.current && follow.current) list.current.scrollTop = list.current.scrollHeight
  }, [messages])
  useEffect(() => {
    const node = input.current
    if (!node) return // the demo has no question box
    node.style.height = 'auto'
    if (node.scrollHeight) node.style.height = `${Math.min(160, node.scrollHeight)}px`
  }, [question])

  const asked = new Set(messages.map((message) => message.content))
  const unasked = demo ? recordedQuestions(thread).filter((text) => !asked.has(text)) : []
  const unavailable = loading || !!error || !!blocked
  function ask(next: Ask) {
    if (unavailable || busy || !next.question.trim()) return
    follow.current = true
    void send(thread, { ...next, question: next.question.trim() })
  }
  function submit() {
    if (unavailable || busy || !question.trim()) return
    ask({ question, mode: findFigure ? 'figure' : 'auto' })
    setQuestion('')
    setFindFigure(false)
  }

  return (
    <section className="flex h-full min-h-0 flex-col">
      <div
        ref={list}
        className="min-h-0 flex-1 overflow-y-auto"
        onScroll={({ currentTarget: el }) => {
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60
        }}
      >
        <div className="mx-auto flex min-h-full max-w-3xl flex-col px-6 py-6">
          {error ? (
            <div role="alert" className="m-auto space-y-4 text-center text-dim">
              <p>{error}</p>
              <button className="btn" onClick={() => void load(thread)}>Try again</button>
            </div>
          ) : loading ? null : messages.length ? (
            <div className="space-y-8">
              {messages.map((message, i) =>
                message.role === 'user' ? (
                  <p key={i} className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded-lg bg-hover px-4 py-2 [overflow-wrap:anywhere]">
                    {message.content}
                  </p>
                ) : (
                  <Reply
                    key={i}
                    thread={thread}
                    message={message}
                    question={messages[i - 1]?.content ?? ''}
                    live={busy && i === messages.length - 1}
                    ask={ask}
                    pinned={pinned(message.content.trim())}
                    pin={() => pin(message.content.trim())}
                  />
                ),
              )}
              {!busy && !!unasked.length && (
                <div className="space-y-2 border-t border-line pt-6">
                  <p className="text-small text-faint">More to ask</p>
                  {unasked.map((text) => (
                    <button key={text} className="block w-full rounded border border-line px-4 py-2 text-left text-small text-dim hover:bg-raised hover:text-ink" onClick={() => ask({ question: text })}>
                      {text}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="my-auto space-y-6">
              {intro}
              {!blocked && (
                <ul className="-mx-4">
                  {(demo ? unasked : suggestions).map((text) => (
                    <li key={text}>
                      <button className="w-full rounded px-4 py-2 text-left text-dim hover:bg-raised hover:text-ink" onClick={() => ask({ question: text })}>
                        {text}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pb-4">
        {blocked && <p role="status" className="mb-2 text-small text-faint">{blocked}</p>}
        {demo ? (
          <p className="px-2 text-small text-faint">These are saved answers from the app. Sign in to ask your own questions.</p>
        ) : <div className="flex items-end gap-1 glass-raised rounded-lg p-2 focus-within:border-faint">
          <button
            className={`icon-btn ${findFigure ? 'bg-mark/20 text-mark' : ''}`}
            title="Look for a figure"
            aria-label="Look for a figure"
            aria-pressed={findFigure}
            onClick={() => {
              setFindFigure(!findFigure)
              input.current?.focus()
            }}
          >
            <ImageIcon size={16} />
          </button>
          <textarea
            ref={input}
            rows={1}
            maxLength={2000}
            aria-label={placeholder}
            placeholder={findFigure ? 'Describe the figure or graph you want' : placeholder}
            className="min-h-8 flex-1 resize-none bg-transparent px-2 py-1 outline-none"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                submit()
              }
            }}
          />
          <button
            className="inline-grid h-8 w-8 shrink-0 place-items-center rounded bg-ink text-black enabled:hover:bg-white disabled:bg-hover disabled:text-faint disabled:opacity-100"
            aria-label={busy ? 'Stop' : 'Send'}
            title={busy ? 'Stop' : 'Send'}
            disabled={!busy && (unavailable || !question.trim())}
            onClick={() => (busy ? stop(thread) : submit())}
          >
            {busy ? <Square size={12} fill="currentColor" /> : <ArrowUp size={16} strokeWidth={2.4} />}
          </button>
        </div>}
      </div>
    </section>
  )
}
