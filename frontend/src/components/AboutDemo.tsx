import { credits, recordedBy } from '../api/demo'
import Dialog from './Dialog'

export const DEMO_HASH = '#demo'

export function leaveDemo() {
  history.replaceState(null, '', location.pathname)
  location.reload()
}

/** What the demo is, and the credit its CC BY papers require. */
export default function AboutDemo({ close }: { close(): void }) {
  return (
    <Dialog title="About this demo" close={close}>
      <div className="space-y-6 p-6">
        <div className="space-y-2 text-dim">
          <p>This is the real interface on six open-access papers. The answers, figures and draft were produced by LitFlow with <code>{recordedBy()}</code> running on a laptop, and are replayed here without editing. The times shown are the original ones.</p>
          <p>The questions were chosen in advance. Answers from a small local model can be wrong, so follow the citations to check them.</p>
          <p>Notes and draft edits you make here disappear when you leave.</p>
        </div>
        <section className="space-y-2">
          <h3 className="font-semibold">Sample papers</h3>
          <ul className="space-y-4 text-small">
            {credits().map(({ id, title, authors, doi }) => (
              <li key={id}>
                <a className="text-ink hover:text-mark" href={`https://doi.org/${doi}`} target="_blank" rel="noreferrer">{title}</a>
                <p className="text-faint">{authors}</p>
              </li>
            ))}
          </ul>
          <p className="text-small text-faint">
            Shared unchanged, with some figures cropped from their pages, under <a className="underline hover:text-ink" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a>.
          </p>
        </section>
        <div className="flex flex-wrap items-center gap-6">
          <button className="btn btn-main" onClick={leaveDemo}>Leave the demo</button>
          <a className="text-btn" href="https://github.com/the-singh-sahaab/review-assistant" target="_blank" rel="noreferrer">Source code</a>
        </div>
      </div>
    </Dialog>
  )
}
