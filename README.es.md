<p align="center"><a href="README.md"><b>🇬🇧 Read in English → README.md</b></a> &nbsp;·&nbsp; 🇪🇸 Español (estás aquí)</p>

<p align="center"><img src="assets/banner.png" alt="FrameAtlas — analiza vídeos, extrae y organiza referencias visuales" width="100%"></p>

# FrameAtlas

**Inteligencia visual y automatización de flujos de trabajo de código abierto para el análisis de vídeo.**

> [!TIP]
> **🤖 Deja que la IA lo instale por ti**
> Copia este prompt en **Claude Code**, **Codex CLI** o cualquier agente de código que pueda ejecutar comandos en la terminal. Clona el repositorio, instala todo, ejecuta las pruebas y arranca FrameAtlas.
>
> ````text
> Instálame FrameAtlas en este equipo y comprueba que funciona.
>
> Repositorio: https://github.com/AngelmzDev/FrameAtlas
>
> Reglas:
> - Trabaja solo dentro de una carpeta nueva llamada FrameAtlas (en mi carpeta de proyectos o personal).
> - No modifiques, muevas ni borres ningún vídeo mío. No subas nada a ningún sitio.
> - No uses permisos de administrador. Pregúntame antes de instalar software del sistema (Git, uv, Python, FFmpeg).
>
> Pasos (Windows, PowerShell):
> 1. Comprueba que git, ffmpeg y ffprobe funcionan (ffmpeg -version, ffprobe -version). Si falta FFmpeg, dime cómo instalarlo (por ejemplo con winget, o desde https://ffmpeg.org/download.html) y pregúntame antes de hacerlo.
> 2. git clone https://github.com/AngelmzDev/FrameAtlas.git y entra en FrameAtlas.
> 3. Instala uv si falta (pregunta antes). Después ejecuta:
>    uv venv --python 3.13 backend\.venv
>    uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements.txt
> 4. Ejecuta las pruebas: backend\.venv\Scripts\python -m pytest
>    Deben pasar todas. Si alguna falla, enséñame el error y detente.
> 5. Arranca el servidor en segundo plano: backend\.venv\Scripts\python backend\serve.py
>    Comprueba que http://127.0.0.1:8090/api/health responde {"status":"ok"}.
> 6. Lee la sección «Cómo usarlo» del README.es.md. Pídeme la ruta de uno de mis vídeos, impórtalo con el modo "reference" (así no se copia ni se cambia el original), detecta sus escenas y enséñame los fotogramas que extraiga.
>
> Al final, cuéntame qué hiciste, qué funcionó, qué falló y cómo volver a arrancar FrameAtlas la próxima vez.
> ````
>
> Pregunta antes de instalar software del sistema, no toca tus vídeos y no sube nada a ningún sitio.

Importa vídeos, detecta sus escenas, extrae los mejores fotogramas, elimina duplicados y conserva una biblioteca de referencias visuales, todo en local y sin que tus archivos salgan de tu equipo. Pensado para ilustradores, diseñadores, animadores, editores e investigadores que estudian cómo se construyen las historias visuales.

> **Estado: desarrollo temprano (v0.1).** El motor de procesamiento y su API local funcionan y están probados; la interfaz visual es el siguiente hito. Esta página indica exactamente qué existe hoy y qué no.

## Contenido
[Qué hace](#qué-hace-hoy) · [Próximamente](#próximamente) · [Descarga e instalación](#descarga-e-instalación-windows) · [Cómo usarlo](#cómo-usarlo) · [Cómo funciona](#cómo-funciona) · [Privacidad y derechos](#privacidad-y-derechos) · [Documentación](#documentación) · [Contribuir](#contribuir)

## Qué hace hoy
| Función | Estado |
|---|---|
| Importar vídeos por referencia o por copia (MP4, MKV, MOV, AVI, WEBM, M4V), metadatos con FFprobe | ✅ |
| Extracción de fotogramas: cada *N* segundos, por rango, un instante concreto, fotogramas clave | ✅ |
| **Detección de escenas** (contenido, adaptativa, fundidos) con división / fusión / edición manual | ✅ |
| **Extracción inteligente**: fotogramas nítidos y variados, lejos de las transiciones; uno por escena | ✅ |
| **Eliminación de duplicados**: exactos y perceptuales; reversible, cada descarte conserva su motivo | ✅ |
| Puntuación de calidad (borrosidad, negro/blanco, exposición) que **no** descarta dibujos minimalistas por tener pocos detalles | ✅ |
| Hojas de contacto (PNG, JPEG, PDF) y exportación de imágenes | ✅ |
| Cola de trabajos en segundo plano: progreso, pausa, cancelar, reintentar, recuperación tras reiniciar | ✅ |
| API local protegida con token; los originales son de solo lectura | ✅ |
| 41 pruebas automáticas con vídeos sintéticos | ✅ |

## Próximamente
Interfaz visual (biblioteca, galería, revisión) → paletas de color, storyboards, moodboards → IA local opcional (búsqueda semántica, clasificación) → paquetes de referencias para IA → **flujos de trabajo** reutilizables con editor de nodos → transcripción y análisis de movimiento. Consulta [ROADMAP.md](ROADMAP.md). Nada de esta lista está disponible todavía.

## Descarga e instalación (Windows)
```powershell
git clone https://github.com/AngelmzDev/FrameAtlas.git
cd FrameAtlas

# crea el entorno con uv (descarga el Python 3.13 adecuado) ...
uv venv --python 3.13 backend\.venv
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements.txt
# ... o con un Python 3.13 que ya tengas:
#   py -3.13 -m venv backend\.venv ; backend\.venv\Scripts\python -m pip install -r backend\requirements.txt

# arranca el servidor local
backend\.venv\Scripts\python backend\serve.py        # http://127.0.0.1:8090
```
Instala antes [FFmpeg](https://ffmpeg.org/download.html) y comprueba que `ffmpeg -version` y `ffprobe -version` funcionan en una terminal. Tus datos (biblioteca, fotogramas, miniaturas, exportaciones) van a `%USERPROFILE%\FrameAtlas`; cámbialo con la variable de entorno `FRAMEATLAS_HOME`. Tus vídeos originales **nunca se modifican**.

## Cómo usarlo
Hasta que llegue la interfaz visual, FrameAtlas se maneja con su API local. Abre una segunda ventana de PowerShell:
```powershell
$api = "http://127.0.0.1:8090"
$h   = @{ "X-Token" = (Get-Content "$env:USERPROFILE\FrameAtlas\token.txt").Trim() }
function Call($m, $p, $b) { Invoke-RestMethod -Method $m -Uri "$api$p" -Headers $h -ContentType "application/json" -Body $b }

# 1. importa un vídeo (reference = se queda donde está; copy = se copia a la biblioteca)
Call Post /api/videos/import '{"path":"C:\\videos\\demo.mp4","mode":"reference"}'

# 2. detecta escenas y elige un fotograma representativo por escena (vídeo con id 1)
Call Post /api/videos/1/scenes '{"mode":"content"}'          # devuelve un job_id
Call Get  /api/jobs/1                                        # progreso, resultado, errores
Call Post /api/videos/1/extract '{"method":"scene","format":"png"}'

# 3. o deja que FrameAtlas elija fotogramas variados, nítidos y sin transiciones
Call Post /api/videos/1/extract '{"method":"smart"}'

# 4. agrupa casi-duplicados (no se borra nada: los descartados se pueden recuperar)
Call Post /api/videos/1/dedup '{"method":"perceptual","threshold":6,"keep":"sharpest"}'

# 5. revisa y exporta una hoja de contacto o las imágenes
Call Get  /api/videos/1/frames
Call Post /api/contact-sheet '{"video_id":1,"columns":6,"format":"png","timestamps":true}'
Call Post /api/export '{"video_id":1,"format":"png"}'
```
Otros métodos de extracción: `interval` (cada *N* segundos), `range`, `keyframes`, `manual`. Cada fotograma descartado conserva su **motivo** y se recupera con `PATCH /api/frames/{id}` (`{"status":"kept"}`). Documentación interactiva de la API: `http://127.0.0.1:8090/docs`.

## Cómo funciona
```
 vídeo ──► FFprobe ──► escenas (PySceneDetect) ──► fotogramas (OpenCV) ──► calidad + pHash ──► biblioteca SQLite
                                                                       └─► duplicados (reversibles) ──► hojas de contacto / exportación
```
FastAPI + SQLite (sin servicios externos), FFmpeg/FFprobe, OpenCV, PySceneDetect, ImageHash y Pillow. Sobre la misma API se está construyendo una interfaz en React. Detalles en [ARCHITECTURE.md](ARCHITECTURE.md).

## Privacidad y derechos
Local primero: sin subidas, sin telemetría, sin cuenta. La IA es opcional y nunca será obligatoria. FrameAtlas guarda el vídeo de origen y el instante de cada fotograma para que siempre sepas de dónde viene una referencia. Eres responsable de procesar solo material que tengas derecho a usar; estudia técnicas y estilos, no reproduzcas el trabajo de otros. No elude DRM ni restricciones de plataformas.

## Documentación
[ARCHITECTURE.md](ARCHITECTURE.md) · [ROADMAP.md](ROADMAP.md) · [PROJECT_STATUS.md](PROJECT_STATUS.md) · [TESTING.md](TESTING.md) · [DECISIONS.md](DECISIONS.md) · [CHANGELOG.md](CHANGELOG.md) · [SECURITY.md](SECURITY.md) · [AGENTS.md](AGENTS.md)

## Contribuir
Las incidencias y pull requests son bienvenidas; consulta [CONTRIBUTING.md](CONTRIBUTING.md). Ejecuta antes las pruebas: `backend\.venv\Scripts\python -m pytest`.

## Licencia
[MIT](LICENSE)
