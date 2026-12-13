import { afterEach, describe, expect, it, vi } from 'vitest'
import { bootstrapToken, createApi, frameQuery, TOKEN_KEY } from './api'
import { formatTime, sceneSpan, selectIndex } from './logic'

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
  history.replaceState(null, '', '/')
})

describe('gallery', () => {
  it('combines favorites, scene and pagination without restricting status', () => {
    const url = new URL(frameQuery(4, { view: 'favorites', sceneId: 7 }, 100), location.origin)
    expect(url.pathname).toBe('/videos/4/frames')
    expect(Object.fromEntries(url.searchParams)).toEqual({ favorite: 'true', scene_id: '7', limit: '100', offset: '100' })
    expect(frameQuery(4, { view: 'discarded', sceneId: null }, 0)).toContain('status=discarded')
  })

  it('extends backwards from the anchor and supports toggling', () => {
    const previous = new Set([0, 5])
    expect(selectIndex(previous, 3, 5, { range: true, toggle: false })).toEqual(new Set([3, 4, 5]))
    expect(selectIndex(previous, 3, 5, { range: true, toggle: true })).toEqual(new Set([0, 3, 4, 5]))
    expect(selectIndex(previous, 5, 0, { range: false, toggle: true })).toEqual(new Set([0]))
    expect(previous).toEqual(new Set([0, 5]))
  })

  it('positions scenes relative to the full video and clamps the edges', () => {
    expect(sceneSpan({ id: 1, idx: 0, start: 5, end: 15 }, 20)).toEqual({ left: 25, width: 50 })
    expect(sceneSpan({ id: 2, idx: 1, start: 15, end: 22 }, 20)).toEqual({ left: 75, width: 25 })
    expect(sceneSpan({ id: 2, idx: 1, start: 0, end: 0 }, 0)).toEqual({ left: 0, width: 0 })
  })

  it('formats hours and carries rounding into the next minute', () => {
    expect(formatTime(3599.9999, true)).toBe('01:00:00.000')
    expect(formatTime(65.125, true)).toBe('01:05.125')
    expect(formatTime(9.2)).toBe('00:09')
  })
})

describe('API', () => {
  it('stores the launcher token and removes just its parameter', () => {
    history.replaceState(null, '', '/?token=secret&view=library#/video/2')
    expect(bootstrapToken()).toBe('secret')
    expect(localStorage.getItem(TOKEN_KEY)).toBe('secret')
    expect(location.search + location.hash).toBe('?view=library#/video/2')
  })

  it('uses the token for JSON and media, and handles expired credentials', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json([{ id: 1 }]))
      .mockResolvedValueOnce(new Response('image'))
      .mockResolvedValueOnce(Response.json({}, { status: 401 }))
    vi.stubGlobal('fetch', fetcher)
    const unauthorized = vi.fn()
    const api = createApi('secret', unauthorized)
    await expect(api.get('/videos')).resolves.toEqual([{ id: 1 }])
    await expect(api.image('/frames/1/thumb', new AbortController().signal)).resolves.toBeInstanceOf(Blob)
    for (const [, init] of fetcher.mock.calls) expect(new Headers(init?.headers).get('X-Token')).toBe('secret')
    await expect(api.get('/videos')).rejects.toThrow('token')
    expect(unauthorized).toHaveBeenCalledOnce()
  })

  it('preserves useful validation details and distinguishes network errors', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ detail: [{ loc: ['body', 'columns'], msg: 'Must be positive' }] }, { status: 422 }))
      .mockRejectedValueOnce(new TypeError())
    vi.stubGlobal('fetch', fetcher)
    const api = createApi('secret', vi.fn())
    await expect(api.send('/contact-sheet', 'POST', { columns: -1 })).rejects.toThrow('columns · Must be positive')
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('Content-Type')).toBe('application/json')
    await expect(api.get('/videos')).rejects.toThrow('conectar')
  })
})
