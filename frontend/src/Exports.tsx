import { useState } from 'react'
import type { Api, Frame, Job, Scene, VideoDetail } from './api'
import { collectFrames } from './api'
import { optionLabel, reasonLabel, t } from './i18n'
import { formatTime } from './logic'
import { Alert, numberValue, useAction } from './ui'

interface ExportResult { path: string }
type Scope = 'selection' | 'video' | 'scene'

export function Exports({ api, videoId, sceneId, selected, resolve }: {
  api: Api; videoId: number; sceneId: number | null; selected: number; resolve: () => Promise<Frame[]>
}) {
  const [scope, setScope] = useState<Scope>()
  const [kind, setKind] = useState<'export' | 'contact-sheet'>('export')
  const [path, setPath] = useState('')
  const action = useAction()
  const effective = scope === 'selection' && !selected || scope === 'scene' && sceneId === null
    ? 'video' : scope ?? (selected ? 'selection' : sceneId !== null ? 'scene' : 'video')

  async function submit(data: FormData): Promise<void> {
    setPath('')
    const selection = effective === 'selection' ? { frame_ids: (await resolve()).map(frame => frame.id) }
      : effective === 'scene' ? { scene_id: sceneId } : { video_id: videoId }
    const format = data.get('format')
    const options = kind === 'export'
      ? { width: numberValue(data, 'width'), height: numberValue(data, 'height') }
      : { columns: numberValue(data, 'columns'), thumbnail_width: numberValue(data, 'thumbWidth'),
          thumbnail_height: numberValue(data, 'thumbHeight'), timestamps: data.has('timestamps'), numbers: data.has('numbers') }
    const result = await api.send<ExportResult>('/' + kind, 'POST', { ...selection, format, ...options })
    setPath(result.path)
  }

  return <details className="surface export"><summary>{t.export}</summary>
    <form className="fields" onSubmit={event => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      void action.run(() => submit(data))
    }}>
      <label>{t.scope}<select value={effective} onChange={event => setScope(event.currentTarget.value as Scope)}>
        <option value="selection" disabled={!selected}>{t.selection} ({selected})</option>
        <option value="video">{t.wholeVideo}</option>
        <option value="scene" disabled={sceneId === null}>{t.sceneScope}</option>
      </select></label>
      <label>{t.export}<select value={kind} onChange={event => setKind(event.currentTarget.value === 'export' ? 'export' : 'contact-sheet')}>
        <option value="export">{t.images}</option><option value="contact-sheet">{t.contact}</option>
      </select></label>
      <label>{t.format}<select key={kind} name="format">
        <option value="png">PNG</option><option value="jpeg">JPEG</option>
        {kind === 'export' ? <option value="webp">WebP</option> : <option value="pdf">PDF</option>}
      </select></label>
      {kind === 'export' ? <>
        <label>{t.width}<input name="width" type="number" min="1" max="8192" /></label>
        <label>{t.height}<input name="height" type="number" min="1" max="8192" /></label>
      </> : <>
        <label>{t.columns}<input name="columns" type="number" min="1" max="100" defaultValue="4" required /></label>
        <label>{t.thumbWidth}<input name="thumbWidth" type="number" min="1" max="2048" defaultValue="240" required /></label>
        <label>{t.thumbHeight}<input name="thumbHeight" type="number" min="1" max="2048" defaultValue="160" required /></label>
        <label className="check"><input name="timestamps" type="checkbox" defaultChecked />{t.timestamps}</label>
        <label className="check"><input name="numbers" type="checkbox" />{t.numbers}</label>
      </>}
      <button className="primary" disabled={action.busy}>{action.busy ? t.working : t.export}</button>
    </form>
    <Alert error={action.error} />
    {path && <p role="status">{t.resultPath} <code>{path}</code></p>}
  </details>
}

function download(name: string, content: string, type: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function Report({ api, video, scenes, jobs }: { api: Api; video: VideoDetail; scenes: Scene[]; jobs: Job[] }) {
  const action = useAction()
  const [paths, setPaths] = useState<Partial<Record<'kept' | 'discarded', string[]>>>({})
  const average = scenes.length ? scenes.reduce((sum, scene) => sum + scene.end - scene.start, 0) / scenes.length : 0
  const completed = jobs.filter(job => job.status === 'done')
  const methods = new Map<string, number>()
  for (const job of completed) {
    const method = job.options?.method
    if (job.kind === 'extract' && method) methods.set(method, (methods.get(method) ?? 0) + (job.result?.count ?? 0))
  }
  const metrics = [[t.kept, video.kept], [t.discarded, video.discarded], [t.favorites, video.favorites],
    [t.sceneCount, scenes.length], [t.averageScene, scenes.length ? formatTime(average, true) : t.none]] as const
  const totals = (['scenes', 'extract', 'dedup'] as const).map(kind => {
    const group = completed.filter(job => job.kind === kind)
    const timed = group.flatMap(job => job.seconds === undefined ? [] : [job.seconds])
    return { kind, runs: group.length, seconds: timed.length ? timed.reduce((sum, seconds) => sum + seconds, 0) : null }
  })
  const reasons = Object.entries(video.discard_reasons)
  const sets = [
    { title: t.report, headings: ['', ''], rows: metrics },
    { title: t.newFrames, headings: [t.method, t.newFrames], rows: [...methods].map(([key, count]) => [optionLabel(key), count]) },
    { title: t.discarded, headings: [t.reason, t.discarded], rows: reasons.map(([reason, count]) => [reasonLabel(reason), count]) },
    { title: t.jobTime, headings: [t.jobs, t.jobRuns, t.jobTime], rows: totals.map(row =>
      [t[row.kind], row.runs, row.seconds === null ? t.none : formatTime(row.seconds, true)]) },
  ]
  function save(format: 'json' | 'md'): void {
    const payload = {
      video: { id: video.id, name: video.name }, kept: video.kept, discarded: video.discarded, favorites: video.favorites,
      sceneCount: scenes.length, averageSceneSeconds: average, framesByMethod: Object.fromEntries(methods),
      discardedByReason: video.discard_reasons, jobTimes: totals,
      jobs: jobs.map(({ id, kind, status, seconds, options, result }) => ({ id, kind, status, seconds, options, count: result?.count })),
    }
    const markdown = ['# ' + t.report, video.name, ...sets.flatMap(({ title, headings, rows }) => [
      '## ' + title, '| ' + headings.join(' | ') + ' |\n| ' + headings.map(() => '---').join(' | ') + ' |\n' +
        rows.map(row => '| ' + row.map(value => String(value).replaceAll('|', '\\|')).join(' | ') + ' |').join('\n'),
    ]), t.reportHint].join('\n\n')
    download('frameatlas-' + video.id + '.' + format,
      format === 'json' ? JSON.stringify(payload, null, 2) : markdown, format === 'json' ? 'application/json' : 'text/markdown')
  }

  async function sheets(): Promise<void> {
    setPaths({})
    const results = await Promise.allSettled((['kept', 'discarded'] as const).map(async status => {
      const frames = await collectFrames(api, video.id, { view: status, sceneId: null }, video[status])
      if (!frames.length) return
      const framesPerSheet = 1200
      for (let offset = 0; offset < frames.length; offset += framesPerSheet) {
        const batch = frames.slice(offset, offset + framesPerSheet)
        const name = frames.length > framesPerSheet ? status + '-' + (offset / framesPerSheet + 1) : status
        const result = await api.send<ExportResult>('/contact-sheet', 'POST', {
          frame_ids: batch.map(frame => frame.id), columns: 6, numbers: true,
          thumbnail_width: 120, thumbnail_height: 80, name,
        })
        setPaths(previous => ({ ...previous, [status]: [...(previous[status] ?? []), result.path] }))
      }
    }))
    const failure = results.find(result => result.status === 'rejected')
    if (failure?.status === 'rejected') throw failure.reason
  }

  return <section className="surface">
    <div className="section-head"><h2>{t.report}</h2><div className="actions">
      <button onClick={() => save('json')}>JSON</button><button onClick={() => save('md')}>Markdown</button>
    </div></div>
    <p>{t.reportHint}</p>
    <div className="report-grid">{sets.map(({ title, headings, rows }) => <section key={title}>
      <h3>{title}</h3>
      <table>
        {headings.some(Boolean) && <thead><tr>{headings.map(heading => <th key={heading}>{heading}</th>)}</tr></thead>}
        <tbody>{rows.map(row => <tr key={row[0]}>{row.map((value, index) => <td key={index}>{value}</td>)}</tr>)}</tbody>
      </table>
    </section>)}</div>
    <button className="primary" disabled={action.busy || !video.kept && !video.discarded}
      onClick={() => void action.run(sheets)}>{action.busy ? t.working : t.evaluationSheets}</button>
    <Alert error={action.error} />
    {(['kept', 'discarded'] as const).map(status => paths[status] || !video[status]
      ? <div className="evaluation-paths" key={status}><h3>{t[status]}</h3>
        {paths[status]?.map(path => <p key={path}><code>{path}</code></p>) ?? <p>{t.noSheet}</p>}
      </div> : null)}
  </section>
}
