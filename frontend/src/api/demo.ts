import type { ChatEvent, Message, Note, Paper, Pin, Thread } from '../types'
import { openFilesFromMemory } from './demoFiles'
import type { Api, Ask } from './index'

/** The recording made by backend/build_demo.py. */
interface Recording {
  papers: Paper[]
  credits: Credit[]
  pins: Pin[]
  answers: Record<Thread, (Ask & { message: Message })[]>
  draft: string
  model: string
}
export interface Credit {
  id: string
  title: string
  authors: string
  doi: string
}

const FILES = '/demo'
let recording: Recording
let draft = ''

export async function loadRecording() {
  const response = await fetch(`${FILES}/data.json`)
  if (!response.ok) throw new Error('The demo could not be loaded.')
  recording = await response.json()
  openFilesFromMemory(FILES)
}

const same = (a: Ask, b: Ask) => a.mode === 'explain' || b.mode === 'explain'
  ? a.mode === b.mode && a.figure?.paper_id === b.figure?.paper_id && a.figure?.index === b.figure?.index
  : a.question === b.question
const find = (thread: Thread, ask: Ask) => recording.answers[thread]?.find((saved) => same(saved, ask))

export const isRecorded = (thread: Thread, ask: Ask) => !!find(thread, ask)
export const recordedQuestions = (thread: Thread) =>
  (recording.answers[thread] ?? []).filter((saved) => saved.mode !== 'explain').map((saved) => saved.question)
export const credits = () => recording.credits
export const recordedBy = () => recording.model

function pause(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => {
      clearTimeout(timer)
      reject(new Error('Stopped.'))
    }, { once: true })
  })
}
async function type(text: string, signal: AbortSignal, write: (part: string) => void) {
  const words = text.match(/\s*\S+/g) ?? []
  for (let i = 0; i < words.length; i += 3) {
    signal.throwIfAborted()
    write(words.slice(i, i + 3).join(''))
    await pause(24, signal)
  }
}

async function readOnly(): Promise<never> {
  throw new Error('The demo is read-only. Sign in to add papers or ask your own questions.')
}

/** Answers every call from the recording. Notes and draft edits last until the page is closed. */
export const demoApi: Api = {
  session: readOnly,
  logout: readOnly,
  selectModel: readOnly,
  install: readOnly,
  upload: readOnly,
  update: readOnly,
  reindex: readOnly,
  remove: readOnly,
  health: async () => ({ model: 'Demo', models: [], downloads: {}, state: 'connected', url: '', embeddings: true, pilot: true }),
  papers: async () => recording.papers,
  progress: async () => {
    const total = recording.papers.length
    return { total, searchable: total, ready: total, failed: 0, active: [] }
  },
  pdf: (id, page = 1) => `${FILES}/${id}.pdf#page=${page}`,
  figure: (id, index) => `${FILES}/${id}-${index}.jpg`,
  threads: async () => [],
  history: async () => [],
  clearHistory: async () => undefined,
  pins: async () => recording.pins,
  async savePin(note: Note, id?: string) {
    const pin = { ...note, id: id ?? crypto.randomUUID(), created: new Date().toISOString() }
    recording.pins = id ? recording.pins.map((old) => (old.id === id ? pin : old)) : [pin, ...recording.pins]
    return pin
  },
  async unpin(id: string) {
    recording.pins = recording.pins.filter((pin) => pin.id !== id)
  },
  savedDraft: async () => ({ content: draft }),
  async saveDraft(content: string) {
    draft = content
  },
  async draft(_focus, signal, receive) {
    await type(recording.draft, signal, (text) => receive({ text }))
  },
  async chat(thread: Thread, ask: Ask, signal: AbortSignal, receive: (event: ChatEvent) => void) {
    const saved = find(thread, ask)
    if (!saved) return readOnly()
    const { content, role: _role, ...rest } = saved.message
    await pause(500, signal)
    await type(content, signal, (token) => receive({ token }))
    receive(rest)
  },
}
