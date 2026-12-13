export const t = {
  library: 'Biblioteca', jobs: 'Trabajos', gallery: 'Galería', report: 'Informe de evaluación',
  import: 'Importar', paths: 'Rutas de archivos o carpetas de tu disco, no enlaces (una por línea)', importing: 'Importando…',
  reference: 'Referencia', copy: 'Copia', noVideos: 'Aún no hay vídeos en la biblioteca.',
  libraryIntro: 'Importa tus vídeos para explorar y evaluar sus fotogramas.',
  tokenTitle: 'Pega tu token', tokenHint: 'Lo encontrarás en el archivo <home>/token.txt.',
  open: 'Entrar', invalidToken: 'El token falta o no es válido.', network: 'No se pudo conectar con FrameAtlas.',
  apiError: 'La operación no se pudo completar', loading: 'Cargando…', close: 'Cerrar',
  kept: 'Conservados', discarded: 'Descartados', favorites: 'Favoritos', allScenes: 'Todas las escenas',
  noFrames: 'No hay fotogramas para estos filtros.', noPreview: 'Sin miniatura',
  noScenes: 'Todavía no hay escenas detectadas.', noJobs: 'Todavía no hay trabajos.',
  select: 'Seleccionar', compare: 'Comparar', selection: 'Selección', notes: 'Notas', save: 'Guardar notas',
  recover: 'Recuperar', discard: 'Descartar', favorite: 'Marcar favorito', unfavorite: 'Quitar favorito',
  detail: 'Detalle del fotograma', scene: 'Escena', quality: 'Calidad', brightness: 'Brillo', sharpness: 'Nitidez',
  reason: 'Motivo', noReason: 'Sin motivo registrado', time: 'Instante', none: '—', timeline: 'Escenas del vídeo',
  split: 'Dividir', merge: 'Fusionar con la siguiente', deleteScene: 'Eliminar escena',
  splitTime: 'Instante del corte (s)', method: 'Método', threshold: 'Umbral', minDuration: 'Duración mínima (s)',
  interval: 'Intervalo (s)', start: 'Inicio (s)', end: 'Fin (s)', format: 'Formato', perScene: 'Por escena',
  keeper: 'Qué conservar', extract: 'Extraer', scenes: 'Detectar escenas', dedup: 'Duplicados',
  pause: 'Pausar', resume: 'Reanudar', cancel: 'Cancelar', retry: 'Reintentar',
  queued: 'En cola', running: 'En curso', paused: 'En pausa', cancelled: 'Cancelado', failed: 'Fallido', done: 'Completado',
  export: 'Exportar', scope: 'Alcance', wholeVideo: 'Vídeo completo (conservados)', sceneScope: 'Escena (conservados)',
  images: 'Imágenes', contact: 'Hoja de contacto', width: 'Ancho', height: 'Alto',
  thumbWidth: 'Ancho de miniatura', thumbHeight: 'Alto de miniatura', columns: 'Columnas',
  timestamps: 'Marcas de tiempo', numbers: 'Números', resultPath: 'Ruta de exportación', working: 'Procesando…',
  sceneCount: 'Número de escenas', averageScene: 'Duración media de escena', newFrames: 'Fotogramas nuevos',
  jobTime: 'Tiempo de trabajo', jobRuns: 'Trabajos completados', evaluationSheets: 'Generar hojas de evaluación',
  noSheet: 'No hay fotogramas para generar la hoja.', reportHint: 'Los recuentos por método suman los fotogramas nuevos registrados en trabajos completados. El tiempo incluye las pausas durante la ejecución.',
  shortcuts: 'Flechas para moverte · Enter para abrir · F para favoritos · Supr para descartar · R para recuperar',
  noRoute: 'Página no encontrada', retryLoad: 'Volver a cargar', frame: 'Fotograma',
  options: {
    content: 'Contenido', adaptive: 'Adaptativo', threshold: 'Umbral (fundidos)',
    interval: 'Intervalo', range: 'Rango', keyframes: 'Fotogramas clave', scene: 'Por escena',
    smart: 'Inteligente', manual: 'Manual', exact: 'Exacto', perceptual: 'pHash', dhash: 'dHash',
    phash: 'pHash', representative: 'Representativo', similarity: 'Similitud', sharpest: 'Más nítido', first: 'Primero', last: 'Último',
  },
  reasons: {
    manual: 'Descarte manual', duplicate: 'Duplicado', blurry: 'Desenfoque', black: 'Negro',
    white: 'Blanco', underexposed: 'Subexpuesto', overexposed: 'Sobreexpuesto',
  } as Record<string, string>,
} as const

export function reasonLabel(reason: string): string {
  if (!reason) return t.noReason
  if (reason.startsWith('duplicate:')) return t.reasons.duplicate + ' · ' + optionLabel(reason.slice('duplicate:'.length))
  return reason.split(',').map(value => t.reasons[value] ?? value).join(', ')
}

export function optionLabel(option: string): string {
  return (t.options as Record<string, string>)[option] ?? option
}
