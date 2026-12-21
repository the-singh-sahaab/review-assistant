export type View = 'Chat' | 'Timeline' | 'Comparison Table' | 'Draft Studio'
export interface Metadata {
  title: string
  author: string
  year: number | null
}
export interface Paper extends Metadata {
  id: string
  pages: number
  created: string
  indexed_at: string | null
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
}
export interface Grid {
  columns: { id: number; name: string }[]
  values: Record<string, Record<number, string>>
}
export interface Source {
  paper_id: string
  page: number
  label: string
}
export type Mode = 'auto' | 'figure' | 'diagram'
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
  quote: string
  citation: string
}
export type Visual =
  | { kind: 'figures'; items: Figure[] }
  | { kind: 'diagram'; links: DiagramLink[] }
  | { kind: 'missing' }
export interface Message {
  visual?: Visual
  status?: string
  role: 'user' | 'assistant'
  content: string
  sources?: Source[]
  error?: string
}
export interface ChatEvent {
  visual?: Visual
  status?: string
  token?: string
  sources?: Source[]
  error?: string
  done?: boolean
}
export type Report = (error: unknown) => void
