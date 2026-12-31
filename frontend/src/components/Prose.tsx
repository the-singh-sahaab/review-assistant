import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api } from '../api'
import type { Source } from '../types'

/** Render an answer, turning each known citation into a link to its page in the PDF. */
export default function Prose({ text, sources = [] }: { text: string; sources?: Source[] }) {
  const linked = sources.reduce(
    (result, source, i) => result.replaceAll(source.label, `${source.label}(#cite-${i})`),
    text,
  )
  return (
    <div className="prose">
      <Markdown
        remarkPlugins={[remarkGfm]}
        disallowedElements={['img']}
        components={{
          a({ href, children }) {
            const source = sources[Number(href?.match(/^#cite-(\d+)$/)?.[1])]
            // Links written by the model or found in a PDF are shown as text, never followed.
            if (!source) return <>{children}</>
            return (
              <a className="cite" href={api.pdf(source.paper_id, source.page)} target="_blank" rel="noreferrer" title="Open this page">
                {children}
              </a>
            )
          },
        }}
      >
        {linked}
      </Markdown>
    </div>
  )
}
