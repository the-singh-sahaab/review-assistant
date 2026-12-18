import { Download, LoaderCircle, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import type { Report } from '../types'
import { Prose } from './ChatPanel'

export default function DraftStudio({
  papers,
  cells,
  pins,
  report,
}: {
  papers: number
  cells: number
  pins: number
  report: Report
}) {
  const [focus, setFocus] = useState('')
  const [draft, setDraft] = useState(() => localStorage.getItem('litflow-draft') || '')
  const [busy, setBusy] = useState(false)
  const [preview, setPreview] = useState(false)
  function save(content: string) {
    setDraft(content)
    try {
      localStorage.setItem('litflow-draft', content)
    } catch {
      report('Unable to save draft locally. Download a copy.')
    }
  }
  async function generate() {
    if (draft && !confirm('Replace your current draft?')) return
    setBusy(true)
    try {
      save((await api.draft(focus)).draft)
      setPreview(true)
    } catch (error) {
      report(error)
    } finally {
      setBusy(false)
    }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([draft], { type: 'text/markdown' }))
    const a = document.createElement('a')
    a.download = 'literature-review.md'
    a.href = url
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <div className="page">
      <h1>Draft Studio</h1>
      <p>Build a chronological review from your timeline, table, and pinned insights.</p>
      <div className="surface p-5 space-y-4 mb-7">
        <div className="text-accent">
          {papers} papers · {cells} filled cells · {pins} pinned insights
        </div>
        {!cells && !pins && (
          <p className="text-muted">
            Add notes or fill the comparison table for evidence beyond paper metadata.
          </p>
        )}
        <textarea
          rows={2}
          placeholder="Optional focus, e.g. How have evaluation methods evolved?"
          aria-label="Review focus"
          value={focus}
          disabled={busy}
          onChange={(e) => setFocus(e.target.value)}
          maxLength={800}
        />
        <button className="primary" disabled={!papers || busy} onClick={generate}>
          {busy ? (
            <>
              <LoaderCircle className="animate-spin" /> Synthesizing…
            </>
          ) : (
            <>
              <Sparkles /> Generate draft
            </>
          )}
        </button>
      </div>
      <div className="flex gap-4 mb-4 items-center flex-wrap">
        <button className={!preview ? 'text-accent' : 'text-muted'} onClick={() => setPreview(false)}>
          Edit
        </button>
        <button className={preview ? 'text-accent' : 'text-muted'} onClick={() => setPreview(true)}>
          Preview
        </button>
        <button className="link ml-auto" disabled={!draft} onClick={download}>
          <Download /> Markdown
        </button>
      </div>
      {preview ? (
        <div className="surface p-6">
          <Prose text={draft} />
        </div>
      ) : (
        <textarea
          className="editor"
          placeholder="Write your review here or generate a starting draft. Edits are saved in this browser."
          aria-label="Review draft"
          value={draft}
          disabled={busy}
          onChange={(e) => save(e.target.value)}
        />
      )}
    </div>
  )
}
