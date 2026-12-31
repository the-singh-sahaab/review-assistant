import { useEffect, useState } from 'react'
// Static import: dynamic chunks cannot load from the HF CDN (see Account.tsx).
import { instance } from '@viz-js/viz'
import type { DiagramLink } from '../types'
import { ImageActions } from './Figures'

const SCREEN = { page: 'transparent', box: '#1c1c1c', border: '#4a4a4a', text: '#ededed', line: '#a8a8a8', label: '#a8a8a8' }
const PRINT = { page: 'white', box: '#f6f6f6', border: '#555555', text: '#111111', line: '#333333', label: '#444444' }

async function draw(links: DiagramLink[], theme: typeof SCREEN): Promise<string> {
  const viz = await instance()
  const names = [...new Set(links.flatMap((link) => [link.start, link.end]))]
  const id = (name: string) => `n${names.indexOf(name)}`
  // Backslashes are escape sequences in Graphviz labels.
  const safe = (text: string) => text.replaceAll('\\', '/')
  const svg = viz.renderString(
    {
      directed: true,
      graphAttributes: { bgcolor: theme.page, pad: 0.3, ranksep: 0.42, nodesep: 0.35 },
      nodeAttributes: { shape: 'box', style: 'rounded,filled', fontname: 'Arial', fontsize: 13, margin: '.2,.12', fontcolor: theme.text, color: theme.border, fillcolor: theme.box },
      edgeAttributes: { fontname: 'Arial', fontsize: 11, arrowsize: 0.7, color: theme.line, fontcolor: theme.label },
      nodes: names.map((name) => ({ name: id(name), attributes: { label: safe(name) } })),
      edges: links.map((link) => ({
        tail: id(link.start),
        head: id(link.end),
        attributes: { style: link.citation ? 'solid' : 'dashed', label: link.label ? ` ${safe(link.label)} ` : '' },
      })),
    },
    { format: 'svg' },
  )
  const image = new Image()
  image.src = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  try {
    await image.decode()
    const scale = Math.min(3, 3600 / Math.max(image.naturalWidth, image.naturalHeight))
    const canvas = document.createElement('canvas')
    canvas.width = image.naturalWidth * scale
    canvas.height = image.naturalHeight * scale
    canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject())))
    return URL.createObjectURL(blob)
  } finally {
    URL.revokeObjectURL(image.src)
  }
}

export default function FlowDiagram({ title, links }: { title?: string; links: DiagramLink[] }) {
  const [urls, setUrls] = useState<{ screen: string; print: string }>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    let made: string[] = []
    Promise.all([draw(links, SCREEN), draw(links, PRINT)])
      .then(([screen, print]) => {
        made = [screen, print]
        if (active) setUrls({ screen, print })
        else made.forEach(URL.revokeObjectURL)
      })
      .catch(() => active && setFailed(true))
    return () => {
      active = false
      made.forEach(URL.revokeObjectURL)
    }
  }, [links])
  const quoted = links.filter((link) => link.citation)
  return (
    <figure className="mt-4 overflow-hidden glass rounded-lg">
      <div className="p-4">
        {failed ? (
          <p className="text-bad">This diagram could not be drawn.</p>
        ) : urls ? (
          <img src={urls.screen} alt={title || 'Generated flowchart'} className="mx-auto max-h-[70vh] object-contain" />
        ) : (
          <p className="py-10 text-center text-faint">Drawing…</p>
        )}
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line p-4 text-small text-faint">
        <span className="flex items-center gap-2"><i className="w-6 border-t-2 border-dim" /> quoted</span>
        <span className="flex items-center gap-2"><i className="w-6 border-t-2 border-dashed border-dim" /> inferred</span>
        {/* Exports use a white page because they usually end up in a document. */}
        {urls && <ImageActions url={urls.print} filename="litflow-flowchart" />}
      </figcaption>
      {!!quoted.length && (
        <details className="border-t border-line p-4 text-small">
          <summary className="cursor-pointer text-faint hover:text-ink">Quotes behind the solid arrows</summary>
          {quoted.map((link, i) => (
            <p key={i} className="mt-4 text-dim">
              <strong className="text-ink">{link.start} → {link.end}</strong>
              <br />“{link.quote}” <span className="text-mark">{link.citation}</span>
            </p>
          ))}
        </details>
      )}
    </figure>
  )
}
