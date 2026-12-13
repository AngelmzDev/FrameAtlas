import { useCallback, useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { frameQuery, frameUrl, PAGE_SIZE } from './api'
import type { Api, Filters, Frame, FramePage, FramePatch, Scene } from './api'
import { t, reasonLabel } from './i18n'
import { formatTime, selectIndex } from './logic'
import { Alert, Dialog, errorText, FrameImage, useAction } from './ui'
import { Exports } from './Exports'

function usePages(api: Api, videoId: number, filters: Filters) {
  const [pages, setPages] = useState<Record<number, FramePage>>({})
  const [error, setError] = useState('')
  const requests = useRef(new Map<number, Promise<FramePage>>())
  const abort = useRef(new AbortController())
  useEffect(() => {
    abort.current = new AbortController()
    return () => abort.current.abort()
  }, [])
  const load = useCallback((page: number): Promise<FramePage> => {
    const existing = requests.current.get(page)
    if (existing) return existing
    const signal = abort.current.signal
    const request = api.get<FramePage>(frameQuery(videoId, filters, page * PAGE_SIZE), signal)
      .then(result => {
        if (!signal.aborted) setPages(previous => ({ ...previous, [page]: result }))
        return result
      }).catch((failure: unknown) => {
        if (!signal.aborted) {
          requests.current.delete(page)
          setError(errorText(failure))
        }
        throw failure
      })
    requests.current.set(page, request)
    return request
  }, [api, videoId, filters])
  const reset = useCallback(() => {
    abort.current.abort()
    abort.current = new AbortController()
    requests.current.clear()
    setPages({})
    setError('')
    void load(0).catch(() => undefined)
  }, [load])
  return { pages, load, reset, error }
}

function FrameDetail({ frame, api, scenes, save, busy }: {
  frame: Frame; api: Api; scenes: Scene[]; save: (patch: FramePatch) => void; busy: boolean
}) {
  const [notes, setNotes] = useState(frame.notes)
  const scene = scenes.find(item => item.id === frame.scene_id)
  return <>
    <FrameImage api={api} id={frame.id} alt={t.frame + ' ' + formatTime(frame.ts, true)} large />
    <dl className="metrics">
      <div><dt>{t.time}</dt><dd>{formatTime(frame.ts, true)}</dd></div>
      <div><dt>{t.scene}</dt><dd>{scene ? scene.idx + 1 : t.none}</dd></div>
      <div><dt>{t.sharpness}</dt><dd>{frame.sharpness.toFixed(2)}</dd></div>
      <div><dt>{t.brightness}</dt><dd>{frame.brightness.toFixed(2)}</dd></div>
      <div><dt>{t.quality}</dt><dd>{Math.round(frame.quality * 100)} %</dd></div>
    </dl>
    {(frame.status === 'discarded' || frame.reason) && <p>{t.reason} · {reasonLabel(frame.reason)}</p>}
    {frame.selection_reason && <p>{frame.selection_reason}</p>}
    <div className="actions">
      <button disabled={busy} onClick={() => save({ favorite: !frame.favorite })}>{frame.favorite ? t.unfavorite : t.favorite}</button>
      <button disabled={busy} onClick={() => save({ status: frame.status === 'kept' ? 'discarded' : 'kept' })}>
        {frame.status === 'kept' ? t.discard : t.recover}
      </button>
    </div>
    <form onSubmit={event => { event.preventDefault(); save({ notes }) }}>
      <label>{t.notes}<textarea rows={3} value={notes} onChange={event => setNotes(event.currentTarget.value)} /></label>
      <button disabled={busy || notes === frame.notes}>{t.save}</button>
    </form>
  </>
}

export function Gallery({ api, videoId, filters, scenes, changed }: {
  api: Api; videoId: number; filters: Filters; scenes: Scene[]; changed: () => void
}) {
  const { pages, load, reset, error } = usePages(api, videoId, filters)
  const total = pages[0]?.total ?? 0
  const viewport = useRef<HTMLDivElement>(null)
  const [columns, setColumns] = useState(1)
  const [selection, setSelection] = useState<Set<number>>(() => new Set())
  const [focus, setFocus] = useState(0)
  const anchor = useRef<number | null>(null)
  const [detail, setDetail] = useState<Frame>()
  const [comparison, setComparison] = useState<Frame[]>([])
  const action = useAction()

  useEffect(() => {
    const element = viewport.current
    if (!element) return
    const observer = new ResizeObserver(entries => {
      setColumns(Math.min(7, Math.max(1, Math.floor(entries[0].contentRect.width / 185))))
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const virtual = useVirtualizer({
    count: Math.ceil(total / columns), getScrollElement: () => viewport.current, estimateSize: () => 180, overscan: 2,
  })
  const rows = virtual.getVirtualItems()
  const firstPage = Math.floor((rows[0]?.index ?? 0) * columns / PAGE_SIZE)
  const lastPage = Math.floor(Math.max(0, Math.min(total, ((rows.at(-1)?.index ?? 0) + 1) * columns) - 1) / PAGE_SIZE)
  useEffect(() => { void load(0).catch(() => undefined) }, [load])
  useEffect(() => {
    for (let page = firstPage; page <= lastPage; page++) void load(page).catch(() => undefined)
  }, [firstPage, lastPage, load])

  function select(index: number, range: boolean, toggle: boolean): void {
    setSelection(previous => selectIndex(previous, index, anchor.current, { range, toggle }))
    if (!range || anchor.current === null) anchor.current = index
    setFocus(index)
  }

  async function resolve(indices: Iterable<number> = selection): Promise<Frame[]> {
    const sorted = [...indices].sort((a, b) => a - b)
    const result: Frame[] = []
    const keys = new Set(sorted.map(index => Math.floor(index / PAGE_SIZE)))
    const resolved = new Map<number, FramePage>()
    for (const key of keys) resolved.set(key, await load(key))
    for (const index of sorted) {
      const frame = resolved.get(Math.floor(index / PAGE_SIZE))?.items[index % PAGE_SIZE]
      if (frame) result.push(frame)
    }
    return result
  }

  async function open(index: number): Promise<void> {
    const [frame] = await resolve([index])
    if (frame) setDetail(await api.get<Frame>(frameUrl(frame.id)))
  }

  async function mutate(frames: Frame[], patch: FramePatch | ((frame: Frame) => FramePatch)): Promise<void> {
    if (!frames.length) return
    try {
      for (const frame of frames) {
        const updated = await api.send<Frame>(frameUrl(frame.id), 'PATCH', typeof patch === 'function' ? patch(frame) : patch)
        setDetail(previous => previous?.id === updated.id ? updated : previous)
      }
    } finally {
      setSelection(new Set())
      anchor.current = null
      reset()
      changed()
    }
  }

  function keyboard(event: KeyboardEvent<HTMLDivElement>): void {
    if (!total || action.busy || detail || comparison.length || event.altKey) return
    const key = event.key.toLowerCase()
    const command = event.ctrlKey || event.metaKey
    if (command && key === 'a') {
      event.preventDefault()
      setSelection(new Set(Array.from({ length: total }, (_, index) => index)))
      return
    }
    if (command) return
    const steps: Record<string, number> = { arrowleft: -1, arrowright: 1, arrowup: -columns, arrowdown: columns }
    if (key in steps) {
      event.preventDefault()
      const next = Math.max(0, Math.min(total - 1, focus + steps[key]))
      select(next, event.shiftKey, false)
      virtual.scrollToIndex(Math.floor(next / columns))
      return
    }
    if (!['enter', 'f', 'delete', 'r'].includes(key)) return
    event.preventDefault()
    const current = Math.min(focus, total - 1)
    if (key === 'enter') void action.run(() => open(current))
    else void action.run(async () => mutate(await resolve(selection.size ? selection : [current]),
      frame => key === 'f' ? { favorite: !frame.favorite } : { status: key === 'delete' ? 'discarded' : 'kept' }))
  }

  return <>
    <div className="section-head gallery-head">
      <p>{total} · {t.selection} {selection.size}</p>
      <div className="actions">
        <button disabled={selection.size !== 2 || action.busy} onClick={() => void action.run(async () => setComparison(await resolve()))}>{t.compare}</button>
        <button disabled={!selection.size || action.busy} onClick={() => void action.run(async () => mutate(await resolve(), { status: 'discarded' }))}>{t.discard}</button>
        <button disabled={!selection.size || action.busy} onClick={() => void action.run(async () => mutate(await resolve(), { status: 'kept' }))}>{t.recover}</button>
      </div>
    </div>
    <p className="hint" id="gallery-shortcuts">{t.shortcuts}</p>
    <Alert error={error || (detail ? '' : action.error)} />
    {error && <button onClick={reset}>{t.retryLoad}</button>}
    {!error && !total && <p className="empty" role="status">{pages[0] ? t.noFrames : t.loading}</p>}
    <div ref={viewport} className={'gallery-scroll' + (total ? '' : ' empty-grid')} tabIndex={0}
      aria-label={t.gallery} aria-describedby="gallery-shortcuts" onKeyDown={keyboard}>
      <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
        {rows.map(row => <div key={row.key} className="gallery-row" style={{
          transform: 'translateY(' + row.start + 'px)', gridTemplateColumns: 'repeat(' + columns + ', minmax(0, 1fr))',
        }}>
          {Array.from({ length: Math.min(columns, total - row.index * columns) }, (_, column) => {
            const index = row.index * columns + column
            const frame = pages[Math.floor(index / PAGE_SIZE)]?.items[index % PAGE_SIZE]
            if (!frame) return <div key={index} className="skeleton">{t.loading}</div>
            const time = formatTime(frame.ts, true)
            return <div key={frame.id} className={'frame-card' + (selection.has(index) ? ' selected' : '')}>
              <button className="frame-trigger" tabIndex={-1} aria-pressed={selection.has(index)} disabled={action.busy}
                onClick={event => {
                  viewport.current?.focus({ preventScroll: true })
                  select(index, event.shiftKey, event.ctrlKey || event.metaKey)
                }} onDoubleClick={() => void action.run(() => open(index))}>
                <FrameImage api={api} id={frame.id} alt={t.frame + ' ' + time} />
                <span className="frame-meta"><strong>{time}</strong><span>{frame.favorite ? '★ ' : ''}{t.quality} {Math.round(frame.quality * 100)} %</span></span>
                {frame.status === 'discarded' && <span className="reason">{reasonLabel(frame.reason)}</span>}
              </button>
              <button className="external" tabIndex={-1} title={t.detail} aria-label={t.detail + ' ' + time}
                onClick={() => void action.run(() => open(index))}>↗</button>
            </div>
          })}
        </div>)}
      </div>
    </div>
    <Exports api={api} videoId={videoId} sceneId={filters.sceneId} selected={selection.size} resolve={resolve} />
    {detail && <Dialog title={t.detail} close={() => setDetail(undefined)}>
      <FrameDetail key={detail.id} frame={detail} api={api} scenes={scenes} busy={action.busy}
        save={patch => void action.run(() => mutate([detail], patch))} />
      <Alert error={action.error} />
    </Dialog>}
    {comparison.length > 0 && <Dialog title={t.compare} close={() => setComparison([])}>
      <div className="comparison">{comparison.map(frame => <figure key={frame.id}>
        <FrameImage api={api} id={frame.id} alt={t.frame + ' ' + formatTime(frame.ts, true)} large />
        <figcaption>{formatTime(frame.ts, true)} · {t.quality} {Math.round(frame.quality * 100)} %</figcaption>
        {frame.status === 'discarded' && <p>{reasonLabel(frame.reason)}</p>}
      </figure>)}</div>
    </Dialog>}
  </>
}
