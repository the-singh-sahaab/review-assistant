import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import { api } from '../api'
import type { Health } from '../types'

export interface ModelControls {
  health?: Health
  switching: boolean
  selectModel(model: string): void
}

export function ModelPicker({ health, switching, selectModel }: ModelControls) {
  if (!health || !health.models.length) return null
  return (
    <select
      aria-label="Active local model"
      className="model-picker"
      value={health.model}
      disabled={switching}
      onChange={(event) => selectModel(event.target.value)}
    >
      {health.state === 'missing' && (
        <option disabled value={health.model}>
          Choose a model
        </option>
      )}
      {health.models.map((name) => (
        <option key={name} value={name}>
          {name}
        </option>
      ))}
    </select>
  )
}

export function ModelDownloads({ health, refresh }: { health: Health; refresh(): void }) {
  const [pending, setPending] = useState('')
  const [progress, setProgress] = useState(0)
  const [notice, setNotice] = useState('')
  const controller = useRef<AbortController>()
  useEffect(() => () => controller.current?.abort(), [])

  async function install(model: string) {
    const request = new AbortController()
    controller.current = request
    setPending(model)
    setNotice('')
    setProgress(0)
    try {
      await api.install(model, request.signal, setProgress)
      setNotice(`${model} installed. Choose it in the model list above.`)
      refresh()
    } catch (error) {
      setNotice(request.signal.aborted ? 'Download canceled.' : (error as Error).message)
    } finally {
      setPending('')
    }
  }

  return (
    <div className="space-y-3">
      {Object.keys(health.downloads).length > 0 && (
        <>
          <strong>More models</strong>
          <p className="text-muted text-sm">
            Ollama downloads the weights once. Keep this window open until the download finishes.
          </p>
          {Object.entries(health.downloads).map(([id, title]) => (
            <div className="surface flex items-center justify-between gap-3 p-3" key={id}>
              <div>
                {title}
                <div className="text-muted text-xs">{id}</div>
              </div>
              {pending === id ? (
                <button className="secondary" onClick={() => controller.current?.abort()}>
                  Cancel · {progress}%
                </button>
              ) : (
                <button className="secondary" disabled={!!pending} onClick={() => install(id)}>
                  <Download size={14} /> Download
                </button>
              )}
            </div>
          ))}
        </>
      )}
      {notice && (
        <p role="status" className="text-accent">
          {notice}
        </p>
      )}
      <p className="text-muted text-sm">
        Other local models, including <code>inkling-2-mini</code>, appear here once installed on your server.
      </p>
    </div>
  )
}
