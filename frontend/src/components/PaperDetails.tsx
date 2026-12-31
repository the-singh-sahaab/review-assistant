import { useState } from 'react'
import { ExternalLink, RotateCcw, Trash2 } from 'lucide-react'
import { api, demo } from '../api'
import type { Metadata, Paper, Report } from '../types'
import Dialog from './Dialog'

export default function PaperDetails({ paper, close, saved, removed, report }: {
  paper: Paper
  close(): void
  saved(): void
  removed(): void
  report: Report
}) {
  const [meta, setMeta] = useState<Metadata>({ title: paper.title, author: paper.author, year: paper.year })
  const run = (action: Promise<unknown>, done: () => void) => action.then(done).catch(report)
  return (
    <Dialog title="Paper details" close={close}>
      <form
        className="space-y-4 p-6"
        onSubmit={(e) => {
          e.preventDefault()
          void run(api.update(paper.id, meta), saved)
        }}
      >
        <fieldset disabled={demo} className="space-y-4">
        <label className="block space-y-2"><span className="text-dim">Title</span>
          <input required maxLength={500} className="field" value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} />
        </label>
        <div className="grid grid-cols-[1fr_110px] gap-4">
          <label className="block space-y-2"><span className="text-dim">Authors</span>
            <input maxLength={250} className="field" value={meta.author} onChange={(e) => setMeta({ ...meta, author: e.target.value })} />
          </label>
          <label className="block space-y-2"><span className="text-dim">Year</span>
            <input type="number" min={1000} max={2100} className="field" value={meta.year ?? ''} onChange={(e) => setMeta({ ...meta, year: Number(e.target.value) || null })} />
          </label>
        </div>
        </fieldset>
        {paper.index_error && <p className="text-bad">{paper.index_error}</p>}
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <a className="text-btn" href={api.pdf(paper.id)} target="_blank" rel="noreferrer"><ExternalLink size={16} /> Open PDF, {paper.pages} pages</a>
          {!demo && <button type="button" className="text-btn" onClick={() => void run(api.reindex(paper.id), saved)}><RotateCcw size={16} /> Index again</button>}
        </div>
        {!demo && <div className="flex justify-between border-t border-line pt-4">
          <button type="button" className="text-btn text-bad hover:text-bad" onClick={() => {
            if (confirm('Delete this paper with its chat and linked notes?')) void run(api.remove(paper.id), removed)
          }}><Trash2 size={16} /> Delete paper</button>
          <button className="btn btn-main">Save</button>
        </div>}
      </form>
    </Dialog>
  )
}
