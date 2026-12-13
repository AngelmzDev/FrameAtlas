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

Nodes are added only when the underlying service exists. No placeholder nodes.
