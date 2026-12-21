import type { ChatEvent, Grid, Health, Message, Metadata, Mode, Note, Paper, Pin } from '../types'

// Empty for same-origin hosting; set at build time when the API lives on another domain.
export const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

export const tab = crypto.randomUUID()
export let accessToken = ''
export function authorize(token: string) {
  accessToken = token
}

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
      if (method !== 'GET' || signal?.aborted || attempt === 3) throw e
      await new Promise(resolve => setTimeout(resolve, attempt * 3000))
    }
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(
      typeof data?.detail === 'string'
        ? data.detail
        : (data?.detail?.[0]?.msg ?? `Server error (${response.status})`),
    )
  }
  return response
}

async function json<T>(path: string, method?: string, body?: unknown): Promise<T> {
  const response = await request(path, method, body)
  return response.json()
}

export const api = {
  session: () => json<{user:string}>('/session','POST'),
  logout: () => request('/session','DELETE'),
  savedDraft: () => json<{content:string}>('/draft'),
  saveDraft: (content:string) => request('/draft','PUT',{content}),
  health: () => json<Health>('/health'),
  selectModel: (model: string) => json<Health>('/model', 'PUT', { model }),
  async install(model: string, signal: AbortSignal, progress: (value: number) => void) {
    const response = await request('/model/install', 'POST', { model }, signal)
    await events<{ progress: number }>(response, (event) => progress(event.progress))
  },
  papers: () => json<Paper[]>('/papers'),
  timeline: () => json<Paper[]>('/papers/timeline'),
  upload(file: File) {
    const data = new FormData()
    data.append('file', file)
    return json<Paper>('/papers', 'POST', data)
  },
  update: (id: string, data: Metadata) => json<Paper>(`/papers/${id}`, 'PUT', data),
  reindex: (id: string) => json<Paper>(`/papers/${id}/reindex`, 'POST'),
  remove: (id: string) => request(`/papers/${id}`, 'DELETE'),
  pdf: (id: string, page = 1) => `${API_BASE}/api/papers/${id}/pdf#page=${page}`,
  figure: (id: string, index: number) => `${API_BASE}/api/papers/${id}/figures/${index}`,
  history: (id: string) => json<Message[]>(`/chat/${id}/history`),
  clearHistory: (id: string) => request(`/chat/${id}/history`, 'DELETE'),
  pins: () => json<Pin[]>('/pins'),
  savePin: (note: Note, id?: string) => json<Pin>(id ? `/pins/${id}` : '/pins', id ? 'PUT' : 'POST', note),
  unpin: (id: string) => request(`/pins/${id}`, 'DELETE'),
  table: () => json<Grid>('/table'),
  add: (names: string[]) =>
    json<Grid>(
      '/table/columns',
      'POST',
      names.map((name) => ({ name })),
    ),
  drop: (id: number) => json<Grid>(`/table/columns/${id}`, 'DELETE'),
  edit: (id: string, column: number, value: string) =>
    json<Grid>(`/table/cells/${id}/${column}`, 'PUT', { value }),
  extract: (id: string) => json<Grid>(`/table/extract/${id}`, 'POST'),
  draft: (focus: string) => json<{ draft: string }>('/draft', 'POST', { focus }),
}

export async function chat(
  paper: Paper | undefined,
  question: string,
  history: Message[],
  signal: AbortSignal,
  receive: (event: ChatEvent) => void,
  mode: Mode = 'auto',
) {
  const response = await request(
    paper ? `/chat/${paper.id}` : '/chat',
    'POST',
    {
      question,
      mode,
      history: paper
        ? undefined
        : history
            .filter((m) => !m.error && m.content.trim())
            .slice(-4)
            .map(({ role, content }) => ({ role, content: content.slice(0, 4000) })),
    },
    signal,
  )
  return events(response, receive)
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
