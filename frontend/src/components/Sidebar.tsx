import { useState } from 'react'
import {
  ChevronsUpDown,
  Cpu,
  Ellipsis,
  FileText,
  Files,
  LoaderCircle,
  MessageSquare,
  PanelLeftClose,
  Pin,
  Plus,
  Search,
  X,
} from 'lucide-react'
import type { Health, Paper } from '../types'

interface Props {
  papers: Paper[]
  count: number
  health?: Health
  active: boolean
  visible: boolean
  uploading: string
  upload(): void
  settings(): void
  close(): void
  chat(): void
  pins(): void
  open(paper: Paper): void
  edit(paper: Paper): void
}

export function connection(health?: Health) {
  if (!health) return 'Server unavailable'
  if (health.state === 'missing') return 'Model not found'
  return health.state === 'connected' ? 'Connected' : 'Offline'
}

export default function Sidebar(props: Props) {
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState(false)
  const results = props.papers.filter((p) =>
    `${p.title} ${p.author} ${p.year}`.toLowerCase().includes(query.toLowerCase()),
  )
  return (
    <aside className={props.visible ? 'visible-sidebar' : ''}>
      <div className="brand flex items-center">
        <img src="/mark.svg" alt="" width={32} />
        LitFlow
        <button className="icon ml-auto" title="Close sidebar" onClick={props.close}>
          <PanelLeftClose size={18} />
        </button>
      </div>
      <div className="side-actions">
        <button className="primary upload w-full" onClick={props.upload} disabled={!!props.uploading}>
          {props.uploading ? (
            <>
              <LoaderCircle className="animate-spin" /> {props.uploading}
            </>
          ) : (
            <>
              <Plus size={19} /> Upload papers
            </>
          )}
        </button>
        <button className={'side-link ' + (props.active ? 'active' : '')} onClick={props.chat}>
          <MessageSquare /> Global Chat
        </button>
        <button className="side-link" onClick={props.pins}>
          <Pin /> Pinned Insights <span className="count ml-auto">{props.count}</span>
        </button>
      </div>
      <div className="px-4 flex-1 min-h-0 flex flex-col">
        <div className="library-title flex items-center gap-2">
          My library <span className="count">{props.papers.length}</span>
          <button
            title={search ? 'Close search' : 'Search papers'}
            className="icon ml-auto"
            onClick={() => {
              setSearch(!search)
              setQuery('')
            }}
          >
            {search ? <X /> : <Search />}
          </button>
        </div>
        {search && (
          <input
            autoFocus
            aria-label="Search papers"
            className="mb-3"
            placeholder="Title, author, year…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        )}
        <div className="overflow-y-auto pb-2">
          {!props.papers.length ? (
            <button className="drop-area" onClick={props.upload} disabled={!!props.uploading}>
              <Files size={25} strokeWidth={1.45} />
              <span>No papers yet</span>
              <small>Drop PDFs here to get started</small>
            </button>
          ) : (
            !results.length && <p className="text-muted p-2">No matching papers</p>
          )}
          {results.map((p) => (
            <div key={p.id} className="paper-row">
              <button
                onClick={() => props.open(p)}
                title={p.title}
                className="flex items-start min-w-0 flex-1 text-left gap-2 py-2"
              >
                <FileText className="text-accent mt-0.5" />
                <span className="min-w-0">
                  <span className="line-clamp-2">{p.title}</span>
                  <small className="block truncate mt-1 text-muted">
                    {p.year || 'Undated'} · {p.author || `${p.pages} pages`}
                  </small>
                  {!p.indexed_at && <small className="block mt-0.5 text-amber-300">Indexing…</small>}
                </span>
              </button>
              <button className="icon" title="Paper details" onClick={() => props.edit(p)}>
                <Ellipsis />
              </button>
            </div>
          ))}
        </div>
      </div>
      <button className="model flex items-center text-left gap-3" onClick={props.settings}>
        <span className="cpu">
          <Cpu size={19} />
        </span>
        <span className="min-w-0">
          <span className="block truncate font-medium">{props.health?.model || 'Local model'}</span>
          <small className="flex items-center gap-2 mt-1 text-muted">
            <i className={'status ' + props.health?.state} />
            {connection(props.health)}
          </small>
        </span>
        <ChevronsUpDown className="ml-auto text-muted" />
      </button>
    </aside>
  )
}
