import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createApi, TOKEN_KEY, videoUrl } from './api'
import type { Api, Job, Video, VideoDetail } from './api'
import { t } from './i18n'
import { formatTime } from './logic'
import { Alert, Dialog, errorText, FrameImage, useAction, useLoad } from './ui'
import { VideoPage } from './Video'

function Library({ api, revision }: { api: Api; revision: number }) {
  const [paths, setPaths] = useState('')
  const [imports, setImports] = useState(0)
  const action = useAction()
  const library = useLoad(useCallback(async signal => {
    const videos = await api.get<Video[]>('/videos', signal)
    return Promise.all(videos.map(video => api.get<VideoDetail>(videoUrl(video.id), signal)))
  }, [api, revision, imports]))

  return <>
    <header className="page-title"><h1>{t.library}</h1><p>{t.libraryIntro}</p></header>
    <section className="surface">
      <form className="import-form" onSubmit={event => {
        event.preventDefault()
        const data = new FormData(event.currentTarget)
        const list = paths.split(/\r?\n/).map(path => path.trim().replace(/^["'](.*)["']$/, '$1').trim()).filter(Boolean)
        if (!list.length) return
        void action.run(async () => {
          try {
            await api.send('/videos/import', 'POST', { paths: list, mode: data.get('mode') })
            setPaths('')
          } finally {
            setImports(value => value + 1)
          }
        })
      }}>
        <label>{t.paths}<textarea required rows={2} value={paths} onChange={event => setPaths(event.currentTarget.value)} /></label>
        <select name="mode" aria-label={t.import}><option value="reference">{t.reference}</option><option value="copy">{t.copy}</option></select>
        <button className="primary" disabled={action.busy || !paths.trim()}>{action.busy ? t.importing : t.import}</button>
      </form>
      <Alert error={action.error} />
    </section>
    <Alert error={library.error} />
    {!library.error && !library.data && <p className="empty">{t.loading}</p>}
    {library.data?.length === 0 && <p className="empty">{t.noVideos}</p>}
    <div className="library-grid">{library.data?.map(video => <a key={video.id} className="video-card" href={'#/video/' + video.id}>
      <FrameImage api={api} id={video.thumbnail_id} preview={videoUrl(video.id) + '/thumb'} alt={video.name} />
      <div className="video-summary"><h2>{video.name}</h2>
        <p>{formatTime(video.duration)} · {video.width} × {video.height}</p>
        <div className="counts"><span>{t.kept} {video.kept}</span><span>{t.discarded} {video.discarded}</span></div>
      </div>
    </a>)}</div>
  </>
}

function Jobs({ api, jobs, refresh, error }: { api: Api; jobs: Job[]; refresh: () => Promise<void>; error: string }) {
  const action = useAction()
  const actions = {
    queued: ['pause', 'cancel'], running: ['pause', 'cancel'], paused: ['resume', 'cancel'],
    done: [], failed: ['retry'], cancelled: ['retry'],
  } as const
  return <>
    <Alert error={action.error || error} />
    {!jobs.length && !error && <p>{t.noJobs}</p>}
    <div className="job-list">{jobs.map(job => <article key={job.id} className="job">
      <div className="section-head"><strong>{t[job.kind]} #{job.id}</strong><span>{t[job.status]} · {Math.round(job.progress * 100)} %</span></div>
      <progress aria-label={t[job.kind]} max={1} value={job.progress} />
      {job.error && <Alert error={job.error} />}
      <div className="actions">{actions[job.status].map(command =>
        <button key={command} disabled={action.busy} onClick={() => void action.run(async () => {
          await api.send('/jobs/' + job.id + '/' + command, 'POST')
          await refresh()
        })}>{t[command]}</button>)}</div>
    </article>)}</div>
  </>
}

function Workspace({ api }: { api: Api }) {
  const [hash, setHash] = useState(window.location.hash)
  const [jobs, setJobs] = useState<Job[]>([])
  const [jobError, setJobError] = useState('')
  const [jobsOpen, setJobsOpen] = useState(false)
  const [revision, setRevision] = useState(0)
  const terminal = useRef<string | undefined>(undefined)
  const poll = useRef<AbortController | null>(null)
  const refresh = useCallback(async () => {
    poll.current?.abort()
    const controller = new AbortController()
    poll.current = controller
    try {
      const result = await api.get<Job[]>('/jobs', controller.signal)
      if (controller.signal.aborted) return
      const signature = result.filter(job => ['done', 'failed', 'cancelled'].includes(job.status))
        .map(job => [job.id, job.status, job.seconds, job.progress].join(':')).join(',')
      if (terminal.current !== undefined && terminal.current !== signature) setRevision(current => current + 1)
      terminal.current = signature
      setJobs(result)
      setJobError('')
    } catch (failure) {
      if (!controller.signal.aborted) setJobError(errorText(failure))
    } finally {
      if (poll.current === controller) poll.current = null
    }
  }, [api])

  useEffect(() => {
    void refresh()
    const timer = window.setInterval(() => { if (!poll.current || poll.current.signal.aborted) void refresh() }, 1000)
    return () => { window.clearInterval(timer); poll.current?.abort() }
  }, [refresh])

  useEffect(() => {
    const follow = () => { setHash(window.location.hash); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  const match = /^#\/video\/([1-9]\d*)(\/informe)?$/.exec(hash)
  const id = match ? Number(match[1]) : null
  const running = jobs.filter(job => ['queued', 'running', 'paused'].includes(job.status)).length
  return <>
    <header className="top"><div className="top-inner">
      <a href="#/" className="brand"><span className="brand-mark" aria-hidden="true"><i /></span>FrameAtlas</a>
      <nav><a href="#/" aria-current={id === null ? 'page' : undefined}>{t.library}</a>
        <button onClick={() => setJobsOpen(true)}>{t.jobs}{running > 0 && <span className="job-count">{running}</span>}</button>
      </nav>
    </div></header>
    <main>
      {id !== null ? <VideoPage key={id} api={api} id={id} revision={revision} report={Boolean(match?.[2])}
        submitted={() => { setJobsOpen(true); void refresh() }} />
        : !hash || hash === '#/' ? <Library api={api} revision={revision} /> : <p className="empty">{t.noRoute}</p>}
    </main>
    {jobsOpen && <Dialog title={t.jobs} close={() => setJobsOpen(false)}>
      <Jobs api={api} jobs={jobs} refresh={refresh} error={jobError} />
    </Dialog>}
  </>
}

export function App({ initialToken }: { initialToken: string }) {
  const [token, setToken] = useState(initialToken)
  const [error, setError] = useState('')
  const api = useMemo(() => createApi(token, () => {
    if (localStorage.getItem(TOKEN_KEY) !== token) return
    localStorage.removeItem(TOKEN_KEY)
    setToken('')
    setError(t.invalidToken)
  }), [token])
  if (token) return <Workspace key={token} api={api} />
  return <main className="login">
    <form className="surface" onSubmit={event => {
      event.preventDefault()
      const value = new FormData(event.currentTarget).get('token')
      if (typeof value !== 'string' || !value.trim()) return
      localStorage.setItem(TOKEN_KEY, value.trim())
      setError('')
      setToken(value.trim())
    }}>
      <div className="brand"><span className="brand-mark" aria-hidden="true"><i /></span>FrameAtlas</div>
      <h1>{t.tokenTitle}</h1><p>{t.tokenHint}</p>
      <input aria-label={t.tokenTitle} name="token" type="password" autoComplete="off" autoFocus required />
      <button className="primary">{t.open}</button>
      <Alert error={error} />
    </form>
  </main>
}
