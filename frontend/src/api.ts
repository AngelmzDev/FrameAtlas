import { t } from './i18n'

export type Status = 'kept' | 'discarded'
export interface Video {
  id: number
  name: string
  duration: number
  width: number
  height: number
  fps: number
  codec: string
}
export interface VideoDetail extends Video {
  kept: number
  discarded: number
  favorites: number
  discard_reasons: Record<string, number>
  thumbnail_id: number | null
  scene_thumbnails: Record<number, number>
}
export interface Scene { id: number; idx: number; start: number; end: number }
export interface Frame {
  id: number
  ts: number
  scene_id: number | null
  status: Status
  reason: string
  selection_reason: string
  quality: number
  brightness: number
  sharpness: number
  favorite: boolean
  notes: string
}
export interface FramePage { items: Frame[]; total: number }
export interface Job {
  id: number
  kind: 'extract' | 'scenes' | 'dedup'
  status: 'queued' | 'running' | 'paused' | 'done' | 'failed' | 'cancelled'
  progress: number
  error: string | null
  result: { count?: number } | null
  options?: { method?: string; mode?: string }
  seconds?: number
}
export interface Filters { view: 'kept' | 'discarded' | 'favorites'; sceneId: number | null }
export type FramePatch = Partial<Pick<Frame, 'status' | 'favorite' | 'notes'>>
export const PAGE_SIZE = 100
export const TOKEN_KEY = 'frameatlas.token'

export function bootstrapToken(): string {
  const url = new URL(window.location.href)
  if (url.searchParams.has('token')) {
    const token = url.searchParams.get('token')?.trim() ?? ''
    if (token) localStorage.setItem(TOKEN_KEY, token)
    url.searchParams.delete('token')
    history.replaceState(history.state, '', url.pathname + url.search + url.hash)
  }
  return localStorage.getItem(TOKEN_KEY) ?? ''
}

function detailMessage(body: unknown): string {
  if (!body || typeof body !== 'object' || !('detail' in body)) return ''
  const detail = body.detail
  if (typeof detail === 'string') return detail
  if (!Array.isArray(detail)) return ''
  return detail.flatMap((issue: unknown) => {
    if (!issue || typeof issue !== 'object' || !('msg' in issue) || typeof issue.msg !== 'string') return []
    const location = 'loc' in issue && Array.isArray(issue.loc) ? issue.loc.slice(1).join('.') : ''
    return [location ? location + ' · ' + issue.msg : issue.msg]
  }).join(' / ')
}

export function createApi(token: string, onUnauthorized: () => void) {
  async function request(path: string, init?: RequestInit): Promise<Response> {
    const headers = new Headers(init?.headers)
    headers.set('X-Token', token)
    if (init?.body) headers.set('Content-Type', 'application/json')
    const response = await fetch('/api' + path, { ...init, headers }).catch((error: unknown) => {
      if (init?.signal?.aborted) throw error
      throw new Error(t.network)
    })
    if (response.status === 401) {
      onUnauthorized()
      throw new Error(t.invalidToken)
    }
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null)
      const detail = detailMessage(body)
      throw new Error([t.apiError + ' (' + response.status + ')', detail].filter(Boolean).join(' · '))
    }
    return response
  }
  return {
    async get<T>(path: string, signal?: AbortSignal): Promise<T> {
      return (await request(path, { signal })).json() as Promise<T>
    },
    async send<T>(path: string, method: 'POST' | 'PATCH' | 'DELETE', body?: object): Promise<T> {
      return (await request(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })).json() as Promise<T>
    },
    async image(path: string, signal: AbortSignal): Promise<Blob> {
      return (await request(path, { signal })).blob()
    },
  }
}

export type Api = ReturnType<typeof createApi>
export const videoUrl = (id: number) => '/videos/' + id
export const frameUrl = (id: number) => '/frames/' + id

export function frameQuery(videoId: number, filters: Filters, offset: number): string {
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) })
  if (filters.view === 'favorites') query.set('favorite', 'true')
  else query.set('status', filters.view)
  if (filters.sceneId !== null) query.set('scene_id', String(filters.sceneId))
  return videoUrl(videoId) + '/frames?' + query
}

export async function collectFrames(api: Api, videoId: number, filters: Filters, total: number): Promise<Frame[]> {
  const frames: Frame[] = []
  for (let offset = 0; offset < total; offset += PAGE_SIZE) {
    const page = await api.get<FramePage>(frameQuery(videoId, filters, offset))
    frames.push(...page.items)
  }
  return frames
}
