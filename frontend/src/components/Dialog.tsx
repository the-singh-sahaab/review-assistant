import { useEffect, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'

export default function Dialog({
  title,
  close,
  wide,
  children,
}: {
  title: string
  close(): void
  wide?: boolean
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const node = ref.current!
    node.showModal()
    return () => node.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => e.target === e.currentTarget && close()}
      className={`m-auto max-h-[90dvh] w-[calc(100vw-24px)] glass-float rounded-lg p-0 text-ink ${wide ? 'max-w-5xl' : 'max-w-lg'}`}
    >
      <header className="pane-title sticky top-0 z-10 bg-solid text-lead">
        <h2 className="min-w-0 flex-1 truncate">{title}</h2>
        <button className="icon-btn" aria-label="Close" onClick={close}>
          <X size={16} />
        </button>
      </header>
      {children}
    </dialog>
  )
}
