import { useState } from 'react'
import { Download, ListPlus, LoaderCircle, Plus, Sparkles, X } from 'lucide-react'
import { API_BASE, api } from '../api'
import type { Grid, Paper, Report } from '../types'
import { EmptyLibrary } from './TimelineView'

interface Props {
  papers: Paper[]
  grid: Grid
  setGrid(grid: Grid): void
  report: Report
  upload(): void
  open(paper: Paper): void
}

function Editable({
  value,
  save,
  label,
  disabled,
}: {
  value: string
  save(v: string): void
  label: string
  disabled: boolean
}) {
  const [editing, setEditing] = useState(false)
  return editing ? (
    <textarea
      autoFocus
      aria-label={label}
      defaultValue={value}
      rows={5}
      maxLength={4000}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.currentTarget.value = value
          e.currentTarget.blur()
        }
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault()
          e.currentTarget.blur()
        }
      }}
      onBlur={(e) => {
        const next = e.target.value.trim()
        setEditing(false)
        if (next !== value) save(next)
      }}
    />
  ) : (
    <button
      disabled={disabled}
      aria-label={`Edit ${label}`}
      className="cell"
      onClick={() => setEditing(true)}
    >
      {value || <span className="text-muted">Click to edit</span>}
    </button>
  )
}

export default function ComparisonTable({ papers, grid, setGrid, open, report, upload }: Props) {
  const [name, setName] = useState('')
  const [progress, setProgress] = useState('')
  const missing = papers.filter((p) => grid.columns.some((c) => !grid.values[p.id]?.[c.id]))
  async function change(action: () => Promise<Grid>) {
    setProgress('Saving')
    try {
      setGrid(await action())
      setName('')
    } catch (e) {
      report(e)
    } finally {
      setProgress('')
    }
  }
  async function fill() {
    try {
      for (const [i, paper] of missing.entries()) {
        setProgress(`Extracting ${i + 1} of ${missing.length}`)
        setGrid(await api.extract(paper.id))
      }
    } catch (e) {
      report(e)
    } finally {
      setProgress('')
    }
  }
  return (
    <div className="page wide">
      <h1>Comparison Table</h1>
      <p>Add fields, then extract missing values from each paper. Select any cell to correct it.</p>
      <fieldset disabled={!!progress} className="flex gap-3 flex-wrap items-center mb-5">
        <button
          className="secondary"
          onClick={() => change(() => api.add(['Method', 'Dataset', 'Metrics', 'Findings', 'Limitations']))}
        >
          <ListPlus /> Load preset
        </button>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (name.trim()) void change(() => api.add([name.trim()]))
          }}
        >
          <input
            placeholder="Column name"
            aria-label="Column name"
            className="max-w-48"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={60}
          />
          <button className="secondary" disabled={!name.trim()} title="Add column">
            <Plus />
          </button>
        </form>
        <button className="primary" disabled={!missing.length} onClick={fill}>
          {progress ? (
            <>
              <LoaderCircle className="animate-spin" />
              {progress}
            </>
          ) : (
            <>
              <Sparkles /> Fill empty cells
            </>
          )}
        </button>
      </fieldset>
      {!papers.length ? (
        <EmptyLibrary upload={upload} />
      ) : (
        <>
          <div className="surface overflow-auto max-h-[58dvh]">
            <table>
              <thead>
                <tr>
                  <th>Paper</th>
                  {grid.columns.map((c) => (
                    <th key={c.id}>
                      <div className="flex items-center justify-between">
                        {c.name}
                        <button
                          disabled={!!progress}
                          title="Delete column"
                          className="icon"
                          onClick={() => {
                            if (confirm(`Delete ${c.name} and its values?`)) void change(() => api.drop(c.id))
                          }}
                        >
                          <X size={14} />
                        </button>
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {papers.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <button className="cell hover:text-accent" onClick={() => open(p)}>
                        {p.title}
                        <span className="block mt-1 text-muted">{p.year || 'Undated'}</span>
                      </button>
                    </td>
                    {grid.columns.map((c) => (
                      <td key={c.id}>
                        <Editable
                          value={grid.values[p.id]?.[c.id] || ''}
                          disabled={!!progress}
                          label={`${c.name} for ${p.title}`}
                          save={(v) => change(() => api.edit(p.id, c.id, v))}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex gap-4 flex-wrap items-center mt-5 text-muted">
            <Download /> Export
            {Object.entries({ csv: 'CSV', md: 'Markdown', tex: 'LaTeX' }).map(([ext, label]) => (
              <a
                className="hover:text-accent text-white"
                href={`${API_BASE}/api/table/export/${ext}`}
                key={ext}
                download
              >
                {label}
              </a>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
