import { useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronDown,
  FileText,
  GitCompareArrows,
  Image as ImageIcon,
  Layers3,
  Lightbulb,
  LockKeyhole,
  Paperclip,
  Pin,
  Square,
  SquarePen,
  Trash2,
} from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api, chat } from '../api'
import type { Message, Mode, Paper, Pin as Insight } from '../types'
import VisualResult from './VisualResult'
import { ModelPicker, type ModelControls } from './ModelPicker'

const starters = [
  {
    title: 'Key findings',
    hint: 'Summarize the results',
    icon: BookOpen,
    prompt: 'What are the key findings across these papers?',
  },
  {
    title: 'Methods',
    hint: 'Compare approaches',
    icon: GitCompareArrows,
    prompt: 'Compare the methodologies and explain their trade-offs.',
  },
  {
    title: 'Research gaps',
    hint: 'Find open questions',
    icon: Lightbulb,
    prompt: 'What research gaps and open questions remain?',
  },
]

interface Props {
  modelControls: ModelControls
  paper?: Paper
  papers: Paper[]
  pins: Insight[]
  upload(): void
  open(paper: Paper): void
  pin(content: string, paper?: Paper): void
}

export function Prose({ text }: { text: string }) {
  return (
    <div className="prose">
      <Markdown remarkPlugins={[remarkGfm]} disallowedElements={['img', 'a']} unwrapDisallowed>
        {text}
      </Markdown>
    </div>
  )
}

export default function ChatPanel({ paper, papers, pins, upload, open, pin, modelControls }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [question, setQuestion] = useState('')
  const [figureMode, setFigureMode] = useState(false)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(!!paper)
  const [historyError, setHistoryError] = useState('')
  const [clearing, setClearing] = useState(false)
  const [menu, setMenu] = useState(false)
  const input = useRef<HTMLTextAreaElement>(null)
  const abort = useRef<AbortController>()
  const list = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  useEffect(() => {
    if (!paper || !loading) return
    let active = true
    api
      .history(paper.id)
      .then((history) => {
        if (active) {
          setMessages(history)
          setHistoryError('')
        }
      })
      .catch(() => {
        if (active) setHistoryError('Could not load this conversation.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [paper, loading])
  useEffect(() => () => abort.current?.abort(), [])
  useEffect(() => {
    if (list.current && follow.current) list.current.scrollTop = list.current.scrollHeight
  }, [messages])
  useEffect(() => {
    const node = input.current!
    node.style.height = 'auto'
    // The drawer can still be hidden on mount. Keep the native row height until visible.
    if (node.scrollHeight) node.style.height = `${Math.min(140, node.scrollHeight)}px`
  }, [question])

  async function clearChat() {
    if (!paper || !confirm('Clear all messages for this PDF? Your pinned insights will be kept.')) return
    setClearing(true)
    try {
      await api.clearHistory(paper.id)
      setMessages([])
      setQuestion('')
      follow.current = true
    } catch {
      setHistoryError('Could not clear this conversation.')
    } finally {
      setClearing(false)
    }
  }

  const unavailable = loading || !!historyError || clearing
  useEffect(() => {
    if (paper && !unavailable) input.current?.focus({ preventScroll: true })
  }, [paper?.id, unavailable])

  async function send(prompt = question, mode: Mode = figureMode ? 'figure' : 'auto') {
    if (unavailable || busy || modelControls.switching || !prompt.trim()) return
    if (!papers.length) return upload()
    const controller = new AbortController()
    abort.current = controller
    setBusy(true)
    if (mode !== 'diagram') setQuestion('')
    setFigureMode(false)
    follow.current = true
    const turns: Message[] = [...messages, { role: 'user', content: prompt.trim() }]
    let reply: Message = { role: 'assistant', content: '' }
    setMessages([...turns, reply])
    try {
      await chat(
        paper,
        prompt,
        messages,
        controller.signal,
        (event) => {
          reply = {
            ...reply,
            visual: event.visual ?? reply.visual,
            status: event.status ?? reply.status,
            content: reply.content + (event.token || ''),
            sources: event.sources || reply.sources,
          }
          setMessages([...turns, reply])
        },
        mode,
      )
    } catch (error) {
      reply = {
        ...reply,
        error: controller.signal.aborted ? 'Generation stopped.' : (error as Error).message,
      }
      setMessages([...turns, reply])
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={'chat flex flex-col h-full min-h-0 ' + (paper ? 'scoped' : '')}>
      {loading || historyError ? (
        <div className="flex-1 flex flex-col items-center justify-center gap-3 text-muted" role="status">
          {loading ? (
            'Loading conversation…'
          ) : (
            <>
              {historyError}
              <button className="secondary" onClick={() => setLoading(true)}>
                Reload conversation
              </button>
            </>
          )}
        </div>
      ) : messages.length > 0 ? (
        <div
          ref={list}
          className="flex-1 overflow-y-auto"
          onScroll={(e) => {
            const el = e.currentTarget
            follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 70
          }}
        >
          <div className="thread chat-width">
            {!paper && (
              <button disabled={busy} className="link ml-auto" onClick={() => setMessages([])}>
                <SquarePen /> New chat
              </button>
            )}
            {messages.map((m, i) =>
              m.role === 'user' ? (
                <div key={i} className="bubble">
                  {m.content}
                </div>
              ) : (
                <article key={i} className="reply">
                  <div className="flex items-center gap-2 mb-3 font-semibold">
                    <img src="/mark.svg" width="21" alt="" />
                    LitFlow
                  </div>
                  {!m.content && !m.error && (
                    <p className="text-muted animate-pulse">{m.status || 'Reading papers…'}</p>
                  )}
                  <Prose text={m.content} />
                  {m.visual && (
                    <VisualResult
                      visual={m.visual}
                      disabled={unavailable || busy || modelControls.switching}
                      generate={() =>
                        void send(`Draft a diagram for: ${messages[i - 1].content}`.slice(0, 2000), 'diagram')
                      }
                    />
                  )}
                  {m.error && (
                    <div className="text-rose-300 mt-2">
                      {m.error}{' '}
                      <button className="underline" onClick={() => setQuestion(messages[i - 1].content)}>
                        Restore question
                      </button>
                    </div>
                  )}
                  {!!m.content && (!busy || i < messages.length - 1) && (
                    <>
                      <div className="flex gap-2 flex-wrap mt-3">
                        {m.sources?.map((s) => (
                          <a
                            className="source"
                            key={s.paper_id + s.page}
                            href={api.pdf(s.paper_id, s.page)}
                            target="_blank"
                            rel="noreferrer"
                          >
                            <FileText size={13} />
                            {s.label}
                          </a>
                        ))}
                      </div>
                      {pins.some(
                        (n) => n.content === m.content.trim() && n.paper_id === (paper?.id ?? null),
                      ) ? (
                        <div className="link mt-3 text-accent">
                          <Check /> Pinned
                        </div>
                      ) : (
                        <button className="link mt-3" onClick={() => pin(m.content, paper)}>
                          <Pin size={15} /> Pin Insight
                        </button>
                      )}
                    </>
                  )}
                </article>
              ),
            )}
          </div>
        </div>
      ) : (
        <div className="welcome flex-1 overflow-auto">
          <div className="welcome-inner chat-width text-center">
            <img className="book" src="/book.svg" alt="" />
            <h1>{paper ? 'Chat with this paper' : 'What are you exploring?'}</h1>
            <p>
              {paper
                ? 'Answers are limited to this paper.'
                : papers.length ? 'Ask across your library and follow citations to the original pages.' : 'Add your first paper to ask questions and explore cited answers.'}
            </p>
            {!paper && !papers.length && (
              <button className="primary mobile-upload" onClick={upload}>
                <Paperclip size={16} /> Upload papers
              </button>
            )}
            <div className="starters">
              {starters.map(({ title, icon: Icon, prompt, hint }, i) => (
                <button
                  key={title}
                  onClick={() => {
                    setQuestion(paper && !i ? 'Summarize this paper’s main findings.' : prompt)
                    input.current?.focus()
                  }}
                >
                  <span className="starter-symbol"><Icon className="starter-icon" size={20} /></span>
                  <span>{title}<small>{hint}</small></span>
                  <ArrowUpRight size={16} />
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
      <div className="chat-width composer-area">
        <div
          className="composer"
          onClick={(event) => {
            if (event.target === event.currentTarget) input.current?.focus()
          }}
        >
          {figureMode && (
            <button className="figure-mode" onClick={() => setFigureMode(false)}>
              Find a PDF figure · Cancel
            </button>
          )}
          <textarea
            rows={1}
            ref={input}
            aria-label="Ask a question"
            disabled={unavailable}
            value={question}
            maxLength={2000}
            placeholder={
              figureMode
                ? 'Describe a figure or enter its number…'
                : paper
                  ? 'Ask about this paper…'
                  : 'Ask anything about your papers…'
            }
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                void send()
              }
            }}
          />
          <div className="flex items-center gap-3 relative">
            <button
              title="Find a PDF figure"
              aria-pressed={figureMode}
              className="icon"
              disabled={unavailable}
              onClick={() => {
                setFigureMode(!figureMode)
                input.current?.focus()
              }}
            >
              <ImageIcon size={18} />
            </button>
            {paper ? (
              <>
                <span className="link">
                  <FileText /> This paper
                </span>
                {!!messages.length && (
                  <button className="link" disabled={busy || unavailable} onClick={clearChat}>
                    <Trash2 size={15} /> {clearing ? 'Clearing…' : 'Clear chat'}
                  </button>
                )}
              </>
            ) : (
              <>
                <button title="Attach PDFs" className="icon" onClick={upload}>
                  <Paperclip size={18} />
                </button>
                <span className="h-4 border-l border-[#393941]" />
                <button className="link" aria-expanded={menu} onClick={() => setMenu(!menu)}>
                  <Layers3 /> All papers <ChevronDown size={14} />
                </button>
                {menu && (
                  <>
                    <button
                      className="fixed inset-0 z-10 cursor-default"
                      aria-label="Close paper picker"
                      onClick={() => setMenu(false)}
                    />
                    <div className="picker surface">
                      <button onClick={() => setMenu(false)}>
                        <Check />
                        All papers
                      </button>
                      {papers.map((p) => (
                        <button
                          key={p.id}
                          onClick={() => {
                            setMenu(false)
                            open(p)
                          }}
                        >
                          <FileText />
                          <span className="truncate">{p.title}</span>
                        </button>
                      ))}
                      {!papers.length && (
                        <button
                          onClick={() => {
                            setMenu(false)
                            upload()
                          }}
                        >
                          <Paperclip />
                          Upload papers
                        </button>
                      )}
                    </div>
                  </>
                )}
              </>
            )}
            <div className="ml-auto min-w-0">
              <ModelPicker {...modelControls} />
            </div>
            <button
              disabled={unavailable || (!busy && (modelControls.switching || !question.trim()))}
              className="send shrink-0"
              title={busy ? 'Stop generating' : 'Send question'}
              onClick={() => (busy ? abort.current?.abort() : void send())}
            >
              {busy ? <Square size={15} fill="currentColor" /> : <ArrowUp size={21} strokeWidth={2.2} />}
            </button>
          </div>
        </div>
        <div className="privacy">
          <LockKeyhole size={13} /> {modelControls.health?.pilot ? 'Private pilot · Papers and chat history are stored online' : 'Your papers and chats stay on this device'}
        </div>
      </div>
    </section>
  )
}
