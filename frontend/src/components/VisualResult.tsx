import { useEffect, useState } from 'react'
import { Copy, Download, ExternalLink, Workflow } from 'lucide-react'
// Static import: dynamic chunks cannot load from the HF CDN (see Account.tsx).
import { instance } from '@viz-js/viz'
import { api } from '../api'
import type { DiagramLink, Visual } from '../types'

async function toPng(url: string) {
  const image = new Image()
  image.src = url
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = image.naturalWidth
  canvas.height = image.naturalHeight
  canvas.getContext('2d')!.drawImage(image, 0, 0)
  return new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject())))
}

function Picture({
  url,
  alt,
  filename,
  original,
}: {
  url: string
  alt: string
  filename: string
  original?: string
}) {
  const [notice, setNotice] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': toPng(url) })])
      setNotice('Copied')
    } catch {
      setNotice('Clipboard unavailable. Download the PNG instead.')
    }
  }
  return (
    <>
      <a className="figure-preview" href={url} target="_blank" rel="noreferrer" title="Open full size">
        <img
          alt={alt}
          src={url}
          loading="lazy"
          onError={() => setNotice('Image unavailable. Check the original PDF.')}
        />
      </a>
      <div className="flex items-center flex-wrap gap-4">
        <button className="link" onClick={copy}>
          <Copy size={15} />
          Copy image
        </button>
        <a className="link" href={url} download={filename + '.png'}>
          <Download size={15} />
          PNG
        </a>
        {original && (
          <a className="link" href={original} download>
            <Download size={15} />
            Embedded image
          </a>
        )}
        {notice && (
          <span className="text-accent text-sm" role="status">
            {notice}
          </span>
        )}
      </div>
    </>
  )
}

async function render(links: DiagramLink[]) {
  const viz = await instance()
  const labels = [...new Set(links.flatMap((link) => [link.start, link.end]))]
  const node = (label: string) => `n${labels.indexOf(label)}`
  const svg = viz.renderString(
    {
      directed: true,
      graphAttributes: {
        bgcolor: 'white',
        pad: 0.32,
        ranksep: 0.45,
        fontname: 'Arial',
        label: 'LitFlow   /   Generated draft',
        fontsize: 10,
        fontcolor: '#626275',
      },
      nodeAttributes: {
        shape: 'box',
        style: 'rounded,filled',
        fontname: 'Arial',
        fontsize: 14,
        fontcolor: '#1b2342',
        margin: '.22,.16',
        color: '#8873bc',
        fillcolor: '#f0ebff',
      },
      edgeAttributes: { color: '#485778', penwidth: 1.4, arrowsize: 0.7 },
      nodes: labels.map((label) => ({
        name: node(label),
        attributes: { label: label.replaceAll('\\', '/') },
      })),
      edges: links.map((link) => ({ tail: node(link.start), head: node(link.end) })),
    },
    { format: 'svg' },
  )
  const image = new Image()
  image.src = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  try {
    await image.decode()
    const canvas = document.createElement('canvas')
    const scale = Math.min(4, 3600 / Math.max(image.naturalWidth, image.naturalHeight))
    canvas.width = image.naturalWidth * scale
    canvas.height = image.naturalHeight * scale
    canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height)
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject())),
    )
  } finally {
    URL.revokeObjectURL(image.src)
  }
}

function Diagram({ links }: { links: DiagramLink[] }) {
  const [url, setUrl] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    let src = ''
    render(links)
      .then((blob) => {
        if (active) {
          src = URL.createObjectURL(blob)
          setUrl(src)
        }
      })
      .catch(() => {
        if (active) setFailed(true)
      })
    return () => {
      active = false
      if (src) URL.revokeObjectURL(src)
    }
  }, [links])
  return (
    <div className="figure-card surface">
      <strong className="text-accent">Generated diagram · Draft</strong>
      {url ? (
        <Picture url={url} alt="Generated diagram" filename="litflow-draft" />
      ) : failed ? (
        'Unable to render diagram.'
      ) : (
        'Drawing diagram…'
      )}
      <details>
        <summary className="cursor-pointer text-muted">Check supporting passages</summary>
        {links.map((link, i) => (
          <div key={i} className="mt-3">
            <strong>
              {link.start} → {link.end}
            </strong>
            <p>
              “{link.quote}” {link.citation}
            </p>
          </div>
        ))}
      </details>
    </div>
  )
}

export default function VisualResult({
  visual,
  generate,
  disabled,
}: {
  visual: Visual
  generate(): void
  disabled: boolean
}) {
  if (visual.kind === 'missing')
    return (
      <button className="secondary mt-3" disabled={disabled} onClick={generate}>
        <Workflow /> Generate a draft diagram
      </button>
    )
  if (visual.kind === 'diagram') return <Diagram links={visual.links} />
  return (
    <>
      {visual.items.map((item) => {
        const url = api.figure(item.paper_id, item.index)
        return (
          <figure className="surface figure-card" key={url}>
            <a
              href={api.pdf(item.paper_id, item.page)}
              className="flex items-center gap-2 text-accent"
              target="_blank"
              rel="noreferrer"
            >
              <ExternalLink size={15} />
              {item.title} · p. {item.page}
            </a>
            <Picture
              url={url}
              filename={`figure-${item.index + 1}-page-${item.page}`}
              alt={item.caption || 'PDF figure'}
              original={item.native ? `${url}?original=true` : undefined}
            />
            {item.caption && <figcaption className="text-muted">{item.caption}</figcaption>}
          </figure>
        )
      })}
    </>
  )
}
