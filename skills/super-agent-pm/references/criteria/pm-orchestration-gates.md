归属: human:anyi

# Super Agent PM 跨宿主编排硬判据门禁（PM Orchestration Gates）

本文件为 `super-agent-pm`（SuperFish 职能标识 `func_super_agent_pm`，面向任意 Agent 宿主并内置 DSH 0.3.0 满血加速卡）的声明式验收判据真身，由 `human:anyi` 拥有最终解释与变更审批权。每条判据均遵循「能失败才算判据」铁律：必须同时给出正向对照组（绿灯 `PASS`）与负向变异组（坏输入必红 `FAIL`），并对缺环境证据的情形显式标定 `UNKNOWN`（严禁以缺证据冒充通过）。下列脚本命令均相对当前技能根目录解析。

## Gate 0: 跨宿主 9 维自主深评与三态能力映射门（G-HOST-ASSESS）

- **声明断言**：
  1. 凡在非 DSH 宿主、陌生宿主或刚经历大版本升级的宿主上，于新项目或新战役首次启动中档（串行接力）或重档（多写者并发）协作前，必须先按 `references/procedures/00-host-self-assessment.md` 完成 D1–D9 自主实测，并落盘 `<战役控制目录>/host-capability-map.md`。
  2. D1 宿主身份识别严守「显式传入 > 当前进程活跃会话信号 > cwd 特征 > 静态唯一家目录（标 `UNKNOWN`）」，严禁凭用户级 `CODEX_HOME` 等常驻静变量或磁盘残留目录盲猜宿主引发多宿主串判。
  3. 映射卡必须对 9 维逐一给出严格三态分类（**原生满血 / 脚本与文件协议替代 / 能力缺失已降级**），重点覆盖 D4 真实失败语义（`fail-open` / `SOFT_DENIED` 退出码 0 假成功 / Shell 旁路）与 D7 自动放行隐患，并在末尾列明「本次部署降级与不能承诺清单」。
  4. 仅当通过活跃信号实证当前为现役 **DSH** 宿主时，允许直跳 `references/adapters/dsh.md` 满血加速卡，并以 `python -B ./scripts/dsh_pm_probe.py --human`（含 `P8.env_pitfalls`）作为等效底盘实证。
- **检验命令**：
  - 通用宿主：核查 `<战役控制目录>/host-capability-map.md` 存在性、顶部 `as-of` 时刻、D1–D9 三态完整性与降级声明；
  - DSH 宿主：`python -B ./scripts/dsh_pm_probe.py --human`（及 `python -B ./scripts/dsh_pm_probe.py --selftest`）。
- **对照组与变异预期**：
  - 正向对照组：非 DSH 宿主中/重档开战前具备完整 9 维三态 `host-capability-map.md` 且后续派单不越降级上限；DSH 宿主直跳加速卡且探针输出 `EXIT 0` + 三维边界 + `P8.env_pitfalls` → `PASS`。
  - 负向变异组：在 Codex/WorkBuddy 等非 DSH 宿主未落盘 `host-capability-map.md` 即盲发并发写单、凭 `~/.dsh` 静态目录误判成 DSH、或 DSH 探针遇损坏配置/缺失预设目录 → 判 `FAIL` 并阻断派工。

## Gate 1: 技能包双栖编码、Codex 5 键白名单与 sffunction@1 结构门（G-DOC-SCHEMA）

- **声明断言**：
  1. `SKILL.md` 及 `references/` 下全部 10 份文档（总计 11 份）必须为 **UTF-8 无 BOM（首三字节非 `EF BB BF`）+ 纯 LF（`\n`，零 `\r\n`）**，全文零明文凭证（不含私钥块头、API 密钥前缀或 32 位及以上连续十六进制长串）。
  2. `SKILL.md` 首行严格等于 `---`，Frontmatter 严格遵守 **Codex 5 键白名单**（仅允许 `name / description / license / allowed-tools / metadata`），`name: super-agent-pm`，单行双引号 `description` 字符数 `<= 380` 且不含尖括号；正文首段 `<= 300` 字概要，显式包含 `## Covers` 与 `## Does Not Cover`，且不含 `## Notes` 杂项逃生口。
  3. `references/manifest.yml` 与 `references/retrieval.yml` 前 5 行内必含顶层 `schema: sffunction@1`。
  4. `references/procedures/00..04.md` 全部 5 篇单篇字节数严格 `< 28672`（28 KB，低于 SuperFish `procedure_max_bytes=32768` 硬门），二级标题严格从 1 连续递增 `## Step 1: ...` 至 `## Step N: ...`，每步内嵌 `### Instruction`、`### Acceptance`、`### Evidence Required` 三小节。
  5. 本判据文件第 1 行顶格匹配 `^归属:\s*human:anyi`；`references/cases/battle-lessons.md` 共 18 案且按 `## CASE-PM-NN` 拆条后单条均 `< 2.5 KB`（远低于 16,384 B 上限）并全部通过 `admission._structure_gate(kind="lesson")`。
- **检验命令**：
   - Codex 官方校验器：`python -B <CODEX_HOME>/skills/.system/skill-creator/scripts/quick_validate.py <skill_root>`
   - SuperFish 原生四校验器：`<SUPERFISH_HOME>/.venv/Scripts/python.exe` 调用 `docs.validate`、`criteria.scan`、`validation.validate_steps` + `validate_body_steps`、`admission._structure_gate`（含 5 篇 `procedure` 与 18 案 `lesson`）
  - 字节级 UTF-8 无 BOM / 纯 LF / 零敏感串 / `description <= 380` 校验脚本。
- **对照组与变异预期**：
  - 正向对照组：11 份文件全部合规，Codex 校验与 SuperFish 四模块全部 `EXIT 0` → `PASS`。
  - 负向变异组：向 `SKILL.md` Frontmatter 注入第 6 个非法键、首部加 BOM、插入 CRLF、把 `## Step 2:` 改为 `## Step 3:`、删去任一 `### Evidence Required`、塞入 32 位 hex 串或将第 1 行归属塞进表格 → 校验器必返非零退出码并精确定位违规项。

## Gate 2: 双档回执「盘面实证 + 归属回绑」与双模校验闭环门（G-RECEIPT-CLOSURE）

- **声明断言**：
  1. 所有执行者回执必须通过双档读指针模板机检（常规 `--tier standard` `<= 15` 非空行 / 复杂 `--tier complex` `<= 25` 非空行），支持 `--host-mode universal|dsh` 双模校验，**原样回带 `归属回绑: delegation_ref=<原值> | task_id=<原值> | actor=<worker_id>`**（DSH 模式同时校验 `timeline_tasks` 兼容绑定）。
  2. 写盘类任务状态为 `DONE` 时，必须在 `盘面实证` 中交付改后关键原文片段（`<= 6` 行）/ 旧值 `grep=0` 计数 / 文件字节或哈希（纯只读标 `只读无写盘`）——彻底防范模型口头报喜及外设 `SOFT_DENIED` 退出码 0 假成功；**无盘面实证一律判未完成打回**。
  3. PM 验收通过后须在同一回合同步更新战役唯一总台账、宿主任务追踪（DSH 同步 `Timeline`）并释放 `./scripts/scope_guard.py` 写面，消除已完工滞留进行中的进度漂移。
- **检验命令**：
  - `python -B ./scripts/mandate_envelope_check.py --mode receipt --host-mode universal --tier standard --file <receipt.md>`（复杂档用 `--tier complex`，DSH 加速用 `--host-mode dsh`，另跑 `--selftest`）
- **对照组与变异预期**：
  - 正向对照组：回执含完整 `delegation_ref` + `task_id` + `盘面实证` + `EXIT 0` 锚点且行数未超分档上限 → `EXIT 0`。
  - 负向变异组：回执只写口头“已更新完成”而无 `盘面实证`、缺失 `delegation_ref` / `task_id`、或行数超标 → 脚本必返非零退出码阻断入账。

## Gate 3: 中央 Mandate 信封、口径联动与派前 `./scripts/scope_guard.py` 防撞门（G-MANDATE-SCOPE）

- **声明断言**：
  1. PM 签发的每份 Mandate 必须完整携带四格归属字段（`actor`、`on_behalf_of`、`recorded_by`、`delegation_ref`）、`任务追踪`（DSH 附 `Timeline`）、`串行前置依赖`、完整上游契约原文与**单一真相源口径联动规则**（严禁下达脱离权威源演进的静态绝对禁改令）、显式 `write_scopes`（纯只读写作 `[] (只读)`）、`覆写备份与资源锁`、`不可逆人门 (Human Gates)`、四不准红线、客观可复跑验收命令以及**末尾内嵌的必填回执骨架**；全文零敏感凭证串。
  2. 任何写盘委派发出前，PM 必须运行 `./scripts/scope_guard.py check` 与 `claim` 登记在途写面（淘汰人肉脑记），且同战役统一 Windows Junction 规范路径口径；收单验完即同回合 `release`。
- **检验命令**：
  - `python -B ./scripts/mandate_envelope_check.py --mode mandate --host-mode universal --file <mandate.md>`（DSH 加速传 `--host-mode dsh`，另跑 `--selftest` 含模板防漂移校验）
  - `python -B ./scripts/scope_guard.py check --ledger <战役目录>/.scope-guard.json --paths <路径>`、`claim`、`release`、`list`（及 `--selftest`）
- **对照组与变异预期**：
  - 正向对照组：Mandate 14 项字段与内嵌骨架齐全、零凭证且 `./scripts/scope_guard.py check` 零冲突 → `EXIT 0`。
  - 负向变异组：缺 `delegation_ref` / `串行前置依赖` / 内嵌骨架、`write_scopes` 含 `..` 越界段、夹带敏感串、或向已被在途任务 `claim` 的重叠路径重复发写单 → 必返非零退出码拒绝派发。

## Gate 4: 兵种特权边界、跨会话转向防环路与运行时护栏门（G-PRIVILEGE-RUNTIME）

- **声明断言**：
  1. 执行体选型严守《宿主能力映射卡》特权边界，零越权触发宿主权限墙；不支持多独立根会话的宿主将一切人类审批、长程目标、定时调度与系统级桌面操作收归 PM 根会话执行。
  2. DSH 加速模式下严守五项根会话特权线（`ask_user_question / timeline_* / create_goal / schedule_* / cua L1` 禁派给 `subagent` 或 `team_*`）；`session_send_message` 仅限 PM 单向精准转向既有普通根会话并登记单号，严禁形成自动循环互发风暴。
  3. 严守长任务防遗忘与合法收口护栏：每实质回合收尾清点全部未结后台作业并记入 `SESSION_STATE.md` 第②段 `pending_jobs`（DSH 对应 15s 转后台、`maxConsecutiveWakes: 8`、`inlineOutputBytes: 1024`）；目标收口严格在合法回合执行（DSH 不在子代理完成通知唤醒回合硬调 `update_goal(complete|blocked)`）。
- **检验命令**：审计战役总台账兵种映射列、跨会话转向台账、每回合后台作业清点记录与运行日志（DSH 下另对账 `ledger_check.py` 与 `coexistence.jsonl`）。
- **对照组与变异预期**：
  - 正向对照组：特权操作全在合法根会话、跨会话转向零环路、后台作业零遗失、目标收口零非法回合报错 → `PASS`。
  - 负向变异组：把特权能力派给受限子代理撞墙、两会话自动互发循环、遗忘后台 Job 丢失结果、或在非法回合硬调目标完结报错 → 判 `FAIL`。

## Gate 5: 跨线数据面持久留痕、三步可靠握手与 HANDBACK 门（G-HANDOFF-HANDSHAKE）

- **声明断言**：
  1. 跨独立会话或跨工作线的正式产物交接严禁使用阅后即焚私信：DSH 加速模式 100% 投递至 `room:<room-id>` 30 天留存通道并完整走完「`de_broadcast(send, room:*)` → `de_session(wake)` → 延时 3~5 秒 `de_session(status)` 核验 `running` 或活跃时间推进」三步握手；无原生跨会话通道的宿主统一落盘 `<战役控制目录>/handoffs/` 只增不删文件并由 PM 显式调度核验。
  2. 遇契约不足/权威源冲突、写面冲突、不可逆人门或 `HANDBACK` 四类破界信号，必须立即中断数据面直通回禀中央 PM 裁决并递增 `@v<n+1>` 版本号。
- **检验命令**：
  - 核查持久房间历史（`de_broadcast(list, all)`）或 `handoffs/` 落盘记录与下游真启动读数；
  - 退单校验：`python -B ./scripts/mandate_envelope_check.py --mode handback --host-mode universal --file <handback.md>`（DSH 传 `--host-mode dsh`）。
- **对照组与变异预期**：
  - 正向对照组：每次交接有持久留痕与真启动实证，退单符合 4 行信封且 `EXIT 0` → `PASS`。
  - 负向变异组：只发广播不唤醒致下游永久静默、发阅后即焚一对一私信致审计断链、或私自改契约/越界写盘未发 `HANDBACK` → 判 `FAIL`。

## Gate 6: 可插拔工具黑盒四问、3 样板前置、覆写前备份与隐性元数据零失真门（G-ISOLATION-QUALITY）

- **声明断言**：
  1. 任何外部 MCP、CLI 或桌面外设上阵前须完成「状态共享性、写入粒度、可逆性与外发人门、含隐性元数据层的客观可检验性」四问定性：单进程有状态外设禁无隔离并发混调；整包覆写载体（`.docx/.pptx/.xlsx`、全画布重排、无锁清单）禁并发双写（必走 Phase 1 分片 → Phase 2 单点总装）。
  2. **3 样板前置闸门**：大规模改写、视觉/声口定调或批量生产前，必先产 3 处样板经人类确认后再全量铺开。
  3. **覆写前备份与物理隔离**：覆写现役关键产物前必先备份至同级 `历史版本/`；同仓 `>=2` 写者并发必由 PM 预建 `git worktree` 并写死绝对路径（宿主不支持则降级中档串行）；跨窗口/独占外设叠加宿主软锁与共享看板（资源 URI 编码）。
  4. **隐性元数据零失真验收律**：Phase 2 封板前对图片 `alt`/`aria-*`、表格隐藏行列与公式缓存、PPT 演讲者备注、代码注释/OpenAPI、音视频元数据及样式暗色/`reduced-motion` 分支做确定性核查——要么随单一真相源脚本同步，要么经授权清空未核对的 AI 自动描述。
  5. 触及不可逆人门必停草案态并获人类显式签字（跳过提问绝不等于批准，且严防自动放行配置绕过）。
- **检验命令**：核查 3 样板确认记录、`历史版本/` 备份清单、`git worktree list`、`./scripts/scope_guard.py list` 及 Phase 2 隐性元数据扫描脚本 `EXIT 0` 输出。
- **对照组与变异预期**：
  - 正向对照组：先过 3 样板再放量、覆写前均有备份、隐性元数据零失真、写面互斥且人门有显式授权 → `PASS`。
  - 负向变异组：跳过样板直接全量重写跑偏、覆写现役核心文件无备份、图片 `alt` 残留失真报价、两名写者同改主目录或将跳过提问当批准 → 判 `FAIL`。

## Gate 7: 单一真相三态总台账、`SESSION_STATE.md` 硬性计数心跳与反交棒门（G-SINGLE-TRUTH）

- **声明断言**：
  1. 战役控制目录严格保持唯一主控总台账（`PASS / SKIP / UNKNOWN` 三态分明，缺证据绝不标 `PASS`；判据写 `EXIT 0 + 0 FAIL + 基线对账`，不锁死易过期的固定通过数；改头部统计必全文核平明细）与五段式 `SESSION_STATE.md`，零多版本计划废稿增殖。
  2. **`SESSION_STATE.md` 硬性计数心跳**：Phase 0 建首版；每阶段收口 / 每累计收单 `5~8` 个执行单 / 每次关键口径拍板必刷新，第②段单列 `pending_jobs`；压缩恢复后首个动作必先读盘双锚点，禁凭印象断言原文出处。
  3. PM 直出严格受限于“面向沟通精炼文本 + 高度依赖主会话专属上下文 + `<= 1500` 字”三条件；全文与对话严禁出现劝说人类“开新会话 / 换会话 / 交棒”字样。
- **检验命令**：
  - `python -B ./scripts/campaign_doc_check.py --state <SESSION_STATE.md> --ledger <总台账.md> --live-docs <战役控制目录>`（及 `--selftest`）
- **对照组与变异预期**：
  - 正向对照组：唯一台账 + 五段齐全含 `pending_jobs` 的 `SESSION_STATE.md` + 零废稿增殖 + 零劝换会话词条 → `EXIT 0`。
  - 负向变异组：活区出现 `plan-v2.md` / `status_backup.md`、`SESSION_STATE.md` 缺段或滞后未建、把 `UNKNOWN` 伪标 `PASS` 或出现劝换会话词条 → 脚本必返非零退出码判 `FAIL`。

## Gate 8: 证据覆盖度对齐、真进程与变异自证及盲审三级分流门（G-BLIND-REVIEW）

- **声明断言**：
  1. 交付结论颗粒度严禁大于实测覆盖面；自编验收脚本及重构搬迁后的测试必过**变异阴性自证**（防 Mock 打在旧空壳上制造假绿）；新能力至少包含 1 条真进程/真接口端到端判据（仅离线夹具绿必须降级声明未验面）；主线强连贯产物由单主笔接力。
  2. **盲审三级分流与强制异构模型盲审**：
     - **一级（必过异构模型盲审）**：结构重组、高改动率全文重写、核心业务/安全改动或对外正式终稿，必须显式指派**与实现者不同的异构模型**执行物理隔离盲审（宿主客观不支持异构切换须先在映射卡降级并经人类知情）；投喂仅含「产物绝对路径 + 用户原始需求与客观硬判据」，零实现者自述；盲审官独立复跑 `EXIT 0`（带 ISO 时间戳与树指纹）且达 `0 🔴 致命 / 0 🟠 严重`（修复最多 2 轮，超限报 `Known Issues`），方可签发 `IS_PASS: YES`。
     - **二级（确定性变异脚本替代）**：仅局部微调且 100% 由变异自证脚本覆盖并 `EXIT 0`。
     - **三级（人类显式豁免）**：极端时间压力下必经人类显式提问授权，并在总台账诚实标定 `SKIP（人类豁免·待补盲审）`。
- **检验命令**：审计变异自证双证记录、真进程 E2E 读数、三级分流判定、一级盲审模型异构与纯净投喂参数及盲审报告独立复跑输出。
- **对照组与变异预期**：
  - 正向对照组：一级盲审模型异构、输入纯净、亲自复跑 `EXIT 0` 且 `0 🔴 / 0 🟠`；二级有脚本双证；三级有显式授权与 `SKIP（人类豁免·待补盲审）` 标定 → `PASS`。
  - 负向变异组：编写者自评冒充盲审、一级交付用同模型或混入实现者自述、离线夹具绿或空壳 Mock 冒充 E2E、或未经人类同意擅跳盲审直报 `IS_PASS: YES` → 判 `FAIL`。
