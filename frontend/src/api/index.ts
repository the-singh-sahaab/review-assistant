import type { ChatEvent, Figure, Health, Message, Metadata, Mode, Note, Paper, Pin, Progress, Thread } from '../types'
import { demoApi, loadRecording } from './demo'

// Empty for same-origin hosting; set at build time when the API lives on another domain.
export const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

export const tab = crypto.randomUUID()
export let accessToken = ''
export function authorize(token: string) {
  accessToken = token
}

export const OFFLINE = 'offline'

async function request(path: string, method = 'GET', body?: unknown, signal?: AbortSignal) {
  const form = body instanceof FormData
  const doFetch = () => fetch(API_BASE + '/api' + path, {
    method,
    signal,
    headers: {
      ...(body && !form ? { 'Content-Type': 'application/json' } : {}),
      ...(accessToken ? { Authorization: `Bearer ${accessToken}`, 'X-Tab': tab } : {}),
    },
    body: form ? body : JSON.stringify(body),
  })
  let response
  for (let attempt = 1; ; attempt++) {
    try {
      response = await doFetch()
      break
    } catch (e) {
      // Reads are safe to retry: free servers drop connections while waking/restarting.
      if (method !== 'GET' || signal?.aborted || attempt === 3) {
        // fetch reports every network failure as a bare TypeError.
        throw e instanceof TypeError
          ? new Error("Can't reach the backend. Please try again later.", { cause: OFFLINE }) : e
      }
      await new Promise(resolve => setTimeout(resolve, attempt * 3000))
    }
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(
      typeof data?.detail === 'string'
        ? data.detail
        : (data?.detail?.[0]?.msg ?? `Server error (${response.status})`),
      { cause: response.status },
    )
  }
  return response
}

async function json<T>(path: string, method?: string, body?: unknown): Promise<T> {
  const response = await request(path, method, body)
  return response.json()
}

const server = {
  session: () => json<{user:string}>('/session','POST'),
  logout: (): Promise<unknown> => request('/session','DELETE'),
  savedDraft: () => json<{content:string}>('/draft'),
  saveDraft: (content:string): Promise<unknown> => request('/draft','PUT',{content}),
  health: () => json<Health>('/health'),
  selectModel: (model: string) => json<Health>('/model', 'PUT', { model }),
  async install(model: string, signal: AbortSignal, progress: (value: number) => void) {
    const response = await request('/model/install', 'POST', { model }, signal)
    await events<{ progress: number }>(response, (event) => progress(event.progress))
  },
  papers: () => json<Paper[]>('/papers'),
  progress: () => json<Progress>('/papers/progress'),
  upload(file: File) {
    const data = new FormData()
    data.append('file', file)
    return json<Paper>('/papers', 'POST', data)
  },
  update: (id: string, data: Metadata) => json<Paper>(`/papers/${id}`, 'PUT', data),
  reindex: (id: string) => json<Paper>(`/papers/${id}/reindex`, 'POST'),
  remove: (id: string): Promise<unknown> => request(`/papers/${id}`, 'DELETE'),
  pdf: (id: string, page = 1) => `${API_BASE}/api/papers/${id}/pdf#page=${page}`,
  figure: (id: string, index: number) => `${API_BASE}/api/papers/${id}/figures/${index}`,
  threads: () => json<Thread[]>('/chat/threads'),
  history: (thread: Thread) => json<Message[]>(`/chat/${thread}/history`),
  clearHistory: (thread: Thread): Promise<unknown> => request(`/chat/${thread}/history`, 'DELETE'),
  pins: () => json<Pin[]>('/pins'),
  savePin: (note: Note, id?: string) => json<Pin>(id ? `/pins/${id}` : '/pins', id ? 'PUT' : 'POST', note),
  unpin: (id: string): Promise<unknown> => request(`/pins/${id}`, 'DELETE'),
  async draft(focus: string, signal: AbortSignal, receive: (event: DraftEvent) => void) {
    await events<DraftEvent>(await request('/draft', 'POST', { focus }, signal), receive)
  },
  async chat(thread: Thread, question: Ask, signal: AbortSignal, receive: (event: ChatEvent) => void) {
    await events<ChatEvent>(await request(`/chat/${thread}`, 'POST', question, signal), receive)
  },
}

export type Api = typeof server
/** Everything the interface asks for goes through here, so the demo only has to swap this object. */
export let api: Api = server
export let demo = false

export async function openDemo() {
  await loadRecording()
  api = demoApi
  demo = true
}

export interface Ask {
  question: string
  mode?: Mode
  figure?: Pick<Figure, 'paper_id' | 'index'>
}
export interface DraftEvent {
  text?: string
  progress?: number
  total?: number
}

async function events<T>(response: Response, receive: (event: T) => void) {
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  // An SSE event can span network reads, including in the middle of a UTF-8 token.
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) throw new Error('Connection interrupted. Please try again.')
    const events = (buffer + value).split('\n\n')
    buffer = events.pop()!
    for (const raw of events) {
      if (!raw.startsWith('data: ')) continue
      const event: T & { error?: string; done?: boolean } = JSON.parse(raw.slice(6))
      if (event.error) throw new Error(event.error)
      if (event.done) return
      receive(event)
    }
  }
}
