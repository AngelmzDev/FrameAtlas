import { useCallback, useMemo, useState } from 'react'
import { videoUrl } from './api'
import type { Api, Filters, Job, Scene, VideoDetail } from './api'
import { optionLabel, t } from './i18n'
import { formatTime, sceneSpan } from './logic'
import { Alert, FrameImage, numberValue, useAction, useLoad } from './ui'
import { Gallery } from './Gallery'
import { Report } from './Exports'

type Operation = Job['kind']

function Options({ values }: { values: readonly string[] }) {
  return <>{values.map(value => <option key={value} value={value}>{optionLabel(value)}</option>)}</>
}

function Operations({ api, id, submitted }: { api: Api; id: number; submitted: () => void }) {
  const [operation, setOperation] = useState<Operation>('scenes')
  const [method, setMethod] = useState('interval')
  const [dedup, setDedup] = useState('exact')
  const action = useAction()
  const extractRange = operation === 'extract' && method === 'range'
  const perScene = operation === 'extract' && (method === 'scene' || method === 'smart')
  async function submit(data: FormData): Promise<void> {
    const body = operation === 'scenes' ? {
      mode: data.get('mode'), threshold: numberValue(data, 'threshold'), min_duration: numberValue(data, 'min_duration'),
    } : operation === 'extract' ? {
      method, format: data.get('format'), interval: numberValue(data, 'interval'), per_scene: numberValue(data, 'per_scene'),
      start: numberValue(data, 'start'), end: numberValue(data, 'end'),
    } : { method: dedup, threshold: numberValue(data, 'threshold'), keep: data.get('keep') }
    await api.send(videoUrl(id) + '/' + operation, 'POST', body)
    submitted()
  }

  return <section className="surface">
    <div className="tabs" aria-label={t.method}>{(['scenes', 'extract', 'dedup'] as const).map(kind =>
      <button key={kind} aria-pressed={kind === operation} onClick={() => setOperation(kind)}>{t[kind]}</button>)}</div>
    <form className="fields" key={operation} onSubmit={event => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      void action.run(() => submit(data))
    }}>
      {operation === 'scenes' && <>
        <label>{t.method}<select name="mode"><Options values={['content', 'adaptive', 'threshold']} /></select></label>
        <label>{t.threshold}<input name="threshold" type="number" step="any" min="0.001" max="255" /></label>
        <label>{t.minDuration}<input name="min_duration" type="number" min="0" step="any" defaultValue="0.6" required /></label>
      </>}
      {operation === 'extract' && <>
        <label>{t.method}<select value={method} onChange={event => setMethod(event.currentTarget.value)}>
          <Options values={['interval', 'range', 'keyframes', 'scene', 'smart']} />
        </select></label>
        {(method === 'interval' || extractRange) &&
          <label>{t.interval}<input name="interval" type="number" step="any" min="0.001" defaultValue="1" required /></label>}
        {extractRange && <>
          <label>{t.start}<input name="start" type="number" step="any" min="0" defaultValue="0" required /></label>
          <label>{t.end}<input name="end" type="number" step="any" min="0.001" required /></label>
        </>}
        {perScene && <label>{t.perScene}<input name="per_scene" type="number" min="1" max="100" defaultValue="1" required /></label>}
        <label>{t.format}<select name="format"><option value="png">PNG</option><option value="jpeg">JPEG</option><option value="webp">WebP</option></select></label>
      </>}
      {operation === 'dedup' && <>
        <label>{t.method}<select value={dedup} onChange={event => setDedup(event.currentTarget.value)}>
          <Options values={['exact', 'phash', 'dhash', 'similarity']} />
        </select></label>
        {dedup !== 'exact' && <label>{t.threshold}<input key={dedup} name="threshold" type="number" min="0"
          max={dedup === 'similarity' ? 1 : 64} step={dedup === 'similarity' ? 'any' : 1} /></label>}
        <label>{t.keeper}<select name="keep"><Options values={['sharpest', 'representative', 'first', 'last']} /></select></label>
      </>}
      <button className="primary" type="submit" disabled={action.busy}>{action.busy ? t.working : t[operation]}</button>
    </form>
    <Alert error={action.error} />
  </section>
}

function Timeline({ api, video, scenes, selected, select, changed }: {
  api: Api; video: VideoDetail; scenes: Scene[]; selected: number | null;
  select: (id: number | null) => void; changed: () => void
}) {
  const active = scenes.find(scene => scene.id === selected)
  const next = active ? scenes[scenes.indexOf(active) + 1] : undefined
  const action = useAction()

  function edit(url: string, method: 'DELETE' | 'POST', body?: object): void {
    void action.run(async () => {
      const updated = await api.send<Scene[]>(url, method, body)
      if (!updated.some(scene => scene.id === selected)) select(null)
      changed()
    })
  }
  return <section className="surface">
    <div className="section-head"><h2>{t.timeline}</h2><span>{formatTime(video.duration)}</span></div>
    {scenes.length ? <>
      <div className="filmstrip" aria-label={t.timeline}>
        {scenes.map(scene => {
          const span = sceneSpan(scene, video.duration)
          const label = t.scene + ' ' + (scene.idx + 1) + ' · ' + formatTime(scene.start, true)
          return <button key={scene.id} title={label} aria-label={label} aria-pressed={selected === scene.id}
            style={{ left: span.left + '%', width: span.width + '%' }}
            onClick={() => select(selected === scene.id ? null : scene.id)}>
            <FrameImage api={api} id={video.scene_thumbnails[scene.id]} preview={'/scenes/' + scene.id + '/thumb'} alt={label} />
            <span>{scene.idx + 1}</span>
          </button>
        })}
      </div>
      {active && <form className="fields" key={active.id + ':' + active.start + ':' + active.end} onSubmit={event => {
        event.preventDefault()
        const timestamp = numberValue(new FormData(event.currentTarget), 'timestamp')
        if (timestamp !== undefined) edit('/scenes/' + active.id + '/split', 'POST', { timestamp })
      }}>
        <label>{t.splitTime}<input name="timestamp" type="number" step="any" min={active.start} max={active.end}
          defaultValue={Number(((active.start + active.end) / 2).toFixed(3))} required /></label>
        <button disabled={action.busy}>{t.split}</button>
        <button type="button" disabled={!next || action.busy} onClick={() => next &&
          edit('/scenes/merge', 'POST', { scene_ids: [active.id, next.id] })}>{t.merge}</button>
        <button type="button" disabled={action.busy} onClick={() => edit('/scenes/' + active.id, 'DELETE')}>{t.deleteScene}</button>
      </form>}
    </> : <p className="empty">{t.noScenes}</p>}
    <Alert error={action.error} />
  </section>
}

export function VideoPage({ api, id, revision, submitted, report }: {
  api: Api; id: number; revision: number; submitted: () => void; report: boolean
}) {
  const [detailRevision, setDetailRevision] = useState(0)
  const [sceneRevision, setSceneRevision] = useState(0)
  const [view, setView] = useState<Filters['view']>('kept')
  const [scene, setScene] = useState<number | null>(null)
  const overview = useLoad(useCallback(async signal => {
    const [video, scenes] = await Promise.all([
      api.get<VideoDetail>(videoUrl(id), signal), api.get<Scene[]>(videoUrl(id) + '/scenes', signal),
    ])
    return { video, scenes }
  }, [api, id, detailRevision, sceneRevision, revision]))
  const history = useLoad(useCallback(signal => report ? api.get<Job[]>('/jobs?video_id=' + id, signal)
    : Promise.resolve([]), [api, id, revision, report]))
  const sceneId = overview.data?.scenes.some(item => item.id === scene) ? scene : null
  const filters = useMemo(() => ({ view, sceneId }), [view, sceneId])

  if (!overview.data) return <><Alert error={overview.error} />{!overview.error && <p>{t.loading}</p>}</>
  const { video, scenes } = overview.data
  return <>
    <header className="page-title"><h1>{video.name}</h1>
      <p>{formatTime(video.duration, true)} · {video.width} × {video.height} · {video.fps.toFixed(2)} fps · {video.codec}</p>
    </header>
    <nav className="tabs">
      <a aria-current={!report ? 'page' : undefined} href={'#/video/' + id}>{t.gallery}</a>
      <a aria-current={report ? 'page' : undefined} href={'#/video/' + id + '/informe'}>{t.report}</a>
    </nav>
    <Alert error={overview.error || history.error} />
    {report ? (history.data ? <Report api={api} video={video} scenes={scenes} jobs={history.data} />
      : !history.error && <p>{t.loading}</p>) : <>
      <Operations api={api} id={id} submitted={submitted} />
      <Timeline api={api} video={video} scenes={scenes} selected={sceneId} select={setScene}
        changed={() => setSceneRevision(previous => previous + 1)} />
      <section>
        <div className="section-head filters">
          <div className="tabs">{(['kept', 'discarded', 'favorites'] as const).map(value =>
            <button key={value} aria-pressed={view === value} onClick={() => setView(value)}>{t[value]} {video[value]}</button>)}</div>
          <select aria-label={t.scene} value={sceneId ?? ''} onChange={event => setScene(Number(event.currentTarget.value) || null)}>
            <option value="">{t.allScenes}</option>
            {scenes.map(item => <option key={item.id} value={item.id}>{t.scene} {item.idx + 1} · {formatTime(item.start, true)}</option>)}
          </select>
        </div>
        <Gallery key={[view, sceneId, revision, sceneRevision].join(':')} api={api} videoId={id} filters={filters} scenes={scenes}
          changed={() => setDetailRevision(previous => previous + 1)} />
      </section>
    </>}
  </>
}
