import type { Scene } from './api'

export function formatTime(seconds: number, precise = false): string {
  const milliseconds = Math.max(0, Math.round(seconds * 1000))
  const total = Math.floor(milliseconds / 1000)
  const part = (value: number) => String(value).padStart(2, '0')
  const hours = Math.floor(total / 3600)
  const clock = [part(Math.floor(total / 60) % 60), part(total % 60)].join(':')
  return (hours ? part(hours) + ':' : '') + clock +
    (precise ? '.' + String(milliseconds % 1000).padStart(3, '0') : '')
}

export function sceneSpan(scene: Scene, duration: number): { left: number; width: number } {
  if (duration <= 0) return { left: 0, width: 0 }
  const position = (time: number) => Math.max(0, Math.min(100, time / duration * 100))
  return { left: position(scene.start), width: Math.max(0, position(scene.end) - position(scene.start)) }
}

export function selectIndex(previous: ReadonlySet<number>, index: number, anchor: number | null,
  options: { range: boolean; toggle: boolean }): Set<number> {
  const selection = new Set(options.toggle ? previous : [])
  if (options.range && anchor !== null) {
    for (let value = Math.min(anchor, index); value <= Math.max(anchor, index); value++) selection.add(value)
  } else if (options.toggle && selection.has(index)) {
    selection.delete(index)
  } else {
    selection.add(index)
  }
  return selection
}
