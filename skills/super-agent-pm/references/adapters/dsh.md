# 宿主满血加速卡：DSH 0.3.0（DeepSeek Harness）

> **何时单跳本篇**：当按 `references/procedures/00-host-self-assessment.md` 的 D1 活跃信号（当前工具表指纹或活跃会话标识，严禁仅凭磁盘 `~/.dsh` 静态目录盲猜）确认为现役 **DSH** 宿主时，跳过通用 9 维摸排，直接加载本加速卡并执行底盘探针 `python -B ./scripts/dsh_pm_probe.py --human`（相对当前技能根目录解析）。
>
> **架构两半切分声明**：本加速卡按生命周期明确切分为 **「A. DSH 宿主原生长期层」** 与 **「B. 当前过渡期插件插槽层」**。当未来现役过渡插件（`dsh-hive` / `dsh-fish` / 旧 `dsh-superfish`）整体退役并由新一代单一本体 `dsh-superfish` 替换时，仅需替换 B 半区插槽映射，主规程 `00..04` 与 A 半区契约保持零破坏延续。

---

## A. DSH 宿主原生长期层（不随老插件退役失效）

本半区能力直接由 DSH `0.3.0-alpha.1+` 宿主内核与官方内置工具包提供，属于跨版本长期稳定的底层原语。

### A.1 原生执行体：`subagent`、`subagent_fork` 与 `send_message` 吞尾暗礁

1. **零历史主力 `subagent`**：
   - 映射通用兵种 **L1**。在 `Super Agent PM` 预设下，子代理默认挂载轻量无包袱的 `standard` 执行预设，不继承父会话冗长历史，成本最低。
   - **异构模型指定**：支持按单显式传 `model` 覆盖默认模型——一级独立盲审必须显式指派与实现者不同家族或不同代的异构模型，打破同模型共性盲区。
   - **非阻塞急停**：发现子代理偏离契约、死循环或准备越界时，立即调用 `interrupt_agent(agent)` 中止并释放对应 `scope_guard.py` 写面。
   - **同回合扇出让渡**：将互不依赖的 `subagent` 委派集中在同一条助手消息中发出；无独立本地控制面动作时立即结束本回合等待完成通知，严禁 `Start-Sleep` 或循环空刷 `list_agents`。
2. **`send_message` 吞尾暗礁（`omitClosingText=true`）**：
   - **源码机制**：父代理通过 `send_message` 向运行中或刚闲置的子代理追加纠偏指令后，若子代理在该轮结束前未再收到新输入，宿主投递的完成通知会置 `omitClosingText=true` 并省略子代理最后一段答复正文。
   - **硬避坑规程**：凡向子代理发过 `send_message`，必须指令其把完整结果落盘至指定路径，或在收尾前由子代理主动调用 `send_message` 向父代理回传完整双档读指针回执（必含 `归属回绑` 与 `盘面实证`）。
3. **慎用 `subagent_fork`**：
   - `subagent_fork` 会全量拷贝父会话全部已完成回合历史，在长战役中极易瞬间撑爆上下文窗口，仅限极短会话内的紧耦合续接。

### A.2 PM 独享跨会话转向原语：`session_send_message`

- **提供方与定位**：`@deepseek-ai/dsh-tool-session-control`，在 `Super Agent PM` 预设下由总控 PM 独享。专用于对**已存在的独立普通根会话**执行底层 `steer` 热插话纠偏与原生冷恢复；宿主自动注入不可伪造的 `senderSessionId`，并硬性拒绝向 `subagent` 子代理或已归档会话投递。
- **与数据面留痕通道分工**：新建独立分队与 30 天可审计产物交接不走本工具；本工具仅用于对既有常驻普通根会话执行紧急纠偏、热插话转向或底层冷恢复。
- **防循环红线（必守）**：`session_send_message` **非幂等、无内置频控、无防环路机制**。严禁两个普通根会话彼此自动互发形成消息风暴死循环；每次调用必须在正文携带明确单号（如 Mandate ID 或纠偏批次号）并记入战役唯一总台账，确认对方未在循环回射后再发下一次。

### A.3 根会话五项特权线（宿主硬拒绝 `origin === 'subagent'`）

DSH 宿主源码在以下 **五项根会话特权能力** 上硬校验调用方身份，凡 `origin === 'subagent'`（包括原生 `subagent` 与借壳角色子代理）一律拒绝：

1. `ask_user_question`：向人类弹出交互式审批/选择题；
2. `timeline_*`：创建或治理顶层共享时间线计划树（DSH 加速模式下 Mandate 附 `Timeline: tree=<tree_id>; tasks=<task_id>`，收单通过盘面实证后 PM 须在同一回合同步更新节点完成态）；
3. `create_goal` / `update_goal`：创建或更新跨自动续跑回合的持久化长程目标；
4. `schedule_create` / `schedule_edit`：创建或修改持久化定时调度任务；
5. `cua` Level 1 系统级鼠键输入：`useSystemInput: true` 真实接管系统指针与键盘焦点。

凡工作包必须使用上述特权，只能留在根 PM 执行，或按 B.1 节拉起独立根会话分队。

### A.4 DSH 0.3.0 运行时护栏：`tool-jobs` 与 `tool-goal`

1. **`tool-jobs` 15 秒自动转后台与回合清点纪律**：
   - `Super Agent PM` 预设对前台命令配置 **15 秒自动转后台**护栏，并约束 **`maxConsecutiveWakes: 8`** 与 **`inlineOutputBytes: 1024`**（防止长输出灌爆主脑窗口或无限唤醒风暴）。
   - **防遗忘硬纪律**：PM 在每一个实质回合收尾前，**必须调用 `job_list` 清点全部未结后台作业**，将仍在跑或已完工未读的 `job_id` 写入 `SESSION_STATE.md` 第②段 `pending_jobs` 清单；仅在真正阻塞后续合流时调 `job_output(wait=true)` 收集，作废作业及时 `job_kill`。
2. **`tool-goal` 50 轮阻塞阈值与合法回合收口约束**：
   - 0.3.0 配置 `blockedAfterConsecutiveRounds: 50`，建目标时不设低 `max_goal_rounds`（省略或 `>=100`）。
   - **源码级合法回合约束**：调用 `update_goal(action="complete" | "blocked")` **仅在「直接人类输入回合」或「当前 goal 的自动续跑回合」合法**。当 PM 在「子代理完成通知自动唤醒的回合」里完成最后一项交付时，**严禁在此时硬调 `update_goal(complete)` 碰壁报错**；正确做法是先完成唯一总台账、`SESSION_STATE.md` 与 `job_list` 收口，并在回复正文明确声明「目标已全部就绪，待人类确认或下轮续跑正式标记 `complete`」。

### A.5 Worktree 绝对路径铁律与 stdio MCP 单进程边界

- **Worktree 隔离铁律**：DSH 原生 `enter_worktree` **仅切换调用方父会话自身的工作目录**，而 `subagent` 工具没有任何 `cwd` 参数（子代理统一继承根会话目录）。同仓 `>=2` 写者并发修改源码时，必须由 PM 预跑 `git worktree add <专属绝对路径> -b <专属分支名> <基线>`，用 `./scripts/scope_guard.py claim` 登记专属绝对路径，并在 Mandate `write_scopes` 锁死该绝对路径前缀与 `pwsh` 的 `workdir` 参数，严禁子代理读写主检出目录或执行 `git commit/checkout/reset/add -A`。
- **stdio MCP 单进程共享与环境清洗**：DSH 对每个已配置 stdio MCP 全宿主进程生命周期**只派生唯一一个子进程**供所有父子会话共享，且 `scrubbedParentEnv()` 会清洗全部 `DSH_*` 与含密钥关键字的环境变量。任何 stdio MCP 均拿不到 `DSH_SESSION_ID`，会话归属只能通过请求级参数/凭证传递；从 Electron 宿主拉起其他 Electron 应用前必须先彻底删除 `ELECTRON_RUN_AS_NODE` 环境变量。

### A.6 DSH 底盘探针与 `P8.env_pitfalls` 事前排雷

重档战役及含脚本/外设的中档战役，开工第一棒必须运行（相对当前技能根目录解析）：

```bash
python -B ./scripts/dsh_pm_probe.py --human
```

探针一站式核验：唯一合法数据根 `<DSH_HOME>`（严禁引用历史废弃目录）、三态边界读数（`capability / enforcement / effective`）、当前装配与预设状态、以及 **`P8.env_pitfalls` 事前环境坑自检**——提前检出 Windows PowerShell 5.1（含 `<`/`>` 的内联 `node -e` 被当成重定向符报语法错须先落 `.mjs` 文件；`Get-Content` 读 UTF-8 中文吞行须改用 `read`/Python/Node）、外部 CLI 锁目录可写性及原生图片模态可用性，并把避坑约束前置注入下游 Mandate。探针本身支持 `--selftest` 变异自证。

### A.7 预对齐新一代 `dsh-superfish` 的 `sffunction@1` 五分法契约

本技能目录已严格按 SuperFish `sffunction@1` 职能库真相二分契约组织，以便无缝迁入新一代单一本体 `dsh-superfish`：

- **文件真相侧**（`docs.validate` / `criteria.scan` 校验）：`references/manifest.yml` 与 `references/retrieval.yml`（前 5 行必含顶层 `schema: sffunction@1`）、`references/criteria/*.md`（首行顶格声明 `归属: human:anyi`，不认表格行）。
- **库真相侧**（`evolution.validation` / `memory.admission` 校验）：`references/procedures/00..04.md`（每篇 `< 28 KB` 低于 32 KB 硬门，`## Step 1..N` 严格连续且每步含 `Instruction / Acceptance / Evidence Required`）、`references/cases/battle-lessons.md`（按 `## CASE-PM-NN` 拆条入库，每条 `< 2.5 KB` 远低于 `16,384 B` 上限，零私钥块头/API 密钥前缀/32+ 连续 hex）。
- **四格归属留痕**：所有 Mandate 与回执统一贯通 `actor`、`on_behalf_of`、`recorded_by`、`delegation_ref` 四格与原样回绑。

---

## B. 当前过渡期插件插槽层（现役过渡 · 未来整体退役）

> **退役与替换声明**：本半区全部工具、账本与共存协议目前由现役 **`dsh-hive` / `dsh-fish` / 旧 `dsh-superfish`** 过渡插件族提供；按既定演进路线，它们将在未来**整体退役并由新一代单一本体 `dsh-superfish` 替换**。过渡期内按本半区操作；替换完成后仅需更新本半区映射。

### B.1 `de_session(spawn)` 独立根会话与工作区 `cwd` 四场景选址

1. **预设桥接白名单与模型路由**：
   - 跨越 A.3 五项特权线或需多轮自治长驻的分队，调用 `de_session(action="spawn")` 拉起与主界面同构的独立根会话（推荐显式传 `agentPreset: "standard"` 赋予无总控包袱的纯执行态；创建后即调 `de_session(action="rename")` 设置清晰 `title` 与 `<=10` 字 `alias`）。
   - `agentPreset` 校验依赖桥接目录 `$DSH_HOME/.agent-presets/<id>`，宿主内可预置 `standard / ptc / cordis / minimal` 等目录，预设在创建时刻永久锁定（`agent-preset-locked`）。
   - 显式传 `model` 时自动按模型目录反查所属 `provider`；跨网关模型建议显式同传 `provider` 防止路由错配。
2. **工作区 `cwd` 四场景选址法则（防上下文错位与左侧栏死分组污染）**：
   - `cwd` 同时绑定首轮 `AGENTS.md`、项目 `.dsh/skills`、隔离项目记忆轨与 `project:<path>` 广播域，必须按四场景精确选址：
     1. **同项目作战**：省略 `cwd`，默认继承父会话工作区。
     2. **同仓多写者 Worktree 并发**：`de_session(spawn)` 的 `cwd` **必须保持继承主项目根目录**——严禁把 `.agents/worktrees/<id>` 传给 `spawn.cwd`，否则 `attachWorkspace` 会在左侧栏自动生成临时死分组；仅在 Mandate 中将读写绝对路径与 `pwsh workdir` 锁死至专属 Worktree。
     3. **跨项目指挥部统筹**：显式传入目标正式项目的绝对路径 `cwd` 以加载目标项目的 `AGENTS.md` 与记忆，并强制走 `room:<id>` 跨目录房间广播。
     4. **全新项目建区**：目标目录不存在时，必须先向人类通报路径并经 `ask_user_question` 确认后方可新建目录。

### B.2 `de_broadcast` 房间三步可靠握手（30 天留存 vs 一对一阅后即焚）

1. **三条源码真相**：
   - 显式接收者一对一私信（`recipients: ["<session-id>"]`）在接收方调用 `read` 查看全文后**立即从存储物理删除**，事后死无对证；只有发往 `room:<room-id>` 的项目房间消息才**在已读后持久留存 30 天**（支持 `list(type="all")` 回查与 `broadcastImageEnabled` 附带图片路径）。
   - 房间有新消息时**不会**自动注入提示词、**不会**自动唤醒 `idle` 会话、且成员 `running ⇄ idle` 切换**不推送状态通知**（`idle` 等同回合结束离线，只发广播不拍醒等于永久死等）。
   - `de_session(wake)` 返回“指令已送达”仅表示入队，不保证对方真跑起来（离线恢复失败或模型配置缺失会瞬间报错终止）。
2. **三步可靠握手**：
   - **① 房间留痕投递**：`de_broadcast(action="send", recipients=["room:<room-id>"], subject="[HANDOFF][<delegation_ref>] <上游> -> <下游>", content="<产物绝对路径 + 盘面实证摘要 + 退出码 + 接棒提示>")`。
   - **② 显式唤醒下游**：先查 `de_session(action="status", sessionId="<下游ID>")`——若已是 `running` 则排队勿连发踩踏；若为 `idle`/`offline` 则调 `de_session(action="wake", sessionId="<下游ID>", prompt="请调 de_broadcast(list, unread) 并 read 房间 <room-id> 的 [<subject>] 交接单按 Mandate 执行")`。
   - **③ 延时核验真启动**：等待 3~5 秒后再次调用 `de_session(action="status")`，核对 `status == "running"`（或 `lastActiveAt` 已推进至 `wake` 之后并产出回执），方算交接闭环。

### B.3 `de_ws_declare` 工作区软锁与 `writeScopeGate=warn` 短署名根因

- **`writeScopeGate` 维持 `warn` 的根因**：`dsh-hive` 协作账本 `ledger.jsonl` 记录的是 8 位父会话短署名，而运行时子代理持有完整会话 ID；若强开 `enforce`，会误杀合法子代理写盘。且该门仅挂接内置 `write` / `edit` 工具，管不到 Shell 重定向、Python/Node 脚本或外部 MCP 写入。
- **与 `./scripts/scope_guard.py` 清晰分工**：
  - 同一 PM 名下多子任务（`subagent` / `team_*`）的写面防撞，**主责归 `./scripts/scope_guard.py`**（按 `task_id` 持久化登记，显式 `release` 才释放）。
  - 多独立根会话窗口共享工作区或争抢独占外设时，叠加调用 `de_ws_status` + `de_ws_declare`（临时短 TTL 默认 30s、写一次刷成 30s、上限 300s；非文件资源编码为规范 URI：`mcp://<服务>/<资源>`、`cloud://<平台>/<文档ID>`、`port://<端口>`、`desktop://focus/<应用>` 写入 `services[].name`），收工调用 `de_ws_release(all=true)`。

### B.4 `team_*` 八角色借壳账本与并发节流

- 在 `roleToolTakeover: true` 现役架构下，8 个 `team_*` 工具（`team_product_manager / team_architect / team_engineer / team_qa / team_reviewer / team_security / team_release / team_retro`）由 `dsh-superfish` 注册面统一转调 `dsh-hive` 角色工厂，映射通用兵种 **L2**。
- 并发上限按三级回落生效：运行期键 `teamMaxConcurrent`（当前运行期配置值）> 角色行 `maxConcurrent` > 默认值 `2`。判忙口径仅统计账本中**未结算且未超心跳 TTL 的活跃 `runId`**，超限当场拒绝并报在跑成员名且不写账本。

### B.5 协作账本 `ledger.jsonl` 与终态契约（浓缩吸收原 `04-账本与终态契约`）

1. **账本落点与 v1 遗产边界**：
   - **现行 v2 账本**：`$DSH_HOME/logs/collab-ops/ledger.jsonl`（`$DSH_HOME` 缺省回落 `~/.dsh`，严禁回落当前目录 `.`）。
   - **历史 v1 遗产**：`$DSH_HOME/logs/software-team.jsonl`，只读保留，永不改写、永不追加、绝不伪造 `runId` 迁入 v2。
2. **v2 三类追加事件行 Schema（每行一条 JSON）**：
   - 同一个 `runId` 产生 `1` 条 `open`、`0~N` 条 `heartbeat` 以及最终**恰好 `1` 条** `settle`：
     - **开账 (`open`)**：`v:2`, `event:"open"`, `ts` (ISO UTC), `runId`, `role`, `by` (短署名), `task`, `status` (`"assigned"` | `"assigned(background)"`), `kind` (`"foreground"` | `"background"`), 可选 `writeScopes: string[]`、`jobId`。
     - **心跳 (`heartbeat`)**：`v:2`, `event:"heartbeat"`, `ts`, `runId`（刷新该 `runId` 最新活跃时刻）。
     - **结账 (`settle`)**：`v:2`, `event:"settle"`, `ts`, `runId`, `status`（**五终态枚举**）, `cause`（非空人话原因）。
   - **五终态枚举**：`done`（交付完成）、`failed`（执行报错或未过门禁）、`cancelled`（收到中止信号）、`timedout`（超心跳窗口被兜底轮询收口）、`abandoned`（协议保留兼容态）。
3. **三条终态不变量（I1–I3）与 30 分钟心跳窗口**：
   - **I1（限时收口）**：未结算 `runId` 须在默认 `ttlMs = 30 分钟` 窗口内持续心跳，超期由 60 秒后台兜底轮询（sweeper）自动收口为 `timedout`，避免僵尸委派永久死锁角色槽位。
   - **I2（唯一幂等）**：`runId` 全局唯一，每个 `runId` 的 `settle` 行数严格 `∈ {0, 1}`。
   - **I3（严禁人工补写结算行 & `legacy` 只读识别）**：终态行只能由执行侧结算回调或 sweeper 写出，**严禁人类或 AI 人工补写任何假结算行掩盖故障**；无 `runId` 的 v1 老行、`task` 以 `结算：` 开头或 `cause == "manual-settlement"` 的历史行一律标为 `legacy` 只读统计。
4. **账本体检命令（`ledger_check.py`）**：
   - 运行 `python -B ./scripts/ledger_check.py [--ledger <path>] [--ttl-minutes 30] [--strict] [--json]`（已随本技能收编落位于 `./scripts/ledger_check.py`，支持 `--selftest` 自证）。
   - 退出码：`0` = 无硬违规（**特别注意：账本不存在或 0 行空文件也返 `0` 且报 `checked: false`，空账本等于零证据，绝不等于已验健康**）；`1` = 有硬违规（超期未结、重复/孤儿结算、非法状态、时间倒序）或 `--strict` 下 `warn > 0`；`2` = 参数错误。裸 `subagent` 不写本账本，由 PM 逐单核销回执。

### B.6 官方共存与让位协议 P1–P8（浓缩吸收原 `06-官方共存与让位协议`）

当 DSH 官方原生团队协作组件（`client-ui-agent-team` / `team_task_*`）与过渡扩展插件 `dsh-hive` 同场运行时，执行 `CoexistenceProtocol v1`（P1–P8）：

- **两大底层前提**：① **UI 槽位物理正交**——官方占会话**页头**（`conversation.session.header.actions`, `id: 'agent-team'`），`dsh-hive` 占**页身/侧栏**，零 DOM 冲突；② **官方任务板 `write_scopes` 同样是 advisory**（仅产出告警文本、不硬拦文件写入），触发让位后写面防撞仍依赖 `./scripts/scope_guard.py` + 物理隔离。
- **P1–P8 八条款精要**：
  - **P1 · 不遮蔽**：扩展侧零注册 `'agent-team'` ID，不篡改宿主官方团队 profile 行，不拦截官方协作工具。
  - **P2 · 单一真相**：Team 域事实（成员树、任务卡、消息、完成态）以宿主原生事件投影为唯一真相；`ledger.jsonl` 仅补齐宿主不表达的 `runId`、终态原因、心跳与超时维度。
  - **P3 · 指挥权让位**：命中任一官方指挥信号（① 本会话处于官方 `agentTeams` 成员树内；② 官方团队工具在当前工具表可调用）→ 扩展任务板区切为**只读镜像**并标注；发生状态分歧时**无条件官方胜**（仅记 `divergence` 黄标，严禁反向改写），扩展仅保留三块增值能力：**终态/超时收口、能力分级报告、跨会话审查**。
  - **P4 · 可配置仲裁**：配置键 `coexistence` 三档——`auto`（默认，按 P3 自动让位）、`mirror-official`（强制全程只读镜像）、`ours-first`（仅官方缺席时由扩展顶上，绝非强压官方）。
  - **P5 · 裁决可观测**：每次让位或分歧均追加写入 `$DSH_HOME/logs/collab-ops/coexistence.jsonl`（含时间戳、命中信号与条款号）。
  - **P6 · 第三方共存**：被第三方面板隐藏时仅在首行提示原因与恢复指引，严禁靠脆弱 DOM 注入强行对抗。
  - **P7 · 禁重复渲染**：扩展侧在页头零字节注册，空态复用官方一致提示语。
  - **P8 · 同名工具唯一持有**：`memory / dtodo / skill_manage` 等同名工具族任意时刻仅允许唯一活跃提供方（宿主后写覆盖会致后台锁打架）；插件切换必须停机原子执行（先退旧再启新）。

### B.7 `fish board` 共享看板协同

多独立窗口或跨日长战役中，与 `de_ws_declare` 叠加使用 `fish` 看板同步「此刻谁在动哪块」：开工先 `board(action="show", project="<前缀>")` 看重叠告警，再 `board(action="checkin", project="<前缀>", doing="<≤80字任务>", surface="<目录或文件前缀>")` 登记在场；阶段完工用 `board(action="post", kind="done", text="...")` 标结并 `checkin(status="left")` 收工下板；长动态被渲染截断到 200 字时调用 `board(action="post_full", post_id=<id>)` 读取原文。
