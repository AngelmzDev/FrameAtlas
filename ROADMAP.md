# Roadmap

**FrameAtlas — Open-source visual intelligence and workflow automation for video analysis.**

Legend: ✅ done · 🔧 in progress · ⏳ planned. Nothing marked ⏳ is available yet.

## Core (phases 0–7)
0 Preparation ✅ · 1 MVP: import, extraction (interval/range/manual/keyframes) ✅ → scenes, duplicates, contact sheet, export, job queue 🔧 · 2 Library (collections, tags, favorites) ⏳ · 3 Creative tools (palettes, storyboards, moodboards) ⏳ · 4 Local AI (embeddings, semantic search) ⏳ · 5 AI Context Builder ⏳ · 6 Advanced (transcription, motion, comparator, datasets) ⏳ · 7 Distribution ⏳.

## Workflow engine (phases C1–C5) — starts after core phase B is reviewed
Two modes over the **same services**: *standard* (simple UI) and *advanced* (node editor). The editor extends the app; it never replaces it.
- **C1 Audit & architecture.** Review phase B, identify reusable services, define node contracts and the workflow schema, integrate the existing job queue. See ARCHITECTURE.md › Workflow engine.
- **C2 Execution engine.** Node registry, graph validation (types, cycles), dependency execution (sequential and parallel branches, conditions, batches, partial runs), results, errors, retries, cancel/pause/resume, persistence, content-addressed cache, tests proving equivalence with calling the services directly.
- **C3 Visual editor.** Node canvas (evaluate `@xyflow/react`), connections, parameters, per-node status and result preview, run node / run flow, save/import/export, starter templates, human-review node.
- **C4 Intelligent tools.** Visual analysis, optional local-AI nodes, semantic search, advanced AI Context Builder (reference packs), sequence analysis, scene comparison, production reports.
- **C5 Ecosystem.** Extension docs, batch automations and optional watched folders, shared workflows, optimization, distribution, real demo GIFs.

### Cross-cutting requirements (approved 2026-12-13)
Extensible, stable and efficient architecture takes priority over shipping many features quickly. Order of development is unchanged.
- **Full traceability:** every result records which run, node, version, parameters, inputs and source video/timestamp produced it.
- **Run history:** past runs and their exact configurations are kept, browsable, comparable and re-runnable.
- **Resource estimation before running:** estimated time, disk, RAM/VRAM and number of frames per node, shown (as estimates) before the run starts; limits can block a run.
- **Partial branch execution:** run only a chosen branch or "up to node N"; the rest stays untouched and cached.
- **Human review points:** a run parks at `Human Review` nodes until the user approves, edits or discards; decisions are recorded in the history.
- **Reproducibility record:** each run stores app, Python, FFmpeg and library versions, node versions and AI model id/hash. Reproducibility is best-effort and documented as such (GPU/driver and codec differences can change results).

Nodes are added only when the underlying service exists. No placeholder nodes.
