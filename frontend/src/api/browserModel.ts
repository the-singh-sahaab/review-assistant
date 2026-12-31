import { useSyncExternalStore } from 'react'
// Static import for the same CDN reason as in Account.tsx (no dynamic chunks).
import { CreateMLCEngine, type MLCEngine } from '@mlc-ai/web-llm'
import { API_BASE, accessToken, tab } from './index'

export const browserName = 'Browser · Qwen 2.5 1.5B'

export interface BrowserModel {
  phase: 'idle' | 'loading' | 'ready' | 'failed'
  percent: number
  error: string
}

let state: BrowserModel = { phase: 'idle', percent: 0, error: '' }
let engine: MLCEngine | undefined
let socket: WebSocket | undefined
let preparing: Promise<void> | undefined
// undefined until the server has said which model answers
let needed: boolean | undefined
const listeners = new Set<() => void>()

function update(change: Partial<BrowserModel>) {
  state = { ...state, ...change }
  listeners.forEach((notify) => notify())
}
function subscribe(notify: () => void) {
  listeners.add(notify)
  return () => void listeners.delete(notify)
}
export const useBrowserModel = () => useSyncExternalStore(subscribe, () => state)

async function loadEngine() {
  const gpu = (navigator as { gpu?: { requestAdapter(): Promise<{ features: Set<string> } | null> } }).gpu
  const adapter = await gpu?.requestAdapter()
  if (!adapter) throw new Error('This browser cannot run the AI model. Open LitFlow in Chrome or Edge on a computer.')
  await navigator.storage?.persist?.().catch(() => false)
  // Older graphics chips lack 16-bit shaders and need the slightly larger build.
  const precision = adapter.features.has('shader-f16') ? 'q4f16_1' : 'q4f32_1'
  return CreateMLCEngine(`Qwen2.5-1.5B-Instruct-${precision}-MLC`, {
    initProgressCallback: ({ progress }) => update({ percent: Math.round(progress * 100) }),
  }, { context_window_size: 8192 })
}

/** The server builds each prompt and sends it here over this socket to be answered. */
function openRelay() {
  const url = API_BASE
    ? `${API_BASE.replace(/^http/, 'ws')}/inference`
    : `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/inference`
  const ws = new WebSocket(url)
  return new Promise<void>((resolve, reject) => {
    ws.onopen = () => ws.send(JSON.stringify({ token: accessToken, tab }))
    ws.onclose = () => reject(new Error("Can't reach the backend. Please try again later."))
    ws.onmessage = async (event) => {
      const { id, ready, messages, schema } = JSON.parse(event.data)
      if (ready) {
        socket = ws
        return resolve()
      }
      try {
        const stream = await engine!.chat.completions.create({
          messages, temperature: 0.1, max_tokens: 1200, stream: true,
          ...(schema ? { response_format: { type: 'json_object' as const, schema: JSON.stringify(schema) } } : {}),
        })
        for await (const chunk of stream) {
          const token = chunk.choices[0]?.delta.content
          if (token) ws.send(JSON.stringify({ id, token }))
        }
        ws.send(JSON.stringify({ id, done: true }))
      } catch {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ id, error: true }))
      }
    }
  })
}

const connected = () => !!engine && socket?.readyState === WebSocket.OPEN

/** Download the model if needed and connect it. Safe to call again at any time. */
export function prepareBrowser(): Promise<void> {
  if (connected()) return Promise.resolve()
  preparing ??= (async () => {
    try {
      if (!engine) {
        update({ phase: 'loading', percent: 0, error: '' })
        engine = await loadEngine()
      }
      // A free server drops this connection when it sleeps, and may still be waking up.
      await openRelay().catch(async () => {
        await new Promise((resolve) => setTimeout(resolve, 5000))
        await openRelay()
      })
      update({ phase: 'ready', percent: 100, error: '' })
    } catch (error) {
      update({ phase: 'failed', error: (error as Error).message })
      throw error
    } finally {
      preparing = undefined
    }
  })()
  return preparing
}

/** Say whether answers come from this browser, and if so start fetching the model early. */
export function answerInBrowser(chosen: boolean) {
  needed = chosen
  const network = (navigator as { connection?: { saveData?: boolean; type?: string } }).connection
  // 1 GB must not go over someone's mobile data unasked: there it waits for the first question.
  if (chosen && state.phase === 'idle' && !network?.saveData && network?.type !== 'cellular')
    prepareBrowser().catch(() => undefined)
}

/** Hold a question until the model can answer it, reporting progress meanwhile. */
export async function modelReady(signal: AbortSignal, report: (status: string) => void) {
  // Local installs have no access token and never answer in the browser.
  for (let waited = 0; accessToken && needed === undefined && waited < 60 && !signal.aborted; waited++) {
    report('Connecting')
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  if (!needed || connected()) return
  const tell = () => report(state.phase === 'loading' ? `Getting the AI model ready, ${state.percent}%. Your question is next` : 'Connecting')
  const stopListening = subscribe(tell)
  const ready = prepareBrowser()
  tell()
  try {
    await Promise.race([
      ready,
      new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('Stopped.')), { once: true })),
    ])
  } finally {
    stopListening()
  }
}
