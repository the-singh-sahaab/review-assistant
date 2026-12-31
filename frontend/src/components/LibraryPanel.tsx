import { useDeferredValue, useMemo, useState } from 'react'
import { FileUp, FolderUp, Info, Search } from 'lucide-react'
import type { Paper } from '../types'

interface Props {
  papers: Paper[]
  loaded: boolean
  /** Papers that already have a saved conversation. */
  discussed: Set<string>
  addFiles(): void
  addFolder(): void
  open(paper: Paper): void
  details(paper: Paper): void
}

export default function LibraryPanel({ papers, loaded, discussed, addFiles, addFolder, open, details }: Props) {
  const [query, setQuery] = useState('')
  const wanted = useDeferredValue(query.trim().toLowerCase())
  const shown = useMemo(
    () =>
      papers
        .filter((p) => `${p.title} ${p.author} ${p.year ?? ''} ${p.filename ?? ''}`.toLowerCase().includes(wanted))
        .sort((a, b) => b.created.localeCompare(a.created)),
    [papers, wanted],
  )
  return (
    <>
      <header className="pane-title">
        <h2 className="flex-1">Library</h2>
        <button className="icon-btn" title="Add PDFs" aria-label="Add PDFs" onClick={addFiles}><FileUp size={16} /></button>
        <button className="icon-btn" title="Add a folder of PDFs" aria-label="Add a folder of PDFs" onClick={addFolder}><FolderUp size={16} /></button>
      </header>
      {!papers.length ? (
        loaded && (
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
          <ul className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
            {shown.map((paper) => (
              <li key={paper.id} className="row-lazy group relative">
                <button className="block w-full rounded py-2 pl-4 pr-10 text-left hover:bg-hover" title={paper.title} onClick={() => open(paper)}>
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
                <button className="icon-btn absolute right-1 top-2 opacity-0 focus-visible:opacity-100 group-hover:opacity-100 max-sm:opacity-100" title="Paper details" aria-label={`Details of ${paper.title}`} onClick={() => details(paper)}>
                  <Info size={16} />
                </button>
              </li>
            ))}
            {!shown.length && <li className="p-4 text-faint">No paper matches “{query}”.</li>}
          </ul>
        </>
      )}
    </>
  )
}
