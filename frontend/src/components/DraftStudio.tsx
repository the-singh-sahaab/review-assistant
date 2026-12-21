import { Download, LoaderCircle, Sparkles } from 'lucide-react'
import { useState, useEffect, useRef } from 'react'
import { accessToken, api } from '../api'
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
  const [draft, setDraft] = useState(() => accessToken ? '' : localStorage.getItem('litflow-draft') || '')
  const [loading,setLoading] = useState(!!accessToken)
  const saves = useRef(Promise.resolve())
  const timer = useRef<number>()
  const queued = useRef<string>()
  const persist = (content: string) => {
    saves.current = saves.current.then(async () => {await api.saveDraft(content)}).catch(report)
  }
  useEffect(() => {
    if (!accessToken) return
    let active = true
    api.savedDraft()
      .then(({content}) => {if (active) setDraft(content)})
      .catch(report)
      .finally(() => {if (active) setLoading(false)})
    return () => {
      active = false
      window.clearTimeout(timer.current)
      if (queued.current !== undefined) persist(queued.current)
    }
  }, [])
  const [busy, setBusy] = useState(false)
  const [preview, setPreview] = useState(false)
  function save(content: string, immediate = false) {
    setDraft(content)
    if (accessToken) {
      queued.current = content
      window.clearTimeout(timer.current)
      if (immediate) {
        queued.current = undefined
        persist(content)
      } else {
        timer.current = window.setTimeout(() => {
          queued.current = undefined
          persist(content)
        }, 500)
      }
      return
    }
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
      save((await api.draft(focus)).draft, true)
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
      <button className="primary" disabled={!papers || busy || loading} onClick={generate}>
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
          placeholder={accessToken
            ? 'Write your review here or generate a starting draft. Edits are saved to your workspace.'
            : 'Write your review here or generate a starting draft. Edits are saved in this browser.'}
          aria-label="Review draft"
          value={draft}
          disabled={busy || loading}
          onChange={(e) => save(e.target.value)}
        />
      )}
    </div>
  )
}
