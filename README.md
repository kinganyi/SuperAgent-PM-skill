<div align="center">
  <img src="./assets/logo.png" alt="ANYI — Super Agent PM logo" width="108" height="108" />

  <h1>SuperAgent-PM-Skill — 跨宿主大型项目总控 Skill</h1>

  <p><strong>一套跨宿主通用的 Agent Skill（<code>SKILL.md</code> 技能包）与零依赖校验工具链——把复杂多智能体协同项目从“凭感觉调度”，变成有边界、有契约、可验真、可审计的确定性项目治理。</strong></p>

  <p>
    <strong>简体中文</strong> | <a href="./README.en.md">English</a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Agent_Skill-SKILL.md_(AAIF_标准)-FF6A00.svg?style=flat-square" alt="Agent Skill: SKILL.md Standard" />
    <img src="https://img.shields.io/badge/Cross--Host-DSH_%7C_Claude_Code_%7C_Codex_%7C_Cursor_%7C_WorkBuddy_%7C_Antigravity-6366F1.svg?style=flat-square" alt="Cross-Host Compatible" />
    <img src="https://img.shields.io/badge/Dependencies-Zero_(纯标准库)-10B981.svg?style=flat-square" alt="Zero Dependencies" />
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-3B82F6.svg?style=flat-square" alt="License: MIT" /></a>
  </p>
</div>

<div align="center">
  <h3>🎬 0.1 版宣传片（由 MOGA 制作）</h3>
  <video src="https://github.com/user-attachments/assets/374fe3e8-5e0d-4e1e-919a-3bec19e6814c" controls width="860"></video>
  <p>
    <sub>
      🔊 <em>提示：点击播放后，如未自动出声，请点开播放器右下方的小喇叭取消静音，即可聆听 48kHz 原创手账配乐（40 秒 · 1080p）。</em><br/>
      五幕说人话：乱了 → 总控 → 派活 → 并行 → 交付。不讲黑话，只讲「AI 开了一堆，活怎么越干越乱」到底怎么被一个总控接住。<br/>
      本片由 <a href="https://trymoga.app"><strong>MOGA（trymoga.app）</strong></a> 制作，特别鸣谢 <a href="https://github.com/HumanHarness/MOGA"><strong>HumanHarness/MOGA</strong></a> 开源仓库 · <a href="./assets/promo-v0.1.mp4">备用下载 MP4（8.2 MB）</a>
    </sub>
  </p>
</div>

---

## 为什么大型多 Agent 项目总是跑偏？

驾驭一个 AI 助手并不难。真正让项目崩盘的，是跨软件工程、影视动态制作、内容矩阵与企业重型办公的复杂多智能体战役：

- **写面互相覆盖**：多个写者同时修改同一批文件或外部资源，事前没有防撞账本与物理隔离，后写盘静默冲掉先写盘。
- **口头报喜、没有盘面实证**：执行者回执声称“已完成”，实际磁盘旧值原文未动、退出码为零却走的是软拒绝路径（`SOFT_DENIED`），甚至根本没有渲染出产物。
- **上下文与注意力失控**：主脑被海量原始日志和万字长文淹没，丢了最开始的硬约束，开始凭记忆而不是真实现场拍板。
- **工具与外设黑盒失控**：单进程共享的有状态 MCP、整包覆写型文档、不可逆外发或付费生成被并发混调，缺少人门与状态隔离。
- **文档与真相源增殖**：到处出现 `-final`、`-v2` 副本，数字口径漂移，模板占位符没填，图片 `alt`、PPT 演讲者备注、隐藏行列等隐性元数据自相矛盾。
- **绑定单一宿主**：为一套 Agent 宿主写死的流程，换一个宿主就失灵，或者“脑补”出根本不存在的强制拦截与权限。

**Super Agent PM** 用一套可移植的元治理协议终结上述混乱：总控 PM 只做指挥官与裁决者，不做一线苦力——冻结共享基座、签发不可变 Mandate、尊重物理边界、只认盘面实证，并用变异自证的确定性门禁与异构盲审完成最终封板。

---

## 这是什么？

面向任意 Agent 宿主的通用大型项目总控技能。它**刻意不服务**单文件小修、单点 Bug 修复或单人脚本（改动面 `<= 2` 个紧耦合文件直接走单人档，不启动重流程）。

### 核心能力

1. **跨宿主 9 维自主可行性深评与三态能力映射**
   - 进入并发前先对当前宿主执行 `D1`–`D9` 实机自主深评，落盘战役专属《宿主能力映射卡》，逐维严格归类为「原生满血 / 脚本与文件协议替代 / 能力缺失已降级」——绝不凭假设承诺能力。
   - DSH 宿主通过活跃信号实证后可直接单跳到内置 **DSH 0.3.0 满血加速卡**。

2. **四档风险路由、四级抽象兵种与单向升档熔断**
   - 单人档 / 纯只读扇出 / 单主笔或串行接力 / 多写者并发重档。
   - 四级抽象兵种能力槽位：无历史轻量执行体、角色化流水线、独立自治根会话、受限批处理原语。
   - 只读执行体发现需要写盘时必须 `HANDBACK` 退单，不得越界偷写；升档须经明确裁决。

3. **四并发拓扑与三项硬护栏**
   - **Phase 0 · 共享基座冻结 + 3 样板前置闸门**：并发前先冻结全局共享契约；凡大规模改写、视觉/文风定调或批量生产，必先交 3 处代表性样板由人类确认后再全量铺开。
   - **Phase 1 · 无交集并行扇出 + 覆写前备份**：按物理隔离写面（同仓代码并发必用 `git worktree`）扇出，现役关键交付物覆写前必须备份旧版至 `历史版本/`。
   - **单主笔连贯接力**：统一声口、叙事弧线、全局视觉世界观与强因果主线严禁切片拼凑，必须由单主笔接收完整上游原文顺序推进。
   - **Phase 2 · 单点总装 + 隐性元数据零失真**：单点合流并清扫图片 `alt`/`aria-*`、表格隐藏行列与缓存、PPT 演讲者备注、代码注释、音视频元数据等不可见层。

4. **中央 Mandate 信封闭环与盘面实证双档回执**
   - 每份委派都是不可变 **Mandate**：含四格归属留痕（`actor` / `on_behalf_of` / `recorded_by` / `delegation_ref`）、串行前置依赖、单一真相源口径联动规则、`write_scopes`、人门红线、客观可复跑验收命令，并在末尾内嵌必填回执骨架。
   - 双档读指针回执：常规任务 `<= 15` 行、复杂任务 `<= 25` 行；写盘类 `DONE` 必附盘面实证（改后原文关键片段 / 旧值 `grep=0` 计数 / 哈希与退出码）。详尽报告落盘传路径，严禁内联粘贴 `diff --git` 或大段日志。
   - 超出授权或遇契约缺口走结构化 **HANDBACK** 退单信封，回禀 PM 裁决，绝不私自变通。

5. **可插拔工具黑盒四问与派前防撞账本**
   - 任何外部 CLI、MCP 服务、云文档或桌面外设接入前，先过黑盒四问：*状态共享性？写入粒度？可逆性与外发人门？含隐性元数据层的客观可检验性？*
   - `scope_guard.py` 在派活前登记文件路径与系统资源 URI（`mcp://`、`cloud://`、`port://`、`desktop://focus/` 等），验收通过同回合再释放。

6. **注意力防火墙、唯一三态总台账与异构模型盲审**
   - 每场战役仅维护一份三态总台账（`PASS / SKIP / UNKNOWN`，缺证据绝不标 `PASS`）和五段式 `SESSION_STATE.md`（含 `pending_jobs` 待收后台任务），按阶段/计数节奏原地刷新；上下文将满只落盘续跑，严禁主动劝人开新会话或交棒。
   - 盲审三级分流：结构重组、高改动率重写、核心业务与安全变更、对外正式交付必须由**异构模型评审者**独立盲审（只给产物路径与原始硬判据，隔离实现者自述）；低风险微调可用经变异自证的脚本门禁替代。

---

## 工作方式 — 一场战役的三个阶段

```text
┌───────────────────────────────────────────────────────────────────────┐
│                       中央 PM（总控根会话）                             │
│  • 9 维宿主自主深评 → 《宿主能力映射卡》                                │
│  • 唯一三态总台账 + 五段式 SESSION_STATE.md（含 pending_jobs）          │
│  • 不可变 Mandate • 派前 scope_guard.py 防撞账本                       │
│  • 不可逆 / 高成本 / 路线取舍交结构化人门拍板                           │
└──────────────────────────────┬────────────────────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │      Phase 0        │  冻结共享契约、3 处样板确认，
                    │  基座冻结 + 3 样板   │  建立总台账与断点快照
                    └──────────┬──────────┘
                               │
              ┌────────────────┴─────────────────┐
              │                                  │
   ┌──────────▼──────────┐          ┌────────────▼─────────────┐
   │ Phase 1 · 并行扇出  │          │ Phase 1 · 单主笔接力      │
   │ 无交集写面 / Worktree│          │ 单一写者、传完整上游原文   │
   │ 覆写前备份历史版本   │          │ 主脑同步刷新台账与快照     │
   └──────────┬───────────┘          └────────────┬─────────────┘
              │                                   │
              └────────────────┬──────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │      Phase 2        │  单点总装、隐性元数据
                    │  总装 + 盲审封板     │  零失真、异构模型盲审
                    └─────────────────────┘
```

每个阶段都会沉淀可核验的盘面产物（宿主能力映射卡、唯一总台账、`SESSION_STATE.md`、Mandate / 回执信封、防撞账本），会话恢复或压缩后续跑都从真实盘面出发，而非凭记忆复述。

---

## 内置零依赖确定性校验工具链

5 个脚本全部位于 `skills/super-agent-pm/scripts/`，100% 纯 Python 3 标准库、零外发网络请求，且全部自带 `--selftest` 变异自证套件（正向对照组 + 坏输入必红变异组）。

| 脚本 | 职责 | 命令 / 自证示例 |
|---|---|---|
| `scope_guard.py` | 派前写面与系统资源防撞账本（`check / claim / release / list`） | `python -B ./scripts/scope_guard.py list --ledger <战役>/.scope-guard.json`<br/>`python -B ./scripts/scope_guard.py --selftest` |
| `mandate_envelope_check.py` | 校验 Mandate / Receipt / HANDBACK 信封：四格归属、串行前置、单一真相源联动、行数上限、盘面实证、零明文凭证 | `python -B ./scripts/mandate_envelope_check.py --mode mandate --host-mode universal --file mandate.md`<br/>`python -B ./scripts/mandate_envelope_check.py --selftest` |
| `campaign_doc_check.py` | 校验唯一三态总台账、五段式 `SESSION_STATE.md`（含 `pending_jobs`）、防文档增殖后缀与反交棒红线 | `python -B ./scripts/campaign_doc_check.py --selftest` |
| `dsh_pm_probe.py` | DSH 0.3.0 加速卡底盘探针：拓扑、运行时版本、预设准入、工具与目标护栏、协作面、技能健康与 `P8.env_pitfalls` 事前环境坑 | `python -B ./scripts/dsh_pm_probe.py --human`<br/>`python -B ./scripts/dsh_pm_probe.py --selftest` |
| `ledger_check.py` | 协作账本 `ledger.jsonl` 状态机体检：超 TTL 僵尸委派、重复/孤儿结算、人工假平账识别、严格模式 | `python -B ./scripts/ledger_check.py --ttl-minutes 30`<br/>`python -B ./scripts/ledger_check.py --selftest` |

---

## 一键安装（One-Line Install）

### 方式一：通过 Vercel `skills` CLI 安装（支持 Claude Code、Codex、Cursor、OpenCode 等 50+ 宿主）

```bash
npx skills add kinganyi/SuperAgent-PM-Skill --skill super-agent-pm
```

或交互式选择安装：

```bash
npx skills add kinganyi/SuperAgent-PM-Skill
```

### 方式二：手动复制

把 `skills/super-agent-pm/` 复制到宿主技能目录即可：

| 宿主 | 常见技能目录 |
|---|---|
| Claude Code | `~/.claude/skills/super-agent-pm/` |
| Codex | `~/.codex/skills/super-agent-pm/`（或 `$CODEX_HOME/skills/super-agent-pm/`） |
| Cursor | `~/.cursor/skills/super-agent-pm/` |
| DSH | `~/.dsh/skills/super-agent-pm/`（或 profile 配置的 DSH 技能根目录） |
| WorkBuddy | `~/.workbuddy/skills/super-agent-pm/` |
| 其他宿主 | 宿主扫描 `SKILL.md` 的任意技能目录 |

> **语言说明**：`skills/super-agent-pm/` 内的规范正文为简体中文编写，所有技术标识符与命令保留英文；本仓库提供中英双语文档。

---

## 快速上手提示词（Quick Start Prompts）

**作为总控 PM 启动一场复杂战役：**

> 加载 `super-agent-pm` 技能，担任本项目的中央总控 PM。先完成 9 维宿主自主可行性深评并落盘宿主能力映射卡；若涉及大规模改写/视觉定调先冻结 Phase 0 共享基座并给出 3 处样板；建立唯一三态总台账与 `SESSION_STATE.md`；再按四档风险路由、`scope_guard.py` 盘面防撞与不可变 Mandate 按需派工。

**中断后恢复续跑：**

> 加载 `super-agent-pm`，先读取唯一总台账与 `SESSION_STATE.md`，核对 `pending_jobs` 与 `scope_guard.py` 占用账本，再从已验通过的断点继续推进；不要重派已完成任务。

**作为被委派执行者（Worker）执行：**

> 收到含 `## 身份覆盖` 或委派说明的任务时，触发成员态短路：停止阅读编排章节，严格锁在 `write_scopes` 内作业，按双档回执模板（常规 `<= 15` 行 / 复杂 `<= 25` 行）返回归属回绑、盘面实证与 `IS_PASS`。

**不建议加载的场景**：改动 `<= 2` 个紧耦合文件的单人修改、单点 Bug 修复、常规单分支 Git 提交、或尚无法定义客观验收判据的探索型任务。

---

## 仓库目录结构

```text
SuperAgent-PM-Skill/
├── .cursor-plugin/
│   ├── plugin.json               # Cursor 插件标准清单
│   └── marketplace.json          # Cursor Marketplace 索引清单 (Developer Tools / Productivity)
├── assets/
│   ├── logo.png                  # 512x512 ANYI 品牌图标
│   ├── promo-v0.1-poster.jpg     # 0.1 版宣传片高清海报
│   └── promo-v0.1.mp4            # 0.1 版 40s 1080p 宣传片（MOGA 制作 · 原创配乐）
├── skills/
│   └── super-agent-pm/
│       ├── SKILL.md              # L1 路由与协议热路径
│       ├── references/
│       │   ├── manifest.yml      # sffunction@1 职能清单
│       │   ├── retrieval.yml     # 正向 / 负向检索查询
│       │   ├── adapters/
│       │   │   └── dsh.md        # DSH 0.3.0 满血加速卡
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
├── .gitattributes                # 跨平台强制 LF 行尾契约
├── .gitignore
├── LICENSE                       # MIT 开源许可证
├── README.md                     # 简体中文主页（主推荐）
└── README.en.md                  # English documentation
```

---

## 设计原则

- **先探测再承诺**：宿主能力以现测事实为准，缺失就诚实降级映射。
- **边界胜过救火**：不可变 Mandate、派前写面锁与物理隔离远胜临时人肉协调。
- **盘面胜过口述**：回执必须有盘面实证与可复跑退出码；盲审隔离实现者自述。
- **渐进式披露**：`SKILL.md` 是热路径，6 篇规程/适配器与 18 案实战先例单跳按需查阅。
- **人门不可绕过**：不可逆、高成本或改变路径的取舍当场交结构化选项由人类拍板，绝不埋在正文里代作决定。

---

## 开源协议

MIT © 2026 kinganyi。详见 [LICENSE](./LICENSE)。
