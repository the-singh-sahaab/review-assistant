import { useEffect, useRef, useState } from 'react'
import {
  ExternalLink,
  FilePenLine,
  History,
  MessageSquare,
  PanelLeftOpen,
  Pencil,
  Settings2,
  Table2,
  X,
} from 'lucide-react'
import { api } from './api'
import { browserName, connectBrowser } from './api/browserModel'
import type { Profile } from './components/Account'
import Sidebar from './components/Sidebar'
import ChatPanel from './components/ChatPanel'
import Backdrop from './components/Backdrop'
import TimelineView from './components/TimelineView'
import ComparisonTable from './components/ComparisonTable'
import DraftStudio from './components/DraftStudio'
import { Details, Dialog, Pins, Settings } from './components/Dialogs'
import type { Grid, Health, Paper, Pin, View } from './types'

const views = {
  Chat: MessageSquare,
  Timeline: History,
  'Comparison Table': Table2,
  'Draft Studio': FilePenLine,
}
type Modal = 'pins' | 'settings' | { mode: 'paper' | 'details'; paper: Paper }

export default function App({profile}: {profile?:Profile}) {
  const [view, setView] = useState<View>('Chat')
  const [sidebar, setSidebar] = useState(window.innerWidth > 900)
  const [modal, setModal] = useState<Modal>()
  const [papers, setPapers] = useState<Paper[]>([])
  const [timeline, setTimeline] = useState<Paper[]>([])
  const [pins, setPins] = useState<Pin[]>([])
  const [health, setHealth] = useState<Health>()
  const [switching, setSwitching] = useState(false)
  const [progress,setProgress] = useState('')
  const healthRequest = useRef(0)
  const [grid, setGrid] = useState<Grid>({ columns: [], values: {} })
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState('')
  const [dragging, setDragging] = useState(false)
  const files = useRef<HTMLInputElement>(null)
  const report = (e: unknown) =>
    setError(
      e instanceof TypeError
        ? 'Cannot reach the server right now (' + e.message + '). The free server may be restarting or waking up — wait a moment and reload.'
        : e instanceof Error
          ? e.message
          : String(e),
    )
  const refreshPins = () => api.pins().then(setPins).catch(report)
  async function check() {
    const id = ++healthRequest.current
    const status = await api.health().catch(() => undefined)
    if (healthRequest.current === id) setHealth(status)
  }
  async function selectModel(name: string) {
    setSwitching(true)
    try {
      if (profile && name === browserName) await connectBrowser(setProgress)
      const status = await api.selectModel(name)
      healthRequest.current++
      setHealth(status)
    } catch (e) {
      report(e)
      void check()
    } finally {
      setProgress('')
      setSwitching(false)
    }
  }
  function refresh() {
    void api.papers().then(setPapers).catch(report)
    void api.timeline().then(setTimeline).catch(report)
    void api.table().then(setGrid).catch(report)
    void refreshPins()
  }
  useEffect(() => {
    refresh()
    void check()
    const mobile = window.matchMedia('(max-width: 900px)')
    const fitSidebar = () => setSidebar(!mobile.matches)
    mobile.addEventListener('change', fitSidebar)
    const timer = setInterval(check, 30000)
    return () => {
      clearInterval(timer)
      mobile.removeEventListener('change', fitSidebar)
    }
  }, [])
  useEffect(() => {
    // The browser-model relay is a live WebSocket held in server memory; free
    // servers sleep/restart and drop it. Re-open it whenever this tab mounts
    // with the browser model selected (no-op while already connected).
    if (profile && health?.model === browserName) {
      connectBrowser(setProgress).catch(async () => {
        await new Promise(resolve => setTimeout(resolve, 5000))
        await connectBrowser(setProgress).catch(() => undefined)
      })
    }
  }, [health?.model])
  function hideMobile() {
    if (window.innerWidth <= 900) setSidebar(false)
  }
  function show(next?: Modal) {
    hideMobile()
    setModal(next)
  }
  const open = (paper: Paper) => show({ mode: 'paper', paper })
  const edit = (paper: Paper) => show({ mode: 'details', paper })
  const upload = () => {
    if (!uploading) files.current?.click()
  }
  async function importFiles(all: File[]) {
    if (!all.length || uploading) return
    setSidebar(true)
    setError('')
    const errors = []
    for (const [i, file] of all.entries()) {
      setUploading(`Indexing ${i + 1} of ${all.length}`)
      try {
        if (file.size > 50 * 1024 * 1024) throw new Error('Exceeds 50 MB.')
        let paper
        try {
          paper = await api.upload(file)
        } catch (e) {
          // A dropped connection often means the server finished anyway (or was
          // waking/restarting); one retry covers both cases safely.
          if (!(e instanceof TypeError)) throw e
          await new Promise(resolve => setTimeout(resolve, 3000))
          paper = await api.upload(file)
        }
        setPapers((previous) => [paper, ...previous])
      } catch (e) {
        errors.push(`${file.name}: ${(e as Error).message}`)
      }
    }
    refresh()
    setUploading('')
    if (errors.length) setError(errors.join('\n'))
    else hideMobile()
  }
  const modelControls = { health, switching, selectModel }
  const chatProps = {
    modelControls,
    papers,
    pins,
    upload,
    open,
    pin: (content: string, paper?: Paper) => {
      void api
        .savePin({ content, paper_id: paper?.id || null })
        .then(refreshPins)
        .catch(report)
    },
  }
  const alert = (error || progress) && (
    <div role="alert" className="error">
      <span>{error || progress}</span>
      <button className="icon" title="Dismiss" onClick={() => setError('')}>
        <X />
      </button>
    </div>
  )
  return (
    <div
      className="workspace"
      onDragOver={(e) => {
        e.preventDefault()
        if (e.dataTransfer.types.includes('Files')) setDragging(true)
      }}
      onDragLeave={(e) => {
        if (!e.relatedTarget) setDragging(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        void importFiles([...e.dataTransfer.files])
      }}
    >
      <Backdrop />
      <input
        hidden
        ref={files}
        type="file"
        multiple
        accept="application/pdf,.pdf"
        onChange={(e) => {
          void importFiles([...(e.target.files || [])])
          e.target.value = ''
        }}
      />
      {sidebar && <button className="shade" aria-label="Hide sidebar" onClick={() => setSidebar(false)} />}
      <Sidebar
        visible={sidebar}
        papers={papers}
        count={pins.length}
        health={health}
        uploading={uploading}
        active={view === 'Chat'}
        chat={() => {
          setView('Chat')
          hideMobile()
        }}
        settings={() => show('settings')}
        pins={() => show('pins')}
        close={() => setSidebar(false)}
        upload={upload}
        edit={edit}
        open={open}
      />
      <main className="min-w-0 flex-1 flex flex-col">
        <nav>
          {!sidebar && (
            <button title="Open sidebar" className="open-sidebar" onClick={() => setSidebar(true)}>
              <img width={25} src="/mark.svg" alt="LitFlow" />
              <PanelLeftOpen size={17} />
            </button>
          )}
          <div className="views">
            {(Object.keys(views) as View[]).map((name) => {
              const Icon = views[name]
              return (
                <button
                  key={name}
                  title={name}
                  aria-label={name}
                  aria-current={view === name ? 'page' : undefined}
                  className={view === name ? 'active' : ''}
                  onClick={() => setView(name)}
                >
                  <Icon />
                  <span>{name}</span>
                </button>
              )
            })}
          </div>
          <button className="icon ml-auto" title="Model settings" onClick={() => show('settings')}>
            <Settings2 size={19} />
          </button>
        </nav>
        <div className="flex-1 min-h-0" hidden={view !== 'Chat'}>
          <ChatPanel {...chatProps} />
        </div>
        {view === 'Timeline' && <TimelineView papers={timeline} open={open} edit={edit} upload={upload} />}
        <div className="flex-1 min-h-0 overflow-auto" hidden={view !== 'Comparison Table'}>
          <ComparisonTable
            papers={timeline}
            grid={grid}
            setGrid={setGrid}
            open={open}
            report={report}
            upload={upload}
          />
        </div>
        <div className="flex-1 min-h-0 overflow-auto" hidden={view !== 'Draft Studio'}>
          <DraftStudio
            papers={papers.length}
            cells={Object.values(grid.values).flatMap(Object.values).filter(Boolean).length}
            pins={pins.length}
            report={report}
          />
        </div>
      </main>
      {modal ? (
        <Dialog
          key={typeof modal === 'string' ? modal : modal.mode}
          close={() => show()}
          drawer={modal === 'pins' || (typeof modal === 'object' && modal.mode === 'paper')}
          title={
            modal === 'settings'
              ? 'Local model settings'
              : modal === 'pins'
                ? 'Pinned Insights'
                : modal.mode === 'details'
                  ? 'Paper details'
                  : modal.paper.title
          }
        >
          {alert}
          {modal === 'pins' ? (
            <Pins pins={pins} papers={papers} refresh={refreshPins} report={report} />
          ) : modal === 'settings' ? (
            <Settings {...modelControls} refresh={check} profile={profile} />
          ) : modal.mode === 'details' ? (
            <Details
              paper={modal.paper}
              saved={() => {
                refresh()
                show()
              }}
              report={report}
            />
          ) : (
            <>
              <div className="flex items-center mx-5 gap-4 my-3">
                <button className="link" onClick={() => edit(modal.paper)}>
                  <Pencil /> Edit details
                </button>
                <a className="link" href={api.pdf(modal.paper.id)} target="_blank" rel="noreferrer">
                  <ExternalLink /> Open PDF
                </a>
              </div>
              <ChatPanel key={modal.paper.id} {...chatProps} paper={modal.paper} />
            </>
          )}
        </Dialog>
      ) : (
        alert
      )}
      {dragging && <div className="drag">Drop PDFs to add them to your library</div>}
    </div>
  )
}
