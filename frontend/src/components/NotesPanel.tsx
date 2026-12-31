import { useState } from 'react'
import { Pencil, Trash2 } from 'lucide-react'
import { api } from '../api'
import type { Paper, Pin, Report } from '../types'
import Prose from './Prose'

export default function NotesPanel({ papers, pins, refresh, report }: { papers: Paper[]; pins: Pin[]; refresh(): void; report: Report }) {
  const [content, setContent] = useState('')
  const [scope, setScope] = useState('')
  const [editing, setEditing] = useState<string>()
  const titles = new Map(papers.map((p) => [p.id, p.title]))
  function reset() {
    setEditing(undefined)
    setScope('')
    setContent('')
  }
  async function run(action: Promise<unknown>, done?: () => void) {
    try {
      await action
      done?.()
      refresh()
    } catch (error) {
      report(error)
    }
  }
  return (
    <>
      <header className="pane-title"><h2>Notes and pinned insights</h2></header>
      <form
        className="space-y-2 border-b border-line p-4"
        onSubmit={(e) => {
          e.preventDefault()
          void run(api.savePin({ content, paper_id: scope || null }, editing), reset)
        }}
      >
        <textarea required rows={3} maxLength={12000} className="field resize-y" aria-label="Note" placeholder="Write a note for your review" value={content} onChange={(e) => setContent(e.target.value)} />
        <select className="field h-10 py-0" aria-label="Attach to" value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="">Whole review</option>
          {papers.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
        </select>
        <div className="flex gap-2">
          <button className="btn flex-1" disabled={!content.trim()}>{editing ? 'Save changes' : 'Add note'}</button>
          {editing && <button type="button" className="btn" onClick={reset}>Cancel</button>}
        </div>
      </form>
      <ul className="min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {pins.map((pin) => (
          <li key={pin.id} className="space-y-2 p-4">
            <div className="flex items-center text-caption text-faint">
              <span className="flex-1 truncate">{pin.paper_id ? titles.get(pin.paper_id) : 'Whole review'}</span>
              <button className="icon-btn" title="Edit" aria-label="Edit note" onClick={() => {
                setEditing(pin.id)
                setScope(pin.paper_id || '')
                setContent(pin.content)
              }}><Pencil size={16} /></button>
              <button className="icon-btn" title="Delete" aria-label="Delete note" onClick={() => {
                if (confirm('Delete this note?')) void run(api.unpin(pin.id), () => editing === pin.id && reset())
              }}><Trash2 size={16} /></button>
            </div>
            <div className="max-h-48 overflow-y-auto text-small text-dim"><Prose text={pin.content} /></div>
          </li>
        ))}
        {!pins.length && <li className="p-4 text-dim">Pin an answer from any chat, or write a note above. Your draft is built from these.</li>}
      </ul>
    </>
  )
}
