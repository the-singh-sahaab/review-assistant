/** 'library', 'timeline', or a paper id. */
export type Thread = string
export interface Metadata {
  title: string
  author: string
  year: number | null
}
export interface Paper extends Metadata {
  id: string
  pages: number
  created: string
  filename: string | null
  status: 'queued' | 'figures' | 'ready' | 'failed'
  index_error: string | null
  /** Text is indexed, so the paper can be chatted with even if its figures failed. */
  searchable: boolean
}
export interface Progress {
  total: number
  searchable: number
  ready: number
  failed: number
  active: { title: string; stage: 'text' | 'figures' }[]
}
export interface Note {
  content: string
  paper_id: string | null
}
export interface Pin extends Note {
  id: string
  created: string
}
export interface Health {
  pilot?: boolean
  model: string
  models: string[]
  downloads: Record<string, string>
  state: 'connected' | 'offline' | 'missing'
  url: string
  embeddings: boolean
  search_model?: string
  /** Why text search cannot run; null when it can. */
  search_problem?: string | null
  images?: boolean
  vision?: string | null
  vision_models?: string[]
  loaded?: boolean
  /** Percentage of the model held in GPU memory; null while unloaded. */
  gpu?: number | null
}
export interface Source {
  paper_id: string
  page: number
  label: string
}
export type Mode = 'auto' | 'figure' | 'diagram' | 'explain'
export interface Figure {
  paper_id: string
  index: number
  page: number
  title: string
  caption: string
  native: boolean
}
export interface DiagramLink {
  start: string
  end: string
  label: string
  quote: string
  /** Null when the step was inferred instead of quoted from a paper. */
  citation: string | null
}
export type Visual =
  | { kind: 'figures'; items: Figure[] }
  | { kind: 'diagram'; title: string; links: DiagramLink[] }
  | { kind: 'missing' }
export interface Stats {
  search_ms: number
  first_token_ms: number
  total_ms: number
  model: string
}
export interface Message {
  stats?: Stats
  visual?: Visual
  status?: string
  role: 'user' | 'assistant'
  content: string
  sources?: Source[]
  error?: string
}
export interface ChatEvent {
  stats?: Stats
  visual?: Visual
  status?: string
  token?: string
  sources?: Source[]
  error?: string
  done?: boolean
}
export type Report = (error: unknown) => void
