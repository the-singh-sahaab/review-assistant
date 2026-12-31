import { useMemo, useState } from 'react'
import { ChevronDown, X } from 'lucide-react'
import type { Paper, Report } from '../types'
import ClearChat from './ClearChat'
import Conversation, { type ConversationProps } from './Conversation'

interface Props extends Pick<ConversationProps, 'pin' | 'pinned'> {
  papers: Paper[]
  open(paper: Paper): void
  details(paper: Paper): void
  close(): void
  report: Report
}

/** The library in publication order, with a chat that reasons about change over time. */
export default function TimelinePanel({ papers, open, details, close, report, pin, pinned }: Props) {
  const [expanded, setExpanded] = useState(true)
  const years = useMemo(() => {
    const groups = new Map<number | null, Paper[]>()
    for (const paper of papers) groups.set(paper.year, [...(groups.get(paper.year) ?? []), paper])
    return [...groups].sort(([a], [b]) => (a ?? 9999) - (b ?? 9999))
  }, [papers])
  const dated = years.filter(([year]) => year !== null)
  const undated = papers.filter((paper) => paper.year === null).length
  const first = dated[0]?.[0]
  const last = dated.at(-1)?.[0]
  return (
    <>
      <header className="pane-title">
        <h2 className="min-w-0 flex-1 truncate">
          Timeline
          {first && <span className="ml-2 font-normal text-faint">{first === last ? first : `${first} to ${last}`}</span>}
        </h2>
        <ClearChat thread="timeline" report={report} />
        <button className="icon-btn" title={expanded ? 'Hide papers' : 'Show papers'} aria-label="Papers by year" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          <ChevronDown size={16} className={expanded ? '' : '-rotate-90'} />
        </button>
        <button className="icon-btn" title="Close timeline" aria-label="Close timeline" onClick={close}><X size={16} /></button>
      </header>
      {expanded && (
        <div className="max-h-[42%] shrink-0 overflow-y-auto border-b border-line">
          {years.map(([year, group]) => (
            <section key={year ?? 'undated'} className="grid grid-cols-[72px_1fr]">
              <h3 className="sticky top-0 h-fit py-2 pl-4 font-mono text-lead font-semibold text-ink">{year ?? 'No year'}</h3>
              <ul className="relative border-l border-edge py-1">
                {group.map((paper) => (
                  <li key={paper.id} className="relative">
                    <i className="absolute -left-[4.5px] top-[14px] h-2 w-2 rounded-full bg-[#6d6d6b]" />
                    <button className="row-lazy w-full py-2 pl-4 pr-4 text-left text-small text-dim hover:bg-hover hover:text-ink" title={year ? 'Chat with this paper' : 'Set the year'} onClick={() => (year ? open : details)(paper)}>
                      <span className="line-clamp-2">{paper.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {!papers.length && <p className="p-4 text-dim">Papers appear here by publication year once you add them.</p>}
        </div>
      )}
      <div className="min-h-0 flex-1">
        <Conversation
          thread="timeline"
          placeholder="Ask how the field changed"
          blocked={!dated.length ? 'Add a paper with a publication year to ask about change over time.' : undefined}
          intro={
            <div className="space-y-2">
              <p className="text-title font-semibold">How did this field get here?</p>
              <p className="text-small text-dim">
                Answers draw on every period in your library, oldest first.
                {undated > 0 && ` ${undated} ${undated === 1 ? 'paper has' : 'papers have'} no year and ${undated === 1 ? 'is' : 'are'} left out.`}
              </p>
            </div>
          }
          suggestions={['How have the methods changed over time?', 'What did later papers improve on earlier ones?', 'Which problems are still open?']}
          pin={pin}
          pinned={pinned}
        />
      </div>
    </>
  )
}
