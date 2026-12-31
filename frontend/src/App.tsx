import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Library, FilePenLine, History, MessageSquare, Pin, Settings2, X, type LucideIcon } from 'lucide-react'
import { api, demo } from './api'
import { answerInBrowser, browserName } from './api/browserModel'
import AboutDemo, { leaveDemo } from './components/AboutDemo'
import type { Profile } from './components/Account'
import ClearChat from './components/ClearChat'
import Conversation from './components/Conversation'
import DraftStudio from './components/DraftStudio'
import LibraryPanel from './components/LibraryPanel'
import NotesPanel from './components/NotesPanel'
import PaperDetails from './components/PaperDetails'
import PaperWindow from './components/PaperWindow'
import SettingsDialog from './components/SettingsDialog'
import StatusBar from './components/StatusBar'
import TimelinePanel from './components/TimelinePanel'
import { forget, reloadFailed } from './state/conversations'
import { useLibrary } from './state/library'
import { useWindows } from './state/windows'
import type { Health, Paper } from './types'

const isPhone = () => innerWidth < 900

function ActivityButton({ icon: Icon, label, active, onClick }: { icon: LucideIcon; label: string; active?: boolean; onClick(): void }) {
  return (
    <button
      title={label}
      aria-label={label}
      aria-pressed={active}
      onClick={onClick}
      className={`grid h-10 w-10 place-items-center rounded ${active ? 'bg-hover text-ink' : 'text-faint hover:text-ink'}`}
    >
      <Icon size={20} strokeWidth={1.6} />
    </button>
  )
}

export default function App({ profile }: { profile?: Profile }) {
  const [side, setSide] = useState<'library' | 'notes' | null>(() => (isPhone() ? null : 'library'))
  const [main, setMain] = useState<'chat' | 'draft'>('chat')
  const [timeline, setTimeline] = useState(false)
  const [settings, setSettings] = useState(false)
  const [details, setDetails] = useState<string>()
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [health, setHealth] = useState<Health>()
  const [checked, setChecked] = useState(false)
  const [switching, setSwitching] = useState(false)
  const [discussed, setDiscussed] = useState<Set<string>>(new Set())
  const latestCheck = useRef(0)
  const files = useRef<HTMLInputElement>(null)
  const folder = useRef<HTMLInputElement>(null)

  const report = useCallback((e: unknown) => {
    setError(e instanceof Error ? e.message : String(e))
  }, [])
  const library = useLibrary(report)
  const { windows, open, raise, change, close } = useWindows()
  const { papers, pins } = library
  const byId = useMemo(() => new Map(papers.map((p) => [p.id, p])), [papers])

  const check = useCallback(async () => {
    const id = ++latestCheck.current
    const status = await api.health().catch(() => undefined)
    if (latestCheck.current !== id) return
    setHealth(status)
    setChecked(true)
  }, [])
  useEffect(() => {
    void check()
  }, [check])
  const offline = checked && !health
  useEffect(() => {
    const timer = setInterval(check, offline ? 5000 : 20000)
    return () => clearInterval(timer)
  }, [check, offline])
  // Pick up where the outage interrupted, without asking for a page reload.
  const wasOffline = useRef(false)
  useEffect(() => {
    if (wasOffline.current && !offline) {
      setError('')
      void library.refresh()
      void library.refreshPins()
      reloadFailed()
    }
    wasOffline.current = offline
  }, [offline])
  const refreshThreads = useCallback(() => {
    api.threads().then((ids) => setDiscussed(new Set(ids))).catch(() => undefined)
  }, [])
  useEffect(refreshThreads, [refreshThreads, windows.length])

  async function selectModel(name: string) {
    setSwitching(true)
    try {
      const status = await api.selectModel(name)
      latestCheck.current++
      setHealth(status)
      // The new model loads in the background; look again once it has had time to start.
      setTimeout(check, 6000)
    } catch (e) {
      report(e)
      void check()
    } finally {
      setSwitching(false)
    }
  }
  // A hosted server without its own model answers through this browser. Choose that and start
  // the download without asking, so a new visitor lands in the chat instead of a setup page.
  useEffect(() => {
    if (!profile || !health) return
    if (health.state === 'missing' && health.models.length === 1 && health.models[0] === browserName) {
      void api.selectModel(browserName).then(setHealth).catch(report)
    } else answerInBrowser(health.model === browserName)
  }, [profile, health?.model, health?.state, report])

  // Below 900px the side panels overlay the chat, so only one can be open.
  function toggleTimeline() {
    if (!timeline && isPhone()) setSide(null)
    setTimeline(!timeline)
  }
  function openPaper(paper: Paper) {
    open(paper.id, timeline ? Math.min(464, innerWidth * 0.42) : 0)
    if (isPhone()) setSide(null)
  }
  function discard(id: string) {
    close(id)
    forget(id)
  }
  const pinning = (paperId: string | null) => ({
    pinned: (content: string) => pins.some((p) => p.paper_id === paperId && p.content === content),
    pin: (content: string) => void api.savePin({ content, paper_id: paperId }).then(library.refreshPins).catch(report),
  })
  function toggleSide(panel: 'library' | 'notes') {
    if (isPhone()) setTimeline(false)
    setSide(side === panel ? null : panel)
  }
  function show(view: 'chat' | 'draft') {
    if (isPhone()) {
      setSide(null)
      setTimeline(false)
    }
    setMain(view)
  }
  const selected = details ? byId.get(details) : undefined
  const message = error || library.notice

  return (
    <div
      className="flex h-dvh flex-col overflow-hidden"
      onDragOver={(e) => {
        e.preventDefault()
        if (!demo && e.dataTransfer.types.includes('Files')) setDragging(true)
      }}
      onDragLeave={(e) => !e.relatedTarget && setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        if (!demo) void library.upload([...e.dataTransfer.files])
      }}
    >
      {[files, folder].map((ref, i) => (
        <input
          key={i}
          hidden
          multiple
          ref={ref}
          type="file"
          accept="application/pdf,.pdf"
          {...(i ? { webkitdirectory: '' } : {})}
          onChange={(e) => {
            void library.upload([...(e.target.files || [])])
            e.target.value = ''
          }}
        />
      ))}
      <div className="relative flex min-h-0 flex-1 gap-2 px-2 pt-2">
        <nav aria-label="Main" className="glass flex w-14 shrink-0 flex-col items-center gap-1 rounded-lg py-2">
          <img src="/mark.svg" alt="LitFlow" className="my-2 h-6 w-6" />
          <ActivityButton icon={Library} label="Library" active={side === 'library'} onClick={() => toggleSide('library')} />
          <ActivityButton icon={MessageSquare} label="Library chat" active={main === 'chat'} onClick={() => show('chat')} />
          <ActivityButton icon={History} label="Timeline" active={timeline} onClick={toggleTimeline} />
          <ActivityButton icon={Pin} label="Notes and pinned insights" active={side === 'notes'} onClick={() => toggleSide('notes')} />
          <ActivityButton icon={FilePenLine} label="Draft" active={main === 'draft'} onClick={() => show('draft')} />
          <div className="mt-auto">
            <ActivityButton icon={Settings2} label={demo ? 'About this demo' : 'Settings'} onClick={() => setSettings(true)} />
          </div>
        </nav>
        {side && (
          <aside className="glass flex w-72 shrink-0 flex-col overflow-hidden rounded-lg max-[899px]:docked max-[899px]:left-[72px]">
            {side === 'library' ? (
              <LibraryPanel
                papers={papers}
                loaded={library.loaded}
                offline={offline}
                discussed={discussed}
                addFiles={() => files.current?.click()}
                addFolder={() => folder.current?.click()}
                remove={async (ids) => (await library.remove(ids)).forEach(discard)}
                open={openPaper}
                details={(paper) => setDetails(paper.id)}
              />
            ) : (
              <NotesPanel papers={papers} pins={pins} refresh={library.refreshPins} report={report} />
            )}
          </aside>
        )}
        <main className="reading flex min-w-0 flex-1 flex-col">
          <header className="flex h-12 shrink-0 items-center gap-1 pl-4 pr-2">
            <h1 className="min-w-0 flex-1 truncate text-lead font-semibold">
              {main === 'chat' ? 'Library chat' : 'Draft'}
              {main === 'chat' && !!papers.length && <span className="ml-2 text-small font-normal text-faint">across {papers.length} papers</span>}
            </h1>
            {demo && <button className="text-btn mr-2" onClick={leaveDemo}>Leave demo</button>}
            {main === 'chat' && <ClearChat thread="library" report={report} />}
          </header>
          <div className="min-h-0 flex-1" hidden={main !== 'chat'}>
            <Conversation
              thread="library"
              placeholder="Ask across your library"
              blocked={library.loaded && !papers.length ? 'Add a paper to start asking questions.' : undefined}
              intro={
                <div className="space-y-2">
                  <p className="text-display font-semibold tracking-tight">What do you want to know?</p>
                  <p className="text-lead text-dim">Answers come from your papers, and every citation opens the page it came from.</p>
                </div>
              }
              suggestions={['What are the main findings across these papers?', 'Where do the authors disagree?', 'Which research gaps come up most often?', 'Show me a map of a study area']}
              {...pinning(null)}
            />
          </div>
          {/* Kept mounted so a draft keeps writing while you look something up in the chat. */}
          <div className="min-h-0 flex-1" hidden={main !== 'draft'}>
            <DraftStudio papers={papers.length} pins={pins.length} report={report} />
          </div>
        </main>
        {timeline && (
          <aside className="glass flex w-[min(464px,42vw)] shrink-0 flex-col overflow-hidden rounded-lg max-[899px]:docked max-[899px]:left-[72px]">
            <TimelinePanel papers={papers} open={openPaper} details={(paper) => setDetails(paper.id)} close={() => setTimeline(false)} report={report} {...pinning(null)} />
          </aside>
        )}
      </div>
      <StatusBar
        health={health}
        checked={checked}
        switching={switching}
        progress={library.progress}
        uploading={library.uploading}
        minimized={windows.filter((w) => w.minimized).flatMap((w) => byId.get(w.id) ?? [])}
        restore={openPaper}
        settings={() => setSettings(true)}
      />
      {/* Rendered in a fixed order: moving a DOM node to raise it would drop focus and scroll. */}
      {[...windows].sort((a, b) => a.id.localeCompare(b.id)).map((layout) => {
        const paper = byId.get(layout.id)
        return paper && (
          <PaperWindow
            key={layout.id}
            paper={paper}
            layout={layout}
            order={windows.indexOf(layout)}
            raise={() => raise(layout.id)}
            change={(next) => change(layout.id, next)}
            close={() => close(layout.id)}
            details={() => setDetails(paper.id)}
            cleared={refreshThreads}
            report={report}
            {...pinning(paper.id)}
          />
        )
      })}
      {settings && demo && <AboutDemo close={() => setSettings(false)} />}
      {settings && !demo && <SettingsDialog health={health} switching={switching} selectModel={selectModel} refresh={check} profile={profile} close={() => setSettings(false)} />}
      {selected && (
        <PaperDetails
          key={selected.id}
          paper={selected}
          close={() => setDetails(undefined)}
          report={report}
          saved={() => {
            setDetails(undefined)
            void library.refresh()
          }}
          removed={() => {
            setDetails(undefined)
            discard(selected.id)
            void library.refresh()
            void library.refreshPins()
          }}
        />
      )}
      {message && (
        <div role="alert" className="fixed bottom-10 left-1/2 z-[60] flex max-h-64 w-[min(92vw,464px)] -translate-x-1/2 items-start gap-4 overflow-auto rounded-lg glass-float p-4">
          <p className={`min-w-0 flex-1 whitespace-pre-wrap [overflow-wrap:anywhere] ${error ? 'text-bad' : ''}`}>{message}</p>
          <button className="icon-btn" aria-label="Dismiss" onClick={() => {
            setError('')
            library.setNotice('')
          }}><X size={16} /></button>
        </div>
      )}
      {dragging && (
        <div className="pointer-events-none fixed inset-4 z-[70] grid place-items-center rounded-lg border-2 border-dashed border-mark bg-black/80 backdrop-blur-sm text-title font-semibold">
          Drop PDFs to add them
        </div>
      )}
    </div>
  )
}
