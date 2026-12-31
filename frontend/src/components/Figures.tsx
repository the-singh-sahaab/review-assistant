import { useState } from 'react'
import { Copy, Download, Eye, FileText } from 'lucide-react'
import { api, demo } from '../api'
import type { Figure } from '../types'
import Dialog from './Dialog'

async function toPng(url: string) {
  const image = new Image()
  image.crossOrigin = demo ? 'anonymous' : 'use-credentials'
  image.src = url
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = image.naturalWidth
  canvas.height = image.naturalHeight
  canvas.getContext('2d')!.drawImage(image, 0, 0)
  return new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject())))
}

export function ImageActions({ url, filename }: { url: string; filename: string }) {
  const [notice, setNotice] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': toPng(url) })])
      setNotice('Copied')
    } catch {
      setNotice('Copy is not available here. Save it instead.')
    }
  }
  return (
    <>
      <button className="text-btn" onClick={copy}>
        <Copy size={16} /> {notice || 'Copy'}
      </button>
      <a className="text-btn" href={url} download={`${filename}.${demo ? 'jpg' : 'png'}`}>
        <Download size={16} /> Save
      </a>
    </>
  )
}

function FigureCard({ figure, explain }: { figure: Figure; explain?(): void }) {
  const [open, setOpen] = useState(false)
  const url = api.figure(figure.paper_id, figure.index)
  const name = `figure-page-${figure.page}`
  return (
    <figure className="overflow-hidden glass rounded-lg">
      <button className="block w-full cursor-zoom-in bg-white p-2" onClick={() => setOpen(true)} aria-label="Enlarge figure">
        <img src={url} alt={figure.caption || `Figure on page ${figure.page}`} loading="lazy" className="mx-auto max-h-72 object-contain" />
      </button>
      <figcaption className="space-y-2 p-4 text-small">
        {figure.caption && <p className="line-clamp-3 text-dim">{figure.caption}</p>}
        <a className="flex min-w-0 items-center gap-2 text-mark hover:underline" href={api.pdf(figure.paper_id, figure.page)} target="_blank" rel="noreferrer">
          <FileText size={16} />
          <span className="truncate">{figure.title}</span>
          <span className="shrink-0">p. {figure.page}</span>
        </a>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {explain && (
            <button className="text-btn" onClick={explain}>
              <Eye size={16} /> Explain
            </button>
          )}
          <ImageActions url={url} filename={name} />
        </div>
      </figcaption>
      {open && (
        <Dialog wide title={figure.caption || figure.title} close={() => setOpen(false)}>
          <img src={url} alt={figure.caption} className="w-full bg-white p-4" />
        </Dialog>
      )}
    </figure>
  )
}

export default function Figures({ items, explain }: { items: Figure[]; explain(figure: Figure): (() => void) | undefined }) {
  return (
    <div className={`mt-4 grid gap-4 ${items.length > 1 ? 'grid-cols-[repeat(auto-fit,minmax(min(100%,260px),1fr))]' : ''}`}>
      {items.map((figure) => (
        <FigureCard key={`${figure.paper_id}-${figure.index}`} figure={figure} explain={explain(figure)} />
      ))}
    </div>
  )
}
