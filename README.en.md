<div align="center">
  <img src="./assets/logo.png" alt="ANYI — Super Agent PM logo" width="108" height="108" />

  <h1>SuperAgent-PM-Skill — Universal Project Management Skill</h1>

  <p><strong>A cross-host Agent Skill (<code>SKILL.md</code> standard) &amp; zero-dependency verification suite that turns complex multi-agent projects from ad-hoc coordination into deterministic, auditable project governance.</strong></p>

  <p>
    <a href="./README.md">简体中文</a> | <strong>English</strong>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Agent_Skill-SKILL.md_(AAIF_Standard)-FF6A00.svg?style=flat-square" alt="Agent Skill: SKILL.md Standard" />
    <img src="https://img.shields.io/badge/Cross--Host-DSH_%7C_Claude_Code_%7C_Codex_%7C_Cursor_%7C_WorkBuddy_%7C_Antigravity-6366F1.svg?style=flat-square" alt="Cross-Host Compatible" />
    <img src="https://img.shields.io/badge/Dependencies-Zero_(Stdlib_Only)-10B981.svg?style=flat-square" alt="Zero Dependencies" />
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-3B82F6.svg?style=flat-square" alt="License: MIT" /></a>
  </p>
</div>

<div align="center">
  <h3>🎬 v0.1 Promo Film (Made with MOGA)</h3>
  <video src="https://github.com/user-attachments/assets/374fe3e8-5e0d-4e1e-919a-3bec19e6814c" controls width="860"></video>
  <p>
    <sub>
      🔊 <em>Tip: Click play and unmute the speaker icon at the bottom-right of the player to hear the original 48kHz paper-workshop score (40s · 1080p).</em><br/>
      Five plain-spoken acts: Chaos → Control → Clear Assignments → Parallel &amp; Verify → Handoff. No jargon — just how a single PM keeps a pile of AIs from making work messier.<br/>
      Crafted with <a href="https://trymoga.app"><strong>MOGA (trymoga.app)</strong></a>; special thanks to <a href="https://github.com/HumanHarness/MOGA"><strong>HumanHarness/MOGA</strong></a> · <a href="./assets/promo-v0.1.mp4">Download MP4 backup (8.2 MB)</a>
    </sub>
  </p>
</div>

---

## Why Complex Multi-Agent Projects Drift

Running one AI agent is easy. Coordinating a multi-stage, multi-agent campaign across software engineering, video production, content operations, or cross-functional delivery is where most workflows collapse:

- **Write-scope collisions**: Two concurrent writers touch the same files or external resource without a pre-dispatch ledger; one silently overwrites the other.
- **Unproven "done" claims**: Workers report "completed" while disk state, exit codes, or rendered output prove otherwise — or an external tool fails with a soft `RETURN 0` denial.
- **Context and attention blowup**: The lead agent drowns in raw logs and long prose, loses earlier constraints, and starts making decisions from memory instead of verified anchors.
- **Tool and MCP black boxes**: Shared single-instance tools, whole-file overwrites, or irreversible side effects (publishing, sending, paid generation) get called concurrently with no isolation or human gate.
- **Document and truth source proliferation**: Multiple "final" copies, drifting numbers, stale template placeholders, and hidden metadata (image `alt`, comments, speaker notes, file headers) end up contradicting each other.
- **Host lock-in**: A workflow designed for one agent host breaks or fabricates capabilities when moved to another.

**Super Agent PM** turns this chaos into a bounded, repeatable governance protocol. The lead agent stays a **commander and arbiter**, not a line worker: it freezes shared contracts, defines immutable mandates, respects physical boundaries, demands disk evidence, and closes work through mutation-backed verification and blind review.

---

## What Is Super Agent PM?

A cross-host meta-governance skill for large, complex projects. It is intentionally **not** for single-file edits, simple bug fixes, or solo scripts (`<= 2` files / single-stage work follows the solo path).

### Core Capabilities

1. **Cross-Host 9-Dimension Self-Assessment & 3-State Capability Mapping**
   - Before relying on concurrency, runs a 9-dimension hands-on audit of the current host (`D1`–`D9`), writes a campaign-specific host capability map, and classifies every capability as *native full-speed*, *file/script fallback*, or *degraded*. No host capability is claimed from assumptions.
   - DSH hosts with verified active signals can jump directly to the built-in **DSH 0.3.0 Full-Speed Accelerator Card**.

2. **4-Tier Risk Routing, 4-Level Abstract Troop Selection & Single-Direction Escalation**
   - Solo / read-only fan-out / single-writer or serial relay / concurrent multi-writer heavy campaigns.
   - Maps work to four abstract worker levels (stateless lightweight executors, role-pipeline workers, independent root sessions, bounded batch primitives).
   - Read-only workers that discover a need to write disk must `HANDBACK`; escalation only moves upward with explicit human approval.

3. **4 Concurrency Topologies & 3 Hard Guardrails**
   - **Phase 0 — Shared Foundation Freeze + 3-Sample Gate**: freeze contracts and produce three representative samples for human sign-off before scaling.
   - **Phase 1 — Disjoint Parallel Fan-Out + Pre-Overwrite Backup**: non-overlapping write scopes, physical isolation (`git worktree` for same-repo code concurrency), and backup old versions before overwriting.
   - **Single-Writer Coherent Relay**: narrative, global visual world-view, or cross-section causal work stays with one writer and receives the full upstream source, never a lossy summary.
   - **Phase 2 — Single-Point Assembly + Hidden-Metadata Zero-Distortion**: one integrator merges outputs and audits invisible layers (image `alt`/`aria`, hidden spreadsheet rows/formulas, PPT speaker notes, code comments, media metadata).

4. **Central Mandate Envelope & Disk-Evidence Receipts**
   - Every assignment is an immutable **Mandate** with an attribution block (`actor`, `on_behalf_of`, `recorded_by`, `delegation_ref`), serial predecessors, single-source-of-truth linkage, write scopes, human gates, objective verification commands, and an embedded receipt skeleton.
   - Returns use a two-tier read-pointer contract: **<= 15 lines** for standard tasks, **<= 25 lines** for complex tasks, with inline disk evidence for every write task. Long reports stay on disk; logs and `diff --git` dumps are forbidden inline.
   - Out-of-scope events use a structured **HANDBACK** envelope instead of silent improvisation.

5. **Pluggable Tool Black-Box Four Questions & Pre-Dispatch Scope Guard**
   - Any external CLI, MCP server, cloud document, or desktop peripheral is evaluated before use: *state sharing? write granularity? reversibility & outbound human gate? objective verifiability?*
   - `scope_guard.py` records pre-dispatch file paths and system resource URIs (e.g. `mcp://`, `cloud://`, `port://`, `desktop://focus/`) before work starts, and releases them only after acceptance.

6. **Attention Firewall, Single Three-State Master Ledger & Heterogeneous Blind Review**
   - One master ledger per campaign (`PASS / SKIP / UNKNOWN`, with missing evidence never marked `PASS`) plus a 5-section `SESSION_STATE.md` snapshot that tracks `pending_jobs` and is refreshed at every stage boundary / cadence.
   - Context-limit handoff is forbidden unless the human explicitly asks; the session writes the state snapshot and continues in place.
   - Three-tier blind review: major structural/visual/contract changes require a **heterogeneous-model reviewer** with access only to outputs + original criteria (never implementer self-narratives). Lower-risk changes use mutation-tested script gates.

---

## How It Works — One Campaign in Three Phases

```text
┌───────────────────────────────────────────────────────────────────────┐
│                      Central PM (Lead Session)                        │
│  • 9-Dim Host Self-Assessment → Host Capability Map                   │
│  • Single Master Ledger + 5-Section SESSION_STATE.md                  │
│  • Immutable Mandates • Pre-Dispatch scope_guard.py                   │
│  • Human Gates for irreversible / costly / trade-off choices           │
└──────────────────────────────┬────────────────────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │      Phase 0        │  Freeze shared contracts,
                    │  Foundation + 3 Samples │  run 3-sample approval gate
                    └──────────┬──────────┘
                               │
              ┌────────────────┴─────────────────┐
              │                                  │
   ┌──────────▼──────────┐          ┌────────────▼─────────────┐
   │ Phase 1 · Fan-out   │          │ Phase 1 · Coherent Relay │
   │ Disjoint write scopes│          │ Single writer, full       │
   │ Worktree / dir       │          │ upstream source           │
   │ isolation            │          │                           │
   └──────────┬───────────┘          └────────────┬─────────────┘
              │                                   │
              └────────────────┬──────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │      Phase 2        │  Single-point assembly,
                    │  Assembly + Blind   │  hidden-metadata audit,
                    │  Review             │  heterogeneous blind review
                    └─────────────────────┘
```

Every phase writes concrete artifacts (capability map, master ledger, `SESSION_STATE.md`, Mandate / Receipt envelopes, scope-guard ledger) so a resumed session can continue from verified disk state instead of reconstructing from memory.

---

## Included Zero-Dependency Verification Toolchain

All five scripts live under `skills/super-agent-pm/scripts/`, use only Python 3 standard library, make zero network calls, and ship with `--selftest` mutation-proof suites (positive control + deliberate bad inputs).

| Script | Purpose | Example / Selftest |
|---|---|---|
| `scope_guard.py` | Pre-dispatch write-scope & resource conflict ledger (`check / claim / release / list`) | `python -B ./scripts/scope_guard.py list --ledger <campaign>/.scope-guard.json`<br/>`python -B ./scripts/scope_guard.py --selftest` |
| `mandate_envelope_check.py` | Validates Mandate, Receipt, and HANDBACK envelopes: 4-field attribution, serial predecessor, single-source linkage, receipt line limits, disk evidence, zero plaintext secrets | `python -B ./scripts/mandate_envelope_check.py --mode mandate --host-mode universal --file mandate.md`<br/>`python -B ./scripts/mandate_envelope_check.py --selftest` |
| `campaign_doc_check.py` | Validates the single three-state master ledger, 5-section `SESSION_STATE.md` (including `pending_jobs`), anti-proliferation suffixes, and anti-handoff red lines | `python -B ./scripts/campaign_doc_check.py --selftest` |
| `dsh_pm_probe.py` | DSH 0.3.0 accelerator-card probe: topology, runtime version, preset admission, tool/goal guardrails, collaboration plane, skill health, and `P8.env_pitfalls` | `python -B ./scripts/dsh_pm_probe.py --human`<br/>`python -B ./scripts/dsh_pm_probe.py --selftest` |
| `ledger_check.py` | Audits collaboration ledger (`ledger.jsonl`) state machine: TTL zombies, duplicate/orphan settlements, manual fake settlements, strict mode | `python -B ./scripts/ledger_check.py --ttl-minutes 30`<br/>`python -B ./scripts/ledger_check.py --selftest` |

---

## One-Line Install

### Option 1: Vercel `skills` CLI (Claude Code, Codex, Cursor, OpenCode & 50+ hosts)

```bash
npx skills add kinganyi/SuperAgent-PM-Skill --skill super-agent-pm
```

Or interactively pick from the repository:

```bash
npx skills add kinganyi/SuperAgent-PM-Skill
```

### Option 2: Manual Copy

Copy `skills/super-agent-pm/` into your host's skills directory:

| Host | Typical destination |
|---|---|
| Claude Code | `~/.claude/skills/super-agent-pm/` |
| Codex | `~/.codex/skills/super-agent-pm/` (or `$CODEX_HOME/skills/super-agent-pm/`) |
| Cursor | `~/.cursor/skills/super-agent-pm/` |
| DSH | `~/.dsh/skills/super-agent-pm/` (or the DSH skills root configured in your profile) |
| WorkBuddy | `~/.workbuddy/skills/super-agent-pm/` |
| Other hosts | Any directory your host scans for `SKILL.md` |

> **Language note:** The canonical skill instructions in `skills/super-agent-pm/` are written in concise Chinese with universal technical terms/commands kept in English. This repository provides full English and Chinese documentation.

---

## Quick Start Prompts

**Start a complex campaign as PM:**

> Load `super-agent-pm` and act as the central PM for this project. First run the 9-dimension host self-assessment and write the host capability map; freeze Phase 0 shared contracts and deliver 3 representative samples if the work is large-scale; initialize the single master ledger and `SESSION_STATE.md`; then dispatch tasks using the 4-tier routing rules, `scope_guard.py`, and immutable Mandates.

**Resume an interrupted campaign:**

> Load `super-agent-pm`, read the single master ledger and `SESSION_STATE.md` first, inspect `pending_jobs` and the `scope_guard.py` state, then continue eligible work from verified disk state. Do not re-dispatch completed items.

**Execute as a delegated worker:**

> When a worker receives a mandate with `## 身份覆盖` or a delegation instruction, the skill short-circuits orchestration reading, stays strictly inside `write_scopes`, and returns a <=15-line (or <=25-line for complex tasks) disk-evidence receipt with attribution rebound and `IS_PASS`.

**When not to load it:** solo edits touching `<= 2` tightly coupled files, single-point bug fixes, routine single-branch git operations, or tasks without objective acceptance criteria — handle them directly without multi-agent ceremony.

---

## Repository Layout

```text
SuperAgent-PM-Skill/
├── .cursor-plugin/
│   ├── plugin.json               # Cursor Plugin manifest
│   └── marketplace.json          # Cursor Marketplace catalog (Developer Tools / Productivity)
├── assets/
│   ├── logo.png                  # 512x512 ANYI brand icon
│   ├── promo-v0.1-poster.jpg     # v0.1 promo poster
│   └── promo-v0.1.mp4            # v0.1 40s 1080p promo film (made with MOGA, original score)
├── skills/
│   └── super-agent-pm/
│       ├── SKILL.md              # L1 routing & protocol hot path
│       ├── references/
│       │   ├── manifest.yml      # sffunction@1 function manifest
│       │   ├── retrieval.yml     # Positive / negative retrieval queries
│       │   ├── adapters/
│       │   │   └── dsh.md        # DSH 0.3.0 full-speed accelerator card
│       │   ├── cases/
│       │   │   └── battle-lessons.md
│       │   ├── criteria/
│       │   │   └── pm-orchestration-gates.md
│       │   └── procedures/
│       │       ├── 00-host-self-assessment.md
│       │       ├── 01-arsenal-and-routing.md
│       │       ├── 02-mandate-and-communication.md
│       │       ├── 03-pluggable-tools-and-topologies.md
│       │       └── 04-attention-and-verification.md
│       └── scripts/
│           ├── campaign_doc_check.py
│           ├── dsh_pm_probe.py
│           ├── ledger_check.py
│           ├── mandate_envelope_check.py
│           └── scope_guard.py
├── .gitattributes                # Enforces LF line endings across platforms
├── .gitignore
├── LICENSE                       # MIT License
├── README.md                     # 简体中文主页（主推荐）
└── README.en.md                  # English documentation
```

---

## Design Principles

- **Probe before promising**: host capabilities are measured, mapped, and downgraded honestly when missing.
- **Boundaries beat heroics**: explicit mandates, pre-dispatch scope locks, and physical isolation outperform last-minute coordination.
- **Evidence over narrative**: receipts require disk proof and verifiable exit codes; blind reviewers never see implementer justifications.
- **Progressive disclosure**: `SKILL.md` is the hot path; the 6 procedure/adapter documents and 18 battle-lesson cases are loaded singly on demand.
- **Human dignity at decision points**: irreversible, costly, or structural trade-offs are surfaced as structured choices to the human owner, never buried in decoy prose.

---

## License

MIT © 2026 kinganyi. See [LICENSE](./LICENSE).
