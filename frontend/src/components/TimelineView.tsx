import { Pencil, Upload } from 'lucide-react'
import type { Paper } from '../types'

export function EmptyLibrary({ upload }: { upload(): void }) {
  return (
    <div className="surface p-8 text-center text-muted">
      Add PDFs to your library to get started.
      <button className="primary mt-5 mx-auto" onClick={upload}>
        <Upload /> Upload papers
      </button>
    </div>
  )
}

export default function TimelineView({
  papers,
  open,
  edit,
  upload,
}: {
  papers: Paper[]
  open(paper: Paper): void
  edit(paper: Paper): void
  upload(): void
}) {
  return (
    <div className="page">
      <h1>Timeline</h1>
      <p>Explore your papers by publication year. Select a study to chat or edit its details.</p>
      {!papers.length && <EmptyLibrary upload={upload} />}
      {papers.map((p, i) => (
        <div key={p.id} className="timeline-row">
          <span>{papers[i - 1]?.year !== p.year && (p.year || 'Undated')}</span>
          <div className="surface flex gap-3 p-4 items-center flex-1 min-w-0">
            <button className="text-left flex-1 min-w-0 hover:text-accent" onClick={() => open(p)}>
              <strong>{p.title}</strong>
              <div className="text-muted mt-2 text-sm">
                {p.author || 'Unknown author'} · {p.pages} pages
              </div>
            </button>
            <button className="icon" title="Edit details" onClick={() => edit(p)}>
              <Pencil />
            </button>
          </div>
        </div>
      ))}
    </div>
  )
}
