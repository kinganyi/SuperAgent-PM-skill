# 规程 02：控制面 Mandate 闭环、盘面实证双档回执与跨线通信握手

本规程确立跨宿主多智能体战役的「控制面集权闭环 + 数据面可审计直通」协同契约：立项定界、契约演进、口径联动与裁决权 100% 归属中央 PM；执行者回执必须交付可复核的盘面实证并原样回绑 `delegation_ref` 与 `task_id`；跨独立会话或跨工作线的确定性产物交接通过持久留痕通道与三步可靠握手完成（具体 DSH 通道映射见 `references/adapters/dsh.md`，无原生跨会话通信的宿主退化为磁盘交接信箱 + PM 调度）。

## Step 1: 签发带四格留痕、口径联动与内嵌回执骨架的中央 Mandate

### Instruction

任何执行代理或独立自治分队启动前，必须由中央 PM 签发自包含、不可变的 Mandate 委派信封，严禁口头模糊派活：

1. **Mandate ID、四格归属留痕与任务追踪锚点**：
   - `Mandate ID`：唯一委派单号（如 `M-20261212-01`）。
   - `归属四格`：`actor=<pm_agent_or_session_id>`（由当前宿主活跃身份接口获取，bot 严禁伪造 `human:*`）、`on_behalf_of=<human_owner>`、`recorded_by=super-agent-pm`、`delegation_ref=<campaign_or_tree_id>/<task_id>@v<整数版本>`（契约或写面每变更一次必须递增版本号）。
   - `任务追踪`：精确绑定 `task_id=<task_id>`（在 DSH 宿主的加速模式下同时附 `Timeline: tree=<tree_id>; tasks=<task_id>`）。
2. **强制注入串行前置依赖、单一真相源口径联动律与覆写备份锁**：
   - **`串行前置依赖`**：触及同一载体或存在上下游先后顺序的写任务，必须显式写出前置依赖任务号，无则写 `无`；并由 PM 派前实跑 `python -B ./scripts/scope_guard.py check/claim` 机器核验，彻底淘汰人肉脑记。
   - **单一真相源口径联动律（严禁机械守旧造矛盾）**：在 `冻结契约与上游输入` 中贴入完整契约原文或权威源路径+版本号（严禁传有损摘要）；**严禁下达脱离上下文的静态绝对“差异必须为 0”禁改令**——当权威主文档自身修订数字或措辞时，机械守旧会导致同一交付物内部新旧口径自相矛盾。统一按三句硬口径约束：① 严禁无据误改既定数字与约束；② 若唯一权威源已修订对应口径，须全量联动同步（正文与结构化字段一并更新）并在回执中单列变更对照；③ 若发现权威源自身前后冲突，立即停改上报 PM 裁决。
   - **`覆写备份与资源锁`**：凡需覆写现役关键交付物，Mandate 必须写明覆盖前先备份旧版至同级 `历史版本/`，并声明 `./scripts/scope_guard.py claim` 及按宿主映射卡登记额外软锁。
3. **尾部直接内嵌必填回执骨架（确保零背景执行体 100% 闭环回带）**：
   - 执行子代理默认不加载本 PM 技能；若只在 PM 规程里写归属回绑与盘面实证要求，下游根本看不见，留痕必然断链。因此每份 Mandate 末尾必须直接内嵌必填回执要求，逐字采用以下冻结模板：
   ```markdown
   ## [Mandate 委派信封模板]
   - Mandate ID: M-<日期或批次>-<序号>
   - 目标与交付物: <一句话交付物与完成标志>
   - 归属四格: actor=<pm_agent_or_session_id> | on_behalf_of=<human_owner> | recorded_by=super-agent-pm | delegation_ref=<campaign_or_tree_id>/<task_id>@v1
   - 任务追踪: task_id=<task_id> (DSH 附 Timeline: tree=<tree_id>; tasks=<task_id>)
   - 身份覆盖与职责: 你是 <职能角色>（成员态短路：禁二次派子代理；严格限制在 write_scopes 内作业）。
   - 串行前置依赖: <无 | 必须等前置任务 <id> 释放写面后再动同一文件>
   - 冻结契约与上游输入: <贴入完整契约原文或权威源路径+版本号，禁传有损摘要；口径随权威源联动，禁机械守旧造矛盾>
   - 允许写入 (write_scopes): [<精确相对路径或专属 Worktree 绝对路径；纯只读固定写 [] (只读)>]
   - 只读参照: [<只读文件路径或权威源清单>]
   - 覆写备份与资源锁: 覆盖关键产物前先备份至 `历史版本/`；并发写前跑 `python -B ./scripts/scope_guard.py claim --ledger <战役目录>/.scope-guard.json --owner <task_id> --paths <目标路径>` 并按宿主映射卡登记额外软锁。
   - 不可逆人门 (Human Gates): 触及对外发消息、公开发布、删改生产数据或修改验收标准时，停在草稿态回报 PM 请人类签字。
   - 四不准红线: ① 不写共享记忆/待办；② 不越界删移文件；③ 不跑 git commit/checkout/reset/add -A；④ 不落明文凭证。
   - 可复跑验收判据: 运行 `<确定性验收命令>`（期望 EXIT 0）；交付须核查隐性元数据层，长产物落盘，并按下方内嵌骨架回传紧凑回执（常规 ≤15 行 / 复杂 ≤25 行）。
   - 必填回执骨架: 回执必须原样包含 `归属回绑: delegation_ref=<原值> | task_id=<原值> | actor=<worker_id>` 与 `盘面实证`（写盘任务必贴改后关键原文片段/旧值 grep 归零计数/字节或哈希；纯只读标 `只读无写盘`）。
   ```
4. **派前信封机检与所有权尊重**：发单前执行 `python -B ./scripts/mandate_envelope_check.py --mode mandate --host-mode universal --file <mandate.md>`（DSH 加速模式可传 `--host-mode dsh`）；发出后在执行者未越界、未告警期间尊重其 Worker Ownership，不频繁插手微操。

### Acceptance

每张派活单均通过 `./scripts/mandate_envelope_check.py --mode mandate` 校验（`EXIT 0`），完整携带 14 项字段、口径联动说明与内嵌回执骨架，无静态零差异陷阱，全文零明文凭证或 32 位以上连续十六进制串。

### Evidence Required

落盘或归档的 Mandate 信封原件，以及 `./scripts/mandate_envelope_check.py --mode mandate` 与 `./scripts/scope_guard.py check/claim` 返回退出码 `0` 的实跑读数。

## Step 2: 验收「盘面实证」双档紧凑回执并同回合释锁闭环

### Instruction

收到执行者回执后，PM 严禁轻信“已按要求改完”之类模型口头自述（亦须防范外设 `SOFT_DENIED` 退出码 0 假成功），必须执行「盘面实证核验 + 归属回绑对账 + 同回合更新追踪状态与释锁」闭环：

1. **双档读指针紧凑回执模板（常规 `≤15` 行 / 复杂 `≤25` 行）**：
   - 常规单模块或只读取证任务按 `--tier standard` 严格控制在 `≤15` 非空行；多文件联改、总装汇总或多组对比读数的复杂任务按 `--tier complex` 放宽至 `≤25` 非空行；任何超长日志、完整源码 diff 或详尽分析一律落盘，在 `溢出读指针或阻塞单问` 只传磁盘绝对路径：
   ```markdown
   ## [读指针紧凑回执模板]（执行者 -> PM；常规 ≤15 行 / 复杂 ≤25 行）
   - 状态: <DONE | PARTIAL | BLOCKED | HANDBACK>
   - 归属回绑: delegation_ref=<campaign_or_tree_id>/<task_id>@v1 | task_id=<task_id> | actor=<worker_id>
   - 实际读写清单: 写 [<绝对路径 + 字节数摘要；纯只读填 无>]；读 [<关键参照路径>]
   - 盘面实证: <写盘类必填：改后关键原文片段(≤6行) / 旧值 grep=0 计数 / 校验和；纯只读填 只读无写盘>
   - 实跑验收: `<确定性验收命令>` -> EXIT <退出码> (<关键读数 + ISO 时间戳 + 分支/树指纹>)
   - 未跑项与三态声明: <SKIP/UNKNOWN 项及原因；无漏项明写"单元门全绿，待 Phase 2 总装复跑">
   - 溢出读指针或阻塞单问: <无 | 详尽报告绝对路径 | 契约缺口/人门待签项>
   - IS_PASS: <YES | NO>
   ```
2. **「交盘面实证，不认口头已完成」硬门禁**：
   - 写盘类任务状态为 `DONE` 时，`盘面实证` 必须提供至少一项可直接复核的磁盘实证：① 改后关键原文片段（`≤6` 行）；② 旧值 `grep` 归零计数（如 `grep old_val -> 0 hits`）；③ 文件实际字节数、行号或校验和。纯只读任务显式填 `只读无写盘`。
   - 缺 `盘面实证`、缺 `delegation_ref` / `task_id` 回绑、或状态为 `DONE` 却无 `EXIT` 退出码与时间/树锚点，PM **一律判未完成并立即打回补证**。
3. **收单同一回合同步追踪状态与释放 `scope_guard.py` 写面**：
   - 核验通过且 `IS_PASS: YES` 后，PM 必须在**收单的同一回合内**同步完成：① 更新战役唯一总台账与宿主任务追踪（DSH 下同步 `Timeline`）中该 `task_id` 的完成态，消除“已完工仍挂在途”滞后病；② 运行 `python -B ./scripts/scope_guard.py release --ledger <战役目录>/.scope-guard.json --owner <task_id>` 释放写面解除下游阻塞；③ 累计收单达 `5~8` 单或阶段收口时，立即刷新 `SESSION_STATE.md`。

### Acceptance

100% 写盘回执通过 `./scripts/mandate_envelope_check.py --mode receipt --tier standard|complex` 校验且含可复核盘面实证；零口头假完成；零已验任务滞留进行中状态；已结写面及时释放。

### Evidence Required

执行者回执原件、`./scripts/mandate_envelope_check.py --mode receipt` 返回 `EXIT 0` 的校验输出、同步更新后的总台账状态及 `./scripts/scope_guard.py release` 回执。

## Step 3: 建立持久留痕数据面与三步可靠跨线握手

### Instruction

当战役存在多个独立会话分队或跨工作线上下游交接时，契约内确定性产物可在数据面直通流转，免去把巨量内容反复搬回 PM 主脑；但必须克服“阅后即焚”与“发完不唤醒导致双双空闲死等”两大经典故障：

1. **严禁使用阅后即焚私信做正式交接**：
   - 正式产物交接单与破界上报必须投递至**持久留痕通道**（具备跨会话广播房间的宿主一律投递至项目持久房间而非阅后即焚一对一私信，DSH 细则见 `references/adapters/dsh.md`；无原生房间能力的宿主在 `<战役控制目录>/handoffs/` 下按单号落盘只增不删的交接文件）。
   - 所有参战独立会话必须在战役总台账登记清晰的会话/执行体 ID、角色全称与短别名，杜绝多窗口身份串味（署名前以机器身份读数为准，不盲信共享记忆里的前任叙事）。
2. **执行跨线交接三步可靠握手**：
   - **第一步 · 持久投递交接单**：写明 `[HANDOFF][<delegation_ref>] <上游> -> <下游>`，仅附产物绝对路径、盘面实证摘要、自检退出码与接棒提示（严禁在消息正文倾倒整份万字稿或大段 diff）。
   - **第二步 · 显式触发/唤醒下游**：先查下游当前运行态——若已在忙则排队等待、切勿连发制造踩踏；若处于空闲/离线，显式调用宿主唤醒原语（或由 PM 调度下一棒执行体），明确指引其读取对应持久交接单并按所持 Mandate 作业。
   - **第三步 · 延时核验真启动**：触发唤醒后必须二次核查下游真实活跃状态（如等数秒后对比最新活跃时间戳或确认进程/任务真正进入运行态），严防“消息已入队但会话因配置/恢复错误静默秒退”的假交接。

### Acceptance

每次跨独立会话/跨工作线交接均具备持久可审计记录，且完整走完「持久投递 → 显式唤醒 → 核验真启动」三步闭环；零因漏唤醒导致的无限干等，零因阅后即焚导致的对账断链。

### Evidence Required

持久通道交接记录（房间消息 ID 或 `handoffs/` 落盘文件路径）、下游唤醒触发记录以及二次核验其进入运行态或产出回执的读数。

## Step 4: 四类破界信号中断直通与 HANDBACK 升级裁决

### Instruction

数据面直通仅限「契约内确定性交接」。执行体在接棒或作业途中一旦触及以下 **四类破界信号** 之一，严禁上下游私自协商修改契约或越界硬干，必须立即中断直通并回禀中央 PM 裁决：

1. **信号一 · 契约不足或权威源冲突**：上游产物缺字段、偏离 Phase 0 约定、唯一权威源前后自相矛盾，或下游发现不扩充接口签名就无法达成目标。
2. **信号二 · 写面冲突**：修复缺陷需改动 `write_scopes` 之外的文件，或 `scope_guard.py` / 宿主软锁 / 共享看板提示目标文件或外部独占服务正被其他活跃任务占用。
3. **信号三 · 触及不可逆人门（Human Gate）**：进入对外发消息、公开发布、删改生产库表/日程、不可恢复硬删除、或需调整人类已核定验收标准的关口。
4. **信号四 · 超界退单（`HANDBACK`）**：只读代理发现需改盘、触发宿主子代理权限墙、缺失不可自愈环境依赖、或连续 2 轮自修仍未过单元门时，严禁就地越界写入，必须按以下冻结 4 行退单信封（由 `./scripts/mandate_envelope_check.py --mode handback` 校验）退回 PM：
   ```markdown
   ## [HANDBACK 超界退单信封]
   - 原单/消息标识: <Mandate ID 或消息 ID (含 delegation_ref)>
   - 超界原因: <超出只读/write_scopes 边界、触发宿主权限墙或缺失前置契约的具体事实>
   - 已触碰写面声明: <零越界写入（0 文件修改） | 已回滚至快照>
   - 重路由建议: <请 PM 升档重划 write_scopes 签发 @v(n+1) 新单，或改派具备对应特权的根会话/执行体>
   ```

中央 PM 接报后，立即暂停受影响支线并按需 `./scripts/scope_guard.py release` 释放原占坑：属契约或写面重划的，由 PM 单点更新 Phase 0 基座、递增签发 `@v<n+1>` 版新 Mandate 并同步总台账；属不可逆人门的，由 PM 呈人类显式签字；裁决落定后重新按 Step 3 恢复流转。

### Acceptance

执行层零私自篡改契约、零越界写盘、零绕过 PM 跨过人门；所有异常中断均经 PM 留痕裁决并递增 Mandate 版本号后再恢复。

### Evidence Required

`[ESCALATION]` 或 `HANDBACK` 退单原件、`./scripts/mandate_envelope_check.py --mode handback` 返回 `EXIT 0` 校验输出、总台账裁决记录与递增后的 `@v<n+1>` 新 Mandate（若涉人门则附人类显式答复）。
