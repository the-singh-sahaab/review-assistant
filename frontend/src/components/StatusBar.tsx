import { demo } from '../api'
import type { Health, Paper, Progress } from '../types'
import { browserName, useBrowserModel, type BrowserModel } from '../api/browserModel'
import { unfinished } from '../state/library'

function modelState(health: Health | undefined, checked: boolean, switching: boolean, browser: BrowserModel) {
  if (demo) return { text: 'Demo with saved answers. About and credits', dot: 'bg-mark' }
  if (switching) return { text: 'Switching model', dot: 'bg-mark' }
  if (!checked) return { text: 'Connecting', dot: 'bg-faint' }
  if (!health || health.state === 'offline') return { text: health ? 'Model server offline' : "Can't reach the backend", dot: 'bg-bad' }
  if (health.state === 'missing') return { text: 'Choose a model', dot: 'bg-bad' }
  if (health.pilot && health.model === browserName) {
    if (browser.phase === 'loading') return { text: `Getting the AI model ready, ${browser.percent}%`, dot: 'bg-mark' }
    if (browser.phase === 'failed') return { text: 'AI model unavailable', dot: 'bg-bad' }
    if (browser.phase === 'idle') return { text: 'AI model loads with your first question', dot: 'bg-faint' }
    return { text: 'AI model ready', dot: 'bg-good' }
  }
  if (health.loaded && health.gpu != null && health.gpu < 100) return { text: `${health.model}, ${health.gpu}% on GPU`, dot: 'bg-mark' }
  return { text: health.model, dot: health.loaded === false && !health.pilot ? 'bg-faint' : 'bg-good' }
}

export default function StatusBar({ health, checked, switching, progress, uploading, minimized, restore, settings }: {
  health?: Health
  checked: boolean
  switching: boolean
  progress?: Progress
  uploading?: { done: number; total: number }
  minimized: Paper[]
  restore(paper: Paper): void
  settings(): void
}) {
  const model = modelState(health, checked, switching, useBrowserModel())
  const reading = progress && progress.searchable + progress.failed < progress.total
  const done = progress && (reading ? progress.searchable : progress.ready)
  return (
    <footer className="flex h-8 shrink-0 items-center gap-4 overflow-hidden px-6 text-caption text-faint">
      <button className="flex min-w-0 shrink-0 items-center gap-2 hover:text-ink" title="Model settings" onClick={settings}>
        <i className={`h-2 w-2 rounded-full ${model.dot}`} /> <span className="truncate">{model.text}</span>
      </button>
      <div role="status" className="flex min-w-0 items-center gap-2">
        {uploading ? <span>Adding {uploading.done} of {uploading.total}</span>
          : unfinished(progress) && (
            <>
              <span className="whitespace-nowrap">{reading ? 'Reading papers' : 'Finding figures'}, {done} of {progress!.total}</span>
              <span className="h-1 w-20 overflow-hidden rounded bg-hover max-sm:hidden">
                <i className="block h-full bg-mark transition-[width]" style={{ width: `${(100 * done!) / progress!.total}%` }} />
              </span>
            </>
          )}
      </div>
      <div className="ml-auto flex min-w-0 gap-1 overflow-x-auto">
        {minimized.map((paper) => (
          <button key={paper.id} className="max-w-40 truncate rounded bg-hover px-2 hover:text-ink" title={`Restore ${paper.title}`} onClick={() => restore(paper)}>
            {paper.title}
          </button>
        ))}
      </div>
    </footer>
  )
}
