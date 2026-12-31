import { useCallback, useEffect, useRef, useState } from 'react'
import { accessToken, api, OFFLINE } from '../api'
import type { Paper, Pin, Progress, Report } from '../types'

// A free server holds each arriving file in 512 MB of memory.
const parallel = () => (accessToken ? 2 : 4)
const MAX_BYTES = 50 * 1024 * 1024

export const unfinished = (p?: Progress) => !!p && p.ready + p.failed < p.total

/** Retry through short outages: a free server may be restarting. Returns false for a duplicate. */
async function uploadOne(file: File): Promise<boolean> {
  for (let attempt = 1; ; attempt++) {
    try {
      await api.upload(file)
      return true
    } catch (error) {
      const { cause } = error as Error
      // After a dropped connection, "already in your library" means the first try did arrive.
      if (cause === 409) return attempt > 1
      if (cause !== OFFLINE || attempt === 3) throw error
      await new Promise((resolve) => setTimeout(resolve, attempt * 5000))
    }
  }
}

/**
 * Restart papers that a server restart cut off; free servers restart often. The count survives
 * reloads, so a paper that itself brings the server down is not retried forever.
 */
async function resumeInterrupted(papers: Paper[]): Promise<boolean> {
  const key = 'litflow-resumed'
  const attempts: Record<string, number> = JSON.parse(localStorage.getItem(key) ?? '{}')
  const cut = papers.filter((p) => p.index_error?.startsWith('Indexing was interrupted') && (attempts[p.id] ?? 0) < 3)
  for (const { id } of cut) {
    attempts[id] = (attempts[id] ?? 0) + 1
    localStorage.setItem(key, JSON.stringify(attempts))
    await api.reindex(id)
  }
  return !!cut.length
}

export function useLibrary(report: Report) {
  const [papers, setPapers] = useState<Paper[]>([])
  const [pins, setPins] = useState<Pin[]>([])
  const [progress, setProgress] = useState<Progress>()
  const [uploading, setUploading] = useState<{ done: number; total: number }>()
  const [loaded, setLoaded] = useState(false)
  const [notice, setNotice] = useState('')
  const working = unfinished(progress) || !!uploading
  const seen = useRef('')

  const refreshPins = useCallback(() => api.pins().then(setPins).catch(report), [report])
  const refresh = useCallback(async () => {
    try {
      const [list, state] = await Promise.all([api.papers(), api.progress()])
      setPapers(list)
      setProgress(state)
      seen.current = `${state.total}/${state.searchable}/${state.ready}/${state.failed}`
      setLoaded(true)
    } catch (error) {
      report(error)
    }
  }, [report])

  // Once per visit, right after the list first arrives.
  useEffect(() => {
    if (loaded) resumeInterrupted(papers).then((resumed) => (resumed ? refresh() : undefined)).catch(report)
  }, [loaded])

  useEffect(() => {
    void refresh()
    void refreshPins()
  }, [refresh, refreshPins])

  // While indexing, poll the small summary and refetch the list only when a count changes.
  useEffect(() => {
    if (!working) return
    const timer = setInterval(async () => {
      const state = await api.progress().catch(() => undefined)
      if (!state) return
      setProgress(state)
      if (`${state.total}/${state.searchable}/${state.ready}/${state.failed}` !== seen.current) void refresh()
    }, 2000)
    return () => clearInterval(timer)
  }, [working, refresh])

  async function upload(chosen: File[]) {
    const files = chosen.filter((file) => /\.pdf$/i.test(file.name) || file.type === 'application/pdf')
    if (!files.length) {
      if (chosen.length) report('No PDF files in that selection.')
      return
    }
    const queue = [...files]
    const failures: string[] = []
    let done = 0
    let duplicates = 0
    setNotice('')
    setUploading({ done, total: files.length })
    async function worker() {
      for (let file = queue.shift(); file; file = queue.shift()) {
        try {
          if (file.size > MAX_BYTES) throw new Error('Larger than 50 MB.')
          if (!(await uploadOne(file))) duplicates++
        } catch (error) {
          failures.push(`${file.name}: ${(error as Error).message}`)
        }
        setUploading({ done: ++done, total: files.length })
      }
    }
    await Promise.all(Array.from({ length: parallel() }, worker))
    setUploading(undefined)
    if (duplicates) setNotice(`${duplicates} ${duplicates === 1 ? 'file was' : 'files were'} already in your library.`)
    if (failures.length) {
      const more = failures.length > 6 ? `\n…and ${failures.length - 6} more` : ''
      report(failures.slice(0, 6).join('\n') + more)
    }
    await refresh()
  }

  /** Delete papers and return the ids that are gone. */
  async function remove(ids: string[]): Promise<string[]> {
    const queue = [...ids]
    const gone: string[] = []
    let failure: unknown
    async function worker() {
      for (let id = queue.shift(); id; id = queue.shift()) {
        try {
          await api.remove(id)
          gone.push(id)
        } catch (error) {
          if ((error as Error).cause === 404) gone.push(id)
          else failure = error
        }
      }
    }
    await Promise.all(Array.from({ length: parallel() }, worker))
    if (failure) report(`${ids.length - gone.length} of ${ids.length} papers were not deleted. ${(failure as Error).message}`)
    await Promise.all([refresh(), refreshPins()])
    return gone
  }

  return { remove, papers, pins, progress, uploading, loaded, notice, setNotice, refresh, refreshPins, upload }
}
