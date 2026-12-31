import { demo } from '../api'
import { useEffect, useState } from 'react'

export interface PaperWindow {
  id: string
  x: number
  y: number
  width: number
  height: number
  minimized: boolean
}

const KEY = 'litflow-windows'
const SIZE = { width: 448, height: 584 }

function restore(): PaperWindow[] {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || '[]')
    return Array.isArray(saved) ? saved : []
  } catch {
    return []
  }
}

const GRID = 8
export const snap = (value: number) => Math.round(value / GRID) * GRID

/** Keep the title bar reachable after a resize or on a smaller screen. */
export function fit(w: PaperWindow): PaperWindow {
  const width = Math.min(Math.max(320, w.width), innerWidth - 16)
  const height = Math.min(Math.max(304, w.height), innerHeight - 48)
  return {
    ...w,
    width,
    height,
    x: Math.min(Math.max(8, w.x), innerWidth - width - 8),
    y: Math.min(Math.max(8, w.y), innerHeight - height - 40),
  }
}

/** Open paper windows, back to front. Layout is remembered on this device. */
export function useWindows() {
  const [windows, setWindows] = useState<PaperWindow[]>(() => restore().map(fit))
  useEffect(() => {
    if (!demo) localStorage.setItem(KEY, JSON.stringify(windows))
  }, [windows])
  useEffect(() => {
    const refit = () => setWindows((all) => all.map(fit))
    addEventListener('resize', refit)
    return () => removeEventListener('resize', refit)
  }, [])

  /** `inset` keeps a new window clear of a panel docked on the right. */
  function open(id: string, inset = 0) {
    setWindows((all) => {
      const existing = all.find((w) => w.id === id)
      const step = (all.length % 6) * 32
      const opened = existing ?? {
        id,
        ...SIZE,
        x: innerWidth - inset - SIZE.width - 32 - step,
        y: 64 + step,
        minimized: false,
      }
      return [...all.filter((w) => w.id !== id), fit({ ...opened, minimized: false })]
    })
  }
  function raise(id: string) {
    setWindows((all) => (all.at(-1)?.id === id ? all : [...all.filter((w) => w.id !== id), all.find((w) => w.id === id)!]))
  }
  const change = (id: string, next: Partial<PaperWindow>) =>
    setWindows((all) => all.map((w) => (w.id === id ? fit({ ...w, ...next }) : w)))
  const close = (id: string) => setWindows((all) => all.filter((w) => w.id !== id))
  return { windows, open, raise, change, close }
}
