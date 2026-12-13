import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { Api } from './api'
import { t } from './i18n'

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : t.apiError
}

export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    void load(controller.signal).then(result => {
      if (!controller.signal.aborted) setData(result)
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(errorText(failure))
    })
    return () => controller.abort()
  }, [load])
  return { data, error }
}

export function useAction() {
  const inFlight = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(action: () => Promise<void>): Promise<void> {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (failure) {
      setError(errorText(failure))
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }
  return { busy, error, run }
}

export function Alert({ error }: { error: string }) {
  return error ? <p className="alert" role="alert">{error}</p> : null
}

export function FrameImage({ api, id, alt, preview, large = false }: {
  api: Api; id?: number | null; alt: string; preview?: string; large?: boolean
}) {
  const [image, setImage] = useState<{ path: string; url: string }>()
  const [failed, setFailed] = useState<string>()
  const [visible, setVisible] = useState(large)
  const element = useRef<HTMLDivElement>(null)
  const path = id == null ? preview : '/frames/' + id + (large ? '/image' : '/thumb')
  useEffect(() => {
    if (visible || !element.current) return
    if (typeof IntersectionObserver === 'undefined') {
      setVisible(true)
      return
    }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) setVisible(true)
    }, { rootMargin: '200px' })
    observer.observe(element.current)
    return () => observer.disconnect()
  }, [visible])
  useEffect(() => {
    if (!path || !visible) return
    const controller = new AbortController()
    let url: string | undefined
    void api.image(path, controller.signal).then(blob => {
      if (controller.signal.aborted) return
      url = URL.createObjectURL(blob)
      setImage({ path, url })
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(path)
    })
    return () => {
      controller.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [api, path, visible])
  return <div ref={element} className={'media' + (large ? ' media-large' : '')}>
    {image && image.path === path
      ? <img src={image.url} alt={alt} loading={large ? 'eager' : 'lazy'} decoding="async" />
      : <span>{!path || failed === path ? t.noPreview : t.loading}</span>}
  </div>
}

export function Dialog({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return <dialog ref={ref} onCancel={event => { event.preventDefault(); close() }}>
    <div className="section-head"><h2>{title}</h2><button onClick={close}>{t.close}</button></div>
    {children}
  </dialog>
}

export function numberValue(data: FormData, key: string): number | undefined {
  const value = data.get(key)
  return typeof value === 'string' && value.trim() !== '' ? Number(value) : undefined
}
