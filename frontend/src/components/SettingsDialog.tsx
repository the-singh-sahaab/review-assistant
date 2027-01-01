import { useEffect, useRef, useState } from 'react'
import { Download, Eye } from 'lucide-react'
import { api } from '../api'
import { browserName, prepareBrowser, useBrowserModel } from '../api/browserModel'
import type { Health } from '../types'
import type { Profile } from './Account'
import Dialog from './Dialog'

interface Props {
  health?: Health
  switching: boolean
  selectModel(name: string): void
  refresh(): void
  profile?: Profile
  close(): void
}

function Downloads({ health, refresh }: { health: Health; refresh(): void }) {
  const [active, setActive] = useState<{ model: string; progress: number }>()
  const [notice, setNotice] = useState('')
  const request = useRef<AbortController>()
  useEffect(() => () => request.current?.abort(), [])
  const models = Object.entries(health.downloads)
  if (!models.length) return null
  async function install(model: string) {
    request.current = new AbortController()
    setNotice('')
    setActive({ model, progress: 0 })
    try {
      await api.install(model, request.current.signal, (progress) => setActive({ model, progress }))
      refresh()
    } catch (error) {
      setNotice(request.current.signal.aborted ? 'Download cancelled.' : (error as Error).message)
    } finally {
      setActive(undefined)
    }
  }
  return (
    <section className="space-y-2">
      <h3 className="font-semibold">Add a model</h3>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {models.map(([id, title]) => (
          <li key={id} className="flex items-center gap-4 p-4">
            <span className="min-w-0 flex-1 text-small">{title}</span>
            {active?.model === id ? (
              <button className="btn" onClick={() => request.current?.abort()}>Cancel, {active.progress}%</button>
            ) : (
              <button className="btn" disabled={!!active} onClick={() => void install(id)}><Download size={16} /> Get</button>
            )}
          </li>
        ))}
      </ul>
      {active && <p className="text-small text-faint">Keep this window open until the download finishes.</p>}
      {notice && <p role="status" className="text-small text-bad">{notice}</p>}
    </section>
  )
}

export default function SettingsDialog({ health, switching, selectModel, refresh, profile, close }: Props) {
  const browser = useBrowserModel()
  return (
    <Dialog title="Settings" close={close}>
      <div className="space-y-6 p-6">
        {profile && (
          <section className="flex flex-wrap items-center gap-4">
            <p className="min-w-0 flex-1"><strong>{profile.name}</strong><br /><span className="text-dim">{profile.email}</span></p>
            <button className="text-btn" onClick={profile.edit}>Edit name</button>
            <button className="text-btn" onClick={profile.logout}>Sign out</button>
          </section>
        )}
        {!health || health.state === 'offline' ? (
          <section className="space-y-4">
            <h3 className="font-semibold">The model server is not running</h3>
            <p className="text-dim">Start Ollama, then check again. Its address is set by <code>LOCAL_LLM_BASE_URL</code> in <code>.env</code>.</p>
            <button className="btn" onClick={refresh}>Check again</button>
          </section>
        ) : (
          <>
            <fieldset disabled={switching} className="space-y-2">
              <legend className="mb-2 font-semibold">Answer model</legend>
              <div className="divide-y divide-line rounded-lg border border-line">
                {health.models.map((name) => (
                  <label key={name} className="flex cursor-pointer items-center gap-4 p-4 hover:bg-raised">
                    <input type="radio" name="model" className="accent-mark" checked={health.model === name} onChange={() => selectModel(name)} />
                    <span className="min-w-0 flex-1 truncate font-mono text-small">{name}</span>
                    {health.vision_models?.includes(name) && <span className="flex items-center gap-2 text-caption text-dim"><Eye size={16} /> Sees figures</span>}
                  </label>
                ))}
                {!health.models.length && <p className="p-4 text-dim">No model is installed yet. Add one below.</p>}
              </div>
              {health.loaded && health.gpu != null && health.gpu < 100 && (
                <p className="text-small text-mark">Only {health.gpu}% of this model fits on your GPU, so answers will be slow. A smaller model will respond much faster.</p>
              )}
            </fieldset>
            {profile && health.model === browserName && (
              <div className="space-y-2 text-small text-dim">
                <p>This model runs on your own graphics card. The first visit downloads about 1 GB; later visits reuse it.</p>
                {browser.phase === 'failed' && <>
                  <p className="text-bad">{browser.error}</p>
                  <button className="btn" onClick={() => void prepareBrowser().catch(() => undefined)}>Try again</button>
                </>}
              </div>
            )}
            {!health.pilot && (
              <section className="space-y-2">
                <h3 className="font-semibold">What else runs here</h3>
                <dl className="grid grid-cols-[120px_1fr] gap-y-2 text-small">
                  <dt className="text-faint">Text search</dt>
                  <dd>{health.embeddings ? `${health.search_model}, ready` : <span className="text-bad">{health.search_problem}</span>}</dd>
                  <dt className="text-faint">Image search</dt>
                  <dd>{health.images ? 'SigLIP 384, ready' : <span className="text-dim">Captions only. Run python -m backend.setup_models for image search.</span>}</dd>
                  <dt className="text-faint">Explains figures</dt>
                  <dd className={health.vision ? 'font-mono' : 'text-dim'}>{health.vision ?? 'No installed model can see images'}</dd>
                </dl>
              </section>
            )}
            {!profile && <Downloads health={health} refresh={refresh} />}
          </>
        )}
      </div>
    </Dialog>
  )
}
