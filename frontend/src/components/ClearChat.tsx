import { useState } from 'react'
import { Trash2 } from 'lucide-react'
import { clear, useConversation } from '../state/conversations'
import type { Report, Thread } from '../types'

/** Two-step button: a saved conversation cannot be recovered once cleared. */
export default function ClearChat({ thread, report, cleared }: { thread: Thread; report: Report; cleared?(): void }) {
  const { messages, busy } = useConversation(thread)
  const [asking, setAsking] = useState(false)
  if (!messages.length) return null
  if (!asking)
    return (
      <button className="icon-btn" disabled={busy} title="Clear this chat" aria-label="Clear this chat" onClick={() => setAsking(true)}>
        <Trash2 size={16} />
      </button>
    )
  return (
    <button
      autoFocus
      className="h-8 shrink-0 rounded bg-bad px-2 text-caption font-semibold text-black"
      onBlur={() => setAsking(false)}
      onClick={() => {
        setAsking(false)
        clear(thread).then(cleared).catch(report)
      }}
    >
      Clear chat?
    </button>
  )
}
