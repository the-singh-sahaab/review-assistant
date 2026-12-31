import { useDeferredValue, useMemo, useState } from 'react'
import { Check, FileUp, FolderUp, Info, ListChecks, Search, Trash2, X } from 'lucide-react'
import { demo } from '../api'
import type { Paper } from '../types'
import ConfirmButton from './ConfirmButton'

interface Props {
  papers: Paper[]
  loaded: boolean
  offline: boolean
  /** Papers that already have a saved conversation. */
  discussed: Set<string>
  addFiles(): void
  addFolder(): void
  remove(ids: string[]): Promise<void>
  open(paper: Paper): void
  details(paper: Paper): void
}

export default function LibraryPanel({ papers, loaded, offline, discussed, addFiles, addFolder, remove, open, details }: Props) {
  const [query, setQuery] = useState('')
  const wanted = useDeferredValue(query.trim().toLowerCase())
  const shown = useMemo(
    () =>
      papers
        .filter((p) => `${p.title} ${p.author} ${p.year ?? ''} ${p.filename ?? ''}`.toLowerCase().includes(wanted))
        .sort((a, b) => b.created.localeCompare(a.created)),
    [papers, wanted],
  )
  // undefined: not selecting
  const [selection, setSelection] = useState<Set<string>>()
  const [removing, setRemoving] = useState(false)
  // Only what is on screen can be deleted, so a filter never hides a selected paper.
  const picked = selection ? shown.filter((paper) => selection.has(paper.id)).map((paper) => paper.id) : []
  const all = !!picked.length && picked.length === shown.length
  const count = `${picked.length} ${picked.length === 1 ? 'paper' : 'papers'}`
  function toggle(id: string) {
    const next = new Set(selection)
    if (!next.delete(id)) next.add(id)
    setSelection(next)
  }
  async function removePicked() {
    setRemoving(true)
    await remove(picked)
    setRemoving(false)
    setSelection(undefined)
  }
  return (
    <>
      <header className="pane-title">
        <h2 className="flex-1">{selection ? `${picked.length} selected` : 'Library'}</h2>
        {selection ? (
          <button className="icon-btn" title="Stop selecting" aria-label="Stop selecting" disabled={removing} onClick={() => setSelection(undefined)}><X size={16} /></button>
        ) : !demo && <>
        {!!papers.length && <button className="icon-btn" title="Select papers" aria-label="Select papers" onClick={() => setSelection(new Set())}><ListChecks size={16} /></button>}
        <button className="icon-btn" title="Add PDFs" aria-label="Add PDFs" onClick={addFiles}><FileUp size={16} /></button>
        <button className="icon-btn" title="Add a folder of PDFs" aria-label="Add a folder of PDFs" onClick={addFolder}><FolderUp size={16} /></button>
        </>}
      </header>
      {!papers.length ? (
        !loaded ? offline && <p className="p-4 text-dim">Your papers will appear here when the backend answers.</p> : (
          <div className="space-y-4 p-4 text-dim">
            <p>Your library is empty. Add PDFs, pick a whole folder, or drop files anywhere in this window.</p>
            <button className="btn btn-main w-full" onClick={addFiles}><FileUp size={16} /> Add PDFs</button>
            <button className="btn w-full" onClick={addFolder}><FolderUp size={16} /> Add a folder</button>
          </div>
        )
      ) : (
        <>
          <label className="relative m-4 block">
            <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-faint" />
            <input className="field h-10 pl-10" type="search" aria-label="Filter papers" placeholder={`Filter ${papers.length} papers`} value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
          {selection && (
            <div className="flex h-8 items-center justify-between px-4 pb-2">
              <button className="text-btn whitespace-nowrap" disabled={removing} onClick={() => setSelection(new Set(all ? [] : shown.map((paper) => paper.id)))}>
                {all ? 'Select none' : `Select all ${shown.length}`}
              </button>
              {removing ? <span role="status" className="text-small text-faint">Deleting {count}…</span> : (
                <ConfirmButton question={`Delete ${picked.length} with chats?`} act={() => void removePicked()}>
                  {(ask) => <button className="text-btn text-bad hover:text-bad" disabled={!picked.length} onClick={ask}><Trash2 size={16} /> Delete</button>}
                </ConfirmButton>
              )}
            </div>
          )}
          <ul className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
            {shown.map((paper) => (
              <li key={paper.id} className="row-lazy group relative">
                <button className="block w-full rounded py-2 pl-4 pr-10 text-left hover:bg-hover" title={paper.title} disabled={removing}
                  {...(selection ? { role: 'checkbox', 'aria-checked': selection.has(paper.id) } : {})}
                  onClick={() => (selection ? toggle(paper.id) : open(paper))}>
                  <span className="line-clamp-2 text-small font-medium leading-[1.4]">{paper.title}</span>
                  <span className="mt-1 flex items-center gap-2 text-caption text-faint">
                    {discussed.has(paper.id) && <i className="h-2 w-2 shrink-0 rounded-full bg-mark" title="Has a saved chat" />}
                    <span className="truncate">
                      {paper.status === 'failed' ? <span className="text-bad">{paper.searchable ? 'Figures not indexed' : 'Not indexed'}</span>
                        : paper.status === 'queued' ? 'Waiting to be read'
                        : [paper.year ?? 'No year', paper.author].filter(Boolean).join(', ')}
                    </span>
                  </span>
                </button>
                {selection ? (
                  <i aria-hidden className={`pointer-events-none absolute right-4 top-2 grid h-4 w-4 place-items-center rounded-sm border ${selection.has(paper.id) ? 'border-ink bg-ink text-black' : 'border-faint'}`}>
                    {selection.has(paper.id) && <Check size={12} strokeWidth={3} />}
                  </i>
                ) : <button className="icon-btn absolute right-1 top-2 opacity-0 focus-visible:opacity-100 group-hover:opacity-100 max-sm:opacity-100" title="Paper details" aria-label={`Details of ${paper.title}`} onClick={() => details(paper)}>
                  <Info size={16} />
                </button>}
              </li>
            ))}
            {!shown.length && <li className="p-4 text-faint">No paper matches “{query}”.</li>}
          </ul>
        </>
      )}
    </>
  )
}
