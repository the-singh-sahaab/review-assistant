import { Download } from 'lucide-react'
import { useState, useEffect, useRef } from 'react'
import { accessToken, api, demo } from '../api'
import { modelReady } from '../api/browserModel'
import type { Report } from '../types'
import Prose from './Prose'

/** Kept by the api rather than in this browser. */
const remote = () => demo || !!accessToken

export default function DraftStudio({
  papers,
  pins,
  report,
}: {
  papers: number
  pins: number
  report: Report
}) {
  const [focus, setFocus] = useState('')
  const [draft, setDraft] = useState(() => remote() ? '' : localStorage.getItem('litflow-draft') || '')
  const [loading,setLoading] = useState(remote)
  const saves = useRef(Promise.resolve())
  const timer = useRef<number>()
  const queued = useRef<string>()
  const persist = (content: string) => {
    saves.current = saves.current.then(async () => {await api.saveDraft(content)}).catch(report)
  }
  useEffect(() => {
    if (!remote()) return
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
  const [progress, setProgress] = useState('')
  const request = useRef<AbortController>()
  useEffect(() => () => request.current?.abort(), [])
  const [preview, setPreview] = useState(false)
  function save(content: string, immediate = false) {
    setDraft(content)
    if (remote()) {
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
    const previous = draft
    request.current = new AbortController()
    setBusy(true)
    setPreview(true)
    setProgress('Starting')
    let text = ''
    try {
      await modelReady(request.current.signal, setProgress)
      setProgress('Starting')
      await api.draft(focus, request.current.signal, (event) => {
        if (event.total) setProgress(`Writing, ${event.progress} of ${event.total} papers covered`)
        if (event.text) setDraft((text += event.text))
      })
      save(text, true)
    } catch (error) {
      // An unfinished draft must not overwrite the one the user already had.
      setDraft(previous)
      if (!request.current.signal.aborted) report(error)
    } finally {
      setBusy(false)
      setProgress('')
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
    <div className="mx-auto flex h-full w-full max-w-4xl flex-col px-6 pb-6">
      <form
        className="flex flex-wrap items-center gap-2 py-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (busy) request.current?.abort()
          else void generate()
        }}
      >
        {!demo && <input
          className="field h-10 min-w-48 flex-1"
          placeholder="Optional focus, e.g. how evaluation methods changed"
          aria-label="Draft focus"
          value={focus}
          disabled={busy}
          onChange={(e) => setFocus(e.target.value)}
          maxLength={800}
        />}
        <button className={`btn ${busy ? '' : 'btn-main'}`} disabled={!papers || loading}>
          {busy ? 'Stop' : draft ? 'Write again' : 'Write draft'}
        </button>
        <p role="status" className="basis-full text-small text-faint">
          {progress || `Built from ${papers} abstracts and ${pins} ${pins === 1 ? 'note' : 'notes'}. Pinned insights steer the argument.`}
        </p>
      </form>
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden glass rounded-lg">
        <div className="flex h-10 shrink-0 items-center gap-1 border-b border-line px-2 text-small">
          {[false, true].map((mode) => (
            <button key={String(mode)} aria-pressed={preview === mode} className={`rounded px-2 py-1 ${preview === mode ? 'bg-hover text-ink' : 'text-faint hover:text-ink'}`} onClick={() => setPreview(mode)}>
              {mode ? 'Preview' : 'Edit'}
            </button>
          ))}
          <button className="text-btn ml-auto mr-1" disabled={!draft} onClick={download}>
            <Download size={16} /> Markdown
          </button>
        </div>
        {preview ? (
          <div className="min-h-0 flex-1 overflow-y-auto p-6"><Prose text={draft} /></div>
        ) : (
          <textarea
            className="min-h-0 flex-1 resize-none bg-transparent p-6 outline-none"
            placeholder={`Write here, or start from a generated draft. Edits ${demo ? 'last until you leave the demo' : `are saved ${accessToken ? 'to your workspace' : 'in this browser'}`}.`}
            aria-label="Review draft"
            value={draft}
            disabled={busy || loading}
            onChange={(e) => save(e.target.value)}
          />
        )}
      </div>
    </div>
  )
}
