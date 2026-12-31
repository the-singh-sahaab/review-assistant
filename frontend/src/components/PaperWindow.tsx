import { useRef, type KeyboardEvent, type PointerEvent } from 'react'
import { FileText, Info, Minus, X } from 'lucide-react'
import { api } from '../api'
import { snap, type PaperWindow as Layout } from '../state/windows'
import type { Paper, Report } from '../types'
import ClearChat from './ClearChat'
import Conversation, { type ConversationProps } from './Conversation'

interface Props extends Pick<ConversationProps, 'pin' | 'pinned'> {
  paper: Paper
  layout: Layout
  order: number
  raise(): void
  change(next: Partial<Layout>): void
  close(): void
  details(): void
  cleared(): void
  report: Report
}

/** A movable, resizable chat about one paper. On phones it fills the screen instead. */
export default function PaperWindow({ paper, layout, order, raise, change, close, details, cleared, report, pin, pinned }: Props) {
  const drag = useRef<{ x: number; y: number; start: Layout; resize: boolean }>()

  function begin(event: PointerEvent, resize: boolean) {
    if (event.button || (!resize && (event.target as HTMLElement).closest('button, a'))) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { x: event.clientX, y: event.clientY, start: layout, resize }
  }
  function move(event: PointerEvent) {
    if (!drag.current) return
    const { x, y, start, resize } = drag.current
    const dx = event.clientX - x
    const dy = event.clientY - y
    change(resize ? { width: start.width + dx, height: start.height + dy } : { x: start.x + dx, y: start.y + dy })
  }
  function end() {
    if (!drag.current) return
    drag.current = undefined
    // Follow the pointer freely while dragging, then settle on the grid.
    change({ x: snap(layout.x), y: snap(layout.y), width: snap(layout.width), height: snap(layout.height) })
  }
  function nudge(event: KeyboardEvent) {
    if (event.target !== event.currentTarget) return
    const by = { ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24] }[event.key]
    if (!by) return
    event.preventDefault()
    change(event.shiftKey
      ? { width: layout.width + by[0], height: layout.height + by[1] }
      : { x: layout.x + by[0], y: layout.y + by[1] })
  }

  return (
    <section
      role="dialog"
      aria-label={`Chat about ${paper.title}`}
      hidden={layout.minimized}
      onPointerDownCapture={raise}
      onFocusCapture={raise}
      style={{ left: layout.x, top: layout.y, width: layout.width, height: layout.height, zIndex: 30 + order }}
      className="fixed flex flex-col overflow-hidden glass-float rounded-lg max-sm:!inset-0 max-sm:!h-auto max-sm:!w-auto max-sm:rounded-none [&[hidden]]:hidden"
    >
      <header
        tabIndex={0}
        aria-label="Move window with the arrow keys, resize with Shift"
        className="pane-title cursor-grab touch-none select-none bg-raised outline-offset-[-2px] active:cursor-grabbing max-sm:cursor-default"
        onPointerDown={(e) => begin(e, false)}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={end}
        onKeyDown={nudge}
      >
        <h2 className="min-w-0 flex-1 truncate" title={paper.title}>{paper.title}</h2>
        <ClearChat thread={paper.id} report={report} cleared={cleared} />
        <a className="icon-btn" href={api.pdf(paper.id)} target="_blank" rel="noreferrer" title="Open PDF" aria-label="Open PDF">
          <FileText size={16} />
        </a>
        <button className="icon-btn" title="Paper details" aria-label="Paper details" onClick={details}>
          <Info size={16} />
        </button>
        <button className="icon-btn" title="Minimise" aria-label="Minimise" onClick={() => change({ minimized: true })}>
          <Minus size={16} />
        </button>
        <button className="icon-btn" title="Close. The chat is kept." aria-label="Close" onClick={close}>
          <X size={16} />
        </button>
      </header>
      <div className="min-h-0 flex-1">
        <Conversation
          thread={paper.id}
          placeholder="Ask about this paper"
          blocked={
            paper.searchable ? undefined : paper.index_error || 'Reading this paper. You can ask in a few seconds.'
          }
          intro={
            <div className="space-y-1">
              <p className="text-title font-semibold">{paper.title}</p>
              <p className="text-small text-faint">
                {[paper.author, paper.year, `${paper.pages} pages`].filter(Boolean).join(', ')}
              </p>
            </div>
          }
          suggestions={['What did this paper find?', 'How was the study done?', 'What are its limitations?', 'Show the main figure']}
          pin={pin}
          pinned={pinned}
        />
      </div>
      <div
        aria-hidden
        className="absolute bottom-0 right-0 h-4 w-4 cursor-nwse-resize touch-none max-sm:hidden"
        onPointerDown={(e) => begin(e, true)}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={end}
      >
        <i className="absolute bottom-1 right-1 h-2 w-2 border-b-2 border-r-2 border-edge" />
      </div>
    </section>
  )
}
