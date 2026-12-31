import { Trash2 } from 'lucide-react'
import { clear, useConversation } from '../state/conversations'
import type { Report, Thread } from '../types'
import ConfirmButton from './ConfirmButton'

export default function ClearChat({ thread, report, cleared }: { thread: Thread; report: Report; cleared?(): void }) {
  const { messages, busy } = useConversation(thread)
  if (!messages.length) return null
  return (
    <ConfirmButton question="Clear chat?" act={() => void clear(thread).then(cleared).catch(report)}>
      {(ask) => (
        <button className="icon-btn" disabled={busy} title="Clear this chat" aria-label="Clear this chat" onClick={ask}>
          <Trash2 size={16} />
        </button>
      )}
    </ConfirmButton>
  )
}
