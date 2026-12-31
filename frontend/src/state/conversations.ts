import { useEffect, useSyncExternalStore } from 'react'
import { api, type Ask } from '../api'
import { modelReady } from '../api/browserModel'
import type { Message, Thread } from '../types'

export interface Conversation {
  messages: Message[]
  loading: boolean
  busy: boolean
  error: string
}

/**
 * Conversations live outside the component tree. Closing or minimising a paper window must not
 * cancel its answer, and reopening it must show the same thread at once.
 */
const EMPTY: Conversation = { messages: [], loading: true, busy: false, error: '' }
const threads = new Map<Thread, Conversation>()
const requests = new Map<Thread, AbortController>()
const listeners = new Set<() => void>()

function update(thread: Thread, change: Partial<Conversation>) {
  threads.set(thread, { ...(threads.get(thread) ?? EMPTY), ...change })
  listeners.forEach((notify) => notify())
}

export async function load(thread: Thread) {
  update(thread, { loading: true, error: '' })
  try {
    update(thread, { messages: await api.history(thread), loading: false })
  } catch {
    update(thread, { loading: false, error: 'Could not load this conversation.' })
  }
}

/** After an outage, load again whatever could not be loaded during it. */
export function reloadFailed() {
  for (const [thread, { error }] of threads) if (error) void load(thread)
}

export async function send(thread: Thread, ask: Ask) {
  const current = threads.get(thread) ?? EMPTY
  if (current.busy || current.loading) return
  const controller = new AbortController()
  requests.set(thread, controller)
  const before: Message[] = [...current.messages, { role: 'user', content: ask.question }]
  let reply: Message = { role: 'assistant', content: '' }
  let frame = 0
  const show = () => {
    frame = 0
    update(thread, { messages: [...before, reply] })
  }
  update(thread, { busy: true, messages: [...before, reply] })
  try {
    // Finding figures needs no language model, so it works before the download has finished.
    if (ask.mode !== 'figure') {
      await modelReady(controller.signal, (status) => {
        reply = { ...reply, status }
        show()
      })
    }
    await api.chat(thread, ask, controller.signal, ({ token, ...rest }) => {
      reply = { ...reply, ...rest, content: reply.content + (token ?? '') }
      // Tokens can arrive faster than the screen refreshes; draw once per frame.
      frame ||= requestAnimationFrame(show)
    })
  } catch (error) {
    reply = { ...reply, error: controller.signal.aborted ? 'Stopped.' : (error as Error).message }
  }
  cancelAnimationFrame(frame)
  requests.delete(thread)
  update(thread, { busy: false, messages: [...before, reply] })
}

export const stop = (thread: Thread) => requests.get(thread)?.abort()

export async function clear(thread: Thread) {
  await api.clearHistory(thread)
  update(thread, { messages: [], error: '' })
}

export function forget(thread: Thread) {
  stop(thread)
  threads.delete(thread)
}

export function useConversation(thread: Thread): Conversation {
  const conversation = useSyncExternalStore(
    (notify) => {
      listeners.add(notify)
      return () => listeners.delete(notify)
    },
    () => threads.get(thread) ?? EMPTY,
  )
  useEffect(() => {
    if (!threads.has(thread)) void load(thread)
  }, [thread])
  return conversation
}
