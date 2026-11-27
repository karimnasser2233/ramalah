---
name: mazen-loop
description: >
  Mazen's coding loop — Grok Build's agent-loop design (plan → search →
  edit → test, parallel agents, memory across sessions) running on
  Ramalah's FREE models (Gemini / Groq / Ollama). Trigger when Mazen gets
  a coding task: implement a feature, fix a bug, or change code.
version: 1.0.0
status: wired to brain/mazen_loop.py — design copied from Grok Build (Apache 2.0 harness), NO xAI API, NO account, NO payment
---

# mazen-loop skill (Grok Build design, free models)

## What this is — and what it is NOT

Grok Build is xAI's terminal coding agent. Its **harness is open
source (Apache 2.0)** — the loop design is free to copy. The **model**
behind it (`grok-build-0.1`, $1/$2 per 1M) is paid and is NOT used.
Mazen runs the same loop shape on Ramalah's free roster (Gemini
flash-lite, Groq gpt-oss-120b, Ollama local). Copy the design, not
the model. No xAI API, no account, no key, no payment — ever.

## The loop (brain/mazen_loop.py — `MazenLoop`)

1. **PLAN** — break the task into numbered steps before touching
   code. If the brain is available, it writes the plan; otherwise a
   fixed template plan is used. No code is written in this state.
2. **SEARCH** — grep the workdir for the pattern (files, anchors,
   existing implementations). Read before editing; never rewrite
   what already exists.
3. **EDIT** — one exact-text replacement at a time
   (`MazenLoop.edit(path, old_text, new_text)`). Before the write,
   take a vault snapshot (`versions/snapshot.py --tag mazen-<id>`)
   when the helper exists; when it is missing, log
   "no snapshot available" — never silently.
4. **TEST** — `py_compile` every changed file (syntax gate). A file
   that fails compile is not kept.
5. **VERIFY** — a behaviour probe (a callable returning truthy) must
   pass. Syntax is not behaviour: a change that compiles but breaks
   the probe is rolled back and logged.
6. **DONE / FAILED** — the session (task + every step) is appended
   to `brain/mazen_loop_log.json` (max 100 sessions). That log IS
   the memory across sessions: `resume_last_session()` returns the
   last session so the next run continues instead of restarting.

## Parallel agents

Independent subtasks run in parallel with `run_parallel(subtasks,
worker_fn)` — one thread per subtask, no shared writes. Use it for:
independent file searches, independent small edits in different
files, independent test runs. Never parallelise edits to the SAME
file.

## Headless mode

`python brain/mazen_loop.py --task "<task>"` runs plan-only headless
and prints the session JSON. Full headless runs (plan → edit → test)
are driven by the caller passing a `brain_respond` callable and
calling the states in order — the module never calls the network
itself.

## Safety rules (non-negotiable)

- Snapshot before write; test after write; verify before DONE.
- A failed test or probe = FAILED, logged, no silent apply.
- Big/risky changes (multi-file, auth, network, deletions) still
  need Karim's yes (approval tiers, v3c #107) — the loop drafts,
  Karim approves.
- No credentials, keys, or payments anywhere in the loop.
- Never edit `brain/tools.json` or the server directly — new tools
  go through `brain/tool_defs/` + `brain/tools_impl/` (Batch A
  merges them).
