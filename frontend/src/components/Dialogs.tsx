import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ExternalLink, Pencil, Plus, Trash2, X } from 'lucide-react'
import { api } from '../api'
import { connection } from './Sidebar'
import type { Profile } from './Account'
import { browserName } from '../api/browserModel'
import { ModelDownloads, ModelPicker, type ModelControls } from './ModelPicker'
import type { Metadata, Paper, Pin, Report } from '../types'

export function Dialog({
  children,
  title,
  close,
  drawer,
}: {
  children: ReactNode
  title: string
  close(): void
  drawer?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const node = ref.current!
    node.showModal()
    return () => node.close()
  }, [])
  return (
    <dialog
      aria-label={title}
      className={drawer ? 'drawer' : ''}
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <div className="dialog-inner">
        <header className="flex items-center justify-between gap-4">
          <h2 className="line-clamp-2">{title}</h2>
          <button className="icon" title="Close" onClick={close}>
            <X size={20} />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  )
}

export function Settings({ refresh, profile, ...controls }: ModelControls & { refresh(): void; profile?:Profile }) {
  const { health } = controls
  return (
    <div className="p-6 space-y-4">
      {profile && <section className="surface p-4 space-y-2">
        <strong>{profile.name}</strong><p>{profile.email}</p>
        <div className="flex gap-4"><button className="link" onClick={profile.edit}>Edit name</button>
        <button className="link" onClick={profile.logout}>Sign out</button></div>
        {health?.model === browserName && <button className="link" onClick={()=>controls.selectModel(browserName)}>Reconnect browser model</button>}
      </section>}
      <div className="flex items-center gap-2">
        <i className={'status ' + health?.state} />
        {connection(health)}
      </div>
      {health && (
        <p className="text-muted text-sm">
          {health.url} · Embeddings {health.embeddings ? 'ready' : 'missing'}
        </p>
      )}
      {health && health.state !== 'offline' ? (
        <>
          {health.models.length ? (
            <label>
              Active model
              <ModelPicker {...controls} />
            </label>
          ) : (
            <p>No local models installed.</p>
          )}
          <p className="text-muted">
            Your choice is saved for new chat replies, table extraction and drafts.
          </p>
          {!profile && <ModelDownloads health={health} refresh={refresh} />}
        </>
      ) : (
        <p>Start Ollama or llama.cpp and check the local server URL in .env.</p>
      )}
      {health && !health.embeddings && (
        <p>
          Install embeddings with <code>python -m backend.services.vector_store</code>.
        </p>
      )}
      <button className="secondary" onClick={refresh}>
        Refresh models
      </button>
    </div>
  )
}

export function Details({
  paper,
  saved,
  report,
}: {
  paper: Paper
  saved(removed: boolean): void
  report: Report
}) {
  const [meta, setMeta] = useState<Metadata>({ title: paper.title, author: paper.author, year: paper.year })
  async function submit(remove = false) {
    try {
      if (remove) {
        if (!confirm('Delete this PDF, its chat history, index, comparison cells, and linked notes?')) return
        await api.remove(paper.id)
      } else await api.update(paper.id, meta)
      saved(remove)
    } catch (e) {
      report(e)
    }
  }
  async function reindex() {
    try {
      await api.reindex(paper.id)
      saved(false)
    } catch (e) {
      report(e)
    }
  }
  return (
    <form
      className="p-6 space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        void submit()
      }}
    >
      <label>
        Title
        <input
          required
          maxLength={500}
          value={meta.title}
          onChange={(e) => setMeta({ ...meta, title: e.target.value })}
        />
      </label>
      <label>
        Author
        <input
          maxLength={250}
          value={meta.author}
          onChange={(e) => setMeta({ ...meta, author: e.target.value })}
        />
      </label>
      <label>
        Year
        <input
          type="number"
          min="1000"
          max="2100"
          value={meta.year ?? ''}
          onChange={(e) => setMeta({ ...meta, year: Number(e.target.value) || null })}
        />
      </label>
      <a className="link" href={api.pdf(paper.id)} target="_blank" rel="noreferrer">
        <ExternalLink /> Open PDF · {paper.pages} pages
      </a>
      <p className="text-sm text-muted">
        Search index: {paper.indexed_at ? 'Ready' : 'Not ready yet (indexing, or it failed)'}
      </p>
      {!paper.indexed_at && (
        <button className="secondary" type="button" onClick={() => void reindex()}>
          Re-index paper
        </button>
      )}
      <div className="flex justify-between pt-3">
        <button className="link text-rose-300" type="button" onClick={() => submit(true)}>
          <Trash2 /> Delete
        </button>
        <button className="primary">Save details</button>
      </div>
    </form>
  )
}

export function Pins({
  papers,
  pins,
  refresh,
  report,
}: {
  papers: Paper[]
  pins: Pin[]
  refresh(): void
  report: Report
}) {
  const [content, setContent] = useState('')
  const [scope, setScope] = useState('')
  const [id, setId] = useState<string>()
  function reset() {
    setId(undefined)
    setScope('')
    setContent('')
  }
  async function save(remove?: string) {
    try {
      if (remove) await api.unpin(remove)
      else await api.savePin({ content, paper_id: scope || null }, id)
      if (!remove || id === remove) reset()
      refresh()
    } catch (e) {
      report(e)
    }
  }
  return (
    <div className="p-5 overflow-auto space-y-4">
      <p className="text-muted">Pin chat responses or write notes to guide your review.</p>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault()
          void save()
        }}
      >
        <textarea
          required
          rows={4}
          maxLength={12000}
          aria-label="Note"
          placeholder="Write a personal note…"
          value={content}
          onChange={(e) => setContent(e.target.value)}
        />
        <select aria-label="Link to paper" value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="">Entire project</option>
          {papers.map((p) => (
            <option value={p.id} key={p.id}>
              {p.title}
            </option>
          ))}
        </select>
        <div className="flex gap-4">
          <button disabled={!content.trim()} className="primary">
            <Plus />
            {id ? 'Save changes' : 'Add note'}
          </button>
          {id && (
            <button type="button" onClick={reset}>
              Cancel
            </button>
          )}
        </div>
      </form>
      {pins.map((pin) => (
        <article key={pin.id} className="surface p-4">
          <div className="flex items-center gap-2 mb-2">
            <span className="truncate text-accent mr-auto">
              {papers.find((p) => p.id === pin.paper_id)?.title || 'Entire project'}
            </span>
            <button
              title="Edit note"
              className="icon"
              onClick={(e) => {
                setScope(pin.paper_id || '')
                setContent(pin.content)
                setId(pin.id)
                e.currentTarget.closest('article')?.parentElement?.scrollTo(0, 0)
              }}
            >
              <Pencil />
            </button>
            <button
              title="Remove note"
              className="icon"
              onClick={() => {
                if (confirm('Remove this insight?')) void save(pin.id)
              }}
            >
              <Trash2 />
            </button>
          </div>
          <p className="whitespace-pre-wrap">{pin.content}</p>
        </article>
      ))}
    </div>
  )
}
