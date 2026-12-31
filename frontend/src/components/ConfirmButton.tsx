import { useState, type ReactNode } from 'react'

/** Two-step button for actions that cannot be undone. Moving away cancels. */
export default function ConfirmButton({ question, act, children }: {
  question: string
  act(): void
  children(ask: () => void): ReactNode
}) {
  const [asking, setAsking] = useState(false)
  if (!asking) return children(() => setAsking(true))
  return (
    <button
      type="button"
      autoFocus
      className="h-8 shrink-0 rounded bg-bad px-2 text-caption font-semibold text-black"
      onBlur={() => setAsking(false)}
      onClick={() => {
        setAsking(false)
        act()
      }}
    >
      {question}
    </button>
  )
}
