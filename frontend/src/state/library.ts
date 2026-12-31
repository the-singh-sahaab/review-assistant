import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { Paper, Pin, Progress, Report } from '../types'

const PARALLEL_UPLOADS = 4
const MAX_BYTES = 50 * 1024 * 1024

export const unfinished = (p?: Progress) => !!p && p.ready + p.failed < p.total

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
    } catch (error) {
      report(error)
    } finally {
      setLoaded(true)
    }
  }, [report])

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
          await api.upload(file)
        } catch (error) {
          if ((error as Error).cause === 409) duplicates++
          else failures.push(`${file.name}: ${(error as Error).message}`)
        }
        setUploading({ done: ++done, total: files.length })
      }
    }
    await Promise.all(Array.from({ length: PARALLEL_UPLOADS }, worker))
    setUploading(undefined)
    if (duplicates) setNotice(`${duplicates} ${duplicates === 1 ? 'file was' : 'files were'} already in your library.`)
    if (failures.length) {
      const more = failures.length > 6 ? `\n…and ${failures.length - 6} more` : ''
      report(failures.slice(0, 6).join('\n') + more)
    }
    await refresh()
  }

  return { papers, pins, progress, uploading, loaded, notice, setNotice, refresh, refreshPins, upload }
}
