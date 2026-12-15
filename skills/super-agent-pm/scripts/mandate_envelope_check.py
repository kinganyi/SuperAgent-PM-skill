#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mandate 派活信封、四格留痕与双档读指针回执校验器（mandate_envelope_check.py）。

支持三种模式（--mode）与双宿主模式（--host-mode universal|dsh，默认 universal）：
  mandate   校验 PM 签发的不可变派活信封（基础要素 + 任务追踪/Timeline 绑定 + 回执契约要求 +
            防静态零差异口径陷阱 + 四格归属留痕 + --caller bot 禁伪造人类身份 + 零明文密钥）
            - universal 模式：要求任务追踪（`- 任务追踪:` 或 `- Timeline:`）含非空 task_id= 或 tasks=（缺报 MISSING_TASK_TRACKING）
            - dsh 模式：要求同时含非空 tree= 与 tasks=/task_id=（缺报 MISSING_TIMELINE_BINDING）
  receipt   校验执行者返回的紧凑读指针回执（--tier standard <=15 行 / complex <=25 行 +
            允许 <=6 行短原文实证代码块、禁 diff --git 与 >6 行代码块 + 强制回带
            delegation_ref 与 task_id/timeline_tasks/tasks（缺报 MISSING_TASK_ID_REF）+
            写盘类 DONE 强制盘面实证 + 零明文密钥）
  handback  校验超界退单重路由信封（原单标识 + 超界原因 + 零越界/已回滚写面声明 + 重路由建议）

退出码语义：
  0 = ok / pass（零违规；或 --selftest 对照组全绿且全部单点变异精确命中变红）
  1 = red / violation（检出至少 1 条契约违规；或 --selftest 失败）
  2 = usage_error（参数错误或输入文件不存在/不可读）
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Any


SCHEMA_VERSION = "super-agent-pm/envelope-check@3"
MODES = ("mandate", "receipt", "handback")
HOST_MODES = ("universal", "dsh")
CALLERS = ("lead", "bot")
RECEIPT_TIERS = ("standard", "complex")
RECEIPT_LINE_LIMITS = {
    "standard": 15,
    "complex": 25,
}
MAX_INLINE_CODE_BLOCK_LINES = 6

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("BEARER_JWT", re.compile(r"\bBearer\s+eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]{4,})+")),
    ("API_KEY_SK", re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b")),
    ("GITHUB_PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS_AKIA", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("PRIVATE_KEY_PEM", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("HEX32_TOKEN", re.compile(r"(?<![0-9a-fA-F-])[0-9a-fA-F]{32,}(?![0-9a-fA-F-])")),
)

QUAD_KEYS = ("actor", "on_behalf_of", "recorded_by", "delegation_ref")

VAGUE_SCOPE_RE = re.compile(r"^(?:待定|未定|按需|按需决定|无限制|任意|随意|TBD|TODO|N/A|-)$", re.IGNORECASE)
VAGUE_ACCEPTANCE_ONLY_RE = re.compile(
    r"^(?:确保正常|功能正常|保证可用|没有报错|确保无误|测试通过|一切正常|正常即可)[。！!.\s]*$"
)
CONCRETE_ACCEPTANCE_RE = re.compile(
    r"(`[^`]+`|\b(?:python|python3|pytest|node|pnpm|npm|pwsh|cargo|go\s+test|EXIT\s*0|--selftest)\b|断言|核验|退出码)",
    re.IGNORECASE,
)

ABSOLUTE_ZERO_DIFF_RE = re.compile(
    r"(?:差异\s*(?:必须为|须为|应为|为|=|==|＝)\s*0|0\s*差异|零差异)"
)
SOURCE_LINKAGE_RULE_RE = re.compile(
    r"(?:权威源|主文档|联动|上报|例外|单一真相|回禀|同步更新)"
)

EXIT_CODE_EVIDENCE_RE = re.compile(
    r"(?:\bEXIT\s*[:=]?\s*\d+\b|\bexit\s+code\s*[:=]?\s*\d+\b|退出码\s*[:=]?\s*\d+)",
    re.IGNORECASE,
)
TIME_OR_TREE_ANCHOR_RE = re.compile(
    r"(?:\b20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2})?|\bas-of\b|\bcommit\b|\bbranch\b|\btree\b|\bworktree\b|@[0-9a-fA-F]{7,40}\b)",
    re.IGNORECASE,
)

READONLY_RW_RE = re.compile(
    r"(?:写\s*[:：]?\s*\[\s*(?:无|空|none|0)?\s*\]|写\s*[:：]\s*(?:无|0\s*个?文件|无写盘)|只读无写盘|纯只读|\[\]\s*\(只读\)|零写入|无写盘)",
    re.IGNORECASE,
)
CONCRETE_DISK_PROOF_RE = re.compile(
    r"(?:\bgrep\b|\brg\b|匹配\s*\d+|命中\s*\d+|\bsha256\b|\d+\s*(?:B|KB|MB|字节|bytes)\b"
    r"|\bL\d+(?:-L?\d+)?\b|\.[A-Za-z0-9]{1,8}:\d+\b|`[^`\n]{3,}`|```|\bEXIT\s*[:=]?\s*\d+\b"
    r"|\d+/\d+|原文|首行|末行|行数\s*[:=]?\s*\d+)",
    re.IGNORECASE,
)
VAGUE_DISK_PROOF_ONLY_RE = re.compile(
    r"^(?:已更新|已完成|已落盘|已修改|已写入|已核对|全部完成|一切正常|正常|OK|DONE)[。！!.\s]*$",
    re.IGNORECASE,
)

SAFE_HANDBACK_SURFACE_RE = re.compile(
    r"(?:零越界|零写入|未写入|未改写|未修改|未触碰|无越界写入|0\s*个?文件写入|已回滚|回滚至快照)"
)


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _finding(rule_code: str, message: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "level": "red",
        "rule_code": rule_code,
        "message": message,
        "detail": detail or {},
    }


def _scan_secrets(text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    # 豁免显式 sha256 盘面校验和，避免合法摘要误报 HEX32_TOKEN
    scrubbed = re.sub(r"\bsha256\s*[:=]\s*[0-9a-fA-F]{32,64}\b", "sha256=<digest>", text, flags=re.IGNORECASE)
    for kind, pattern in SECRET_PATTERNS:
        match = pattern.search(scrubbed)
        if match:
            snippet = match.group(0)
            masked = snippet[:10] + "..." if len(snippet) > 10 else "***"
            findings.append(
                _finding(
                    "PLAINTEXT_SECRET_DETECTED",
                    f"检测到疑似明文凭证特征 ({kind}: {masked})，违反零明文密钥红线",
                    {"secret_kind": kind},
                )
            )
    return findings


def _extract_section_or_field(text: str, label_patterns: tuple[str, ...]) -> str | None:
    """提取 Markdown 二/三级标题段落内容或列表/键值字段行内容。"""
    lines = text.splitlines()
    joined_labels = "|".join(label_patterns)
    heading_re = re.compile(rf"^#{{1,4}}\s*(?:[①②③④⑤⑥⑦⑧\d.\s]*)(?:{joined_labels})\b.*$", re.IGNORECASE)
    kv_re = re.compile(
        rf"^\s*(?:[-*+]\s+|\d+\.\s+)?\**(?P<k>{joined_labels})\**\s*(?:\([^)]*\))?\s*[:：=]\s*(?P<v>.*)$",
        re.IGNORECASE,
    )

    for idx, line in enumerate(lines):
        m_kv = kv_re.match(line)
        if m_kv:
            base_indent = len(line) - len(line.lstrip(" \t"))
            val_parts = [m_kv.group("v").strip()]
            j = idx + 1
            in_fence = False
            while j < len(lines):
                nxt = lines[j]
                if nxt.lstrip().startswith("```"):
                    in_fence = not in_fence
                    val_parts.append(nxt.strip())
                    j += 1
                    continue
                if in_fence:
                    val_parts.append(nxt)
                    j += 1
                    continue
                if not nxt.strip():
                    break
                nxt_indent = len(nxt) - len(nxt.lstrip(" \t"))
                if nxt_indent > base_indent:
                    val_parts.append(nxt.strip())
                    j += 1
                    continue
                if re.match(r"^\s*(?:[-*+]\s+\**[^:：]+[:：]|#{1,4}\s+|\d+\.\s+\**[^:：]+[:：])", nxt):
                    break
                if nxt.lstrip().startswith("- "):
                    val_parts.append(nxt.strip())
                    j += 1
                else:
                    break
            combined = " ".join(p for p in val_parts if p).strip()
            return combined

        if heading_re.match(line.strip()):
            body_lines: list[str] = []
            j = idx + 1
            while j < len(lines):
                nxt = lines[j]
                if re.match(r"^#{1,4}\s+", nxt.strip()):
                    break
                if nxt.strip():
                    body_lines.append(nxt.strip())
                j += 1
            return "\n".join(body_lines).strip()

    return None


def _extract_kv_token(text: str, key: str) -> str | None:
    patterns = (
        re.compile(
            rf"(?:^|[|\s,;(\[])`?{key}`?\s*[:=：]\s*`?([^|\n,;()\[\]]+?)`?(?=\s*(?:\||$|,|;|\(|\)|\]|\n))",
            re.MULTILINE,
        ),
        re.compile(rf"^\s*[-*+]?\s*\**`?{key}`?\**\s*[:：=]\s*(.+)$", re.MULTILINE),
    )
    for pat in patterns:
        m = pat.search(text)
        if m:
            val = m.group(1).strip().strip("`").strip()
            if val:
                return val
    return None


def _extract_attribution_quad(text: str) -> dict[str, str]:
    """提取 actor / on_behalf_of / recorded_by / delegation_ref 四格值。"""
    quad: dict[str, str] = {}
    for key in QUAD_KEYS:
        val = _extract_kv_token(text, key)
        if val:
            quad[key] = val
    return quad


def _is_placeholder(val: str) -> bool:
    stripped = val.strip()
    if not stripped:
        return True
    if stripped.startswith("<") and stripped.endswith(">"):
        return True
    return stripped.upper() in ("TBD", "TODO", "NONE", "NULL", "N/A")


def _check_mandate_receipt_contract(text: str) -> bool:
    """检查 Mandate 末尾/回执要求段落是否显式要求子代理回带 delegation_ref 与 task_id/timeline_tasks/tasks。"""
    contract_chunks: list[str] = []
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if re.search(r"(?:回执|回带|回绑|receipt|骨架|验收判据|返回要求)", line, re.IGNORECASE):
            contract_chunks.append(line)
            j = idx + 1
            while j < len(lines) and (
                lines[j].startswith("  ")
                or lines[j].startswith("\t")
                or lines[j].lstrip().startswith("- ")
                or lines[j].lstrip().startswith("```")
            ):
                contract_chunks.append(lines[j])
                j += 1

    receipt_sec = _extract_section_or_field(
        text,
        (r"必填回执骨架", r"回执要求", r"回执契约", r"回执骨架", r"回执格式", r"可复跑验收判据", r"客观验收与回执"),
    )
    if receipt_sec:
        contract_chunks.append(receipt_sec)

    combined = "\n".join(contract_chunks)
    has_deleg = bool(re.search(r"\bdelegation_ref\b", combined))
    has_tasks = bool(re.search(r"\b(?:task_id|timeline_tasks|tasks)\b", combined))
    return has_deleg and has_tasks


def validate_mandate(text: str, *, caller: str = "lead", host_mode: str = "universal") -> list[dict[str, Any]]:
    if host_mode not in HOST_MODES:
        raise ValueError(f"不支持的宿主模式: {host_mode}")

    findings: list[dict[str, Any]] = []

    # ① Mandate ID
    mandate_id = _extract_section_or_field(text, (r"Mandate\s*ID", r"Mandate[-_]ID", r"委派单号", r"委派标识"))
    if not mandate_id or _is_placeholder(mandate_id):
        findings.append(_finding("MISSING_MANDATE_ID", "缺少非空的 'Mandate ID' 字段"))

    # ② 目标与交付物
    goal = _extract_section_or_field(text, (r"目标与交付物", r"目标与产出", r"任务目标与交付物"))
    if not goal or _is_placeholder(goal):
        findings.append(_finding("MISSING_GOAL_DELIVERABLES", "缺少非空的 '目标与交付物' 声明"))

    # ③ 任务追踪 / Timeline 绑定行（双模校验：universal / dsh）
    task_tracking_line = _extract_section_or_field(text, (r"任务追踪",))
    timeline_line = _extract_section_or_field(text, (r"Timeline", r"时间线绑定", r"时间线"))
    tracking_parts = [p for p in (task_tracking_line, timeline_line) if p and not _is_placeholder(p)]
    tracking_combined = " ; ".join(tracking_parts).strip()

    if host_mode == "universal":
        if not tracking_combined:
            findings.append(
                _finding(
                    "MISSING_TASK_TRACKING",
                    "缺少任务追踪字段（'- 任务追踪:' 或 '- Timeline:'），须包含非空 task_id=<id> 或 tasks=<id>",
                )
            )
        else:
            task_val = (
                _extract_kv_token(tracking_combined, "task_id")
                or _extract_kv_token(tracking_combined, "tasks")
                or _extract_kv_token(tracking_combined, "timeline_tasks")
            )
            if not task_val or _is_placeholder(task_val):
                findings.append(
                    _finding(
                        "MISSING_TASK_TRACKING",
                        f"任务追踪字段缺少非空 task_id= 或 tasks=（当前: '{tracking_combined[:80]}'）",
                    )
                )
    else:
        # dsh 模式：要求同时含非空 tree= 与 tasks=/task_id=
        if not tracking_combined:
            findings.append(
                _finding(
                    "MISSING_TIMELINE_BINDING",
                    "DSH 模式下缺少 'Timeline' 或 '任务追踪' 绑定行（须同时包含非空 tree=<id> 与 tasks=/task_id=<id>）",
                )
            )
        else:
            tree_val = _extract_kv_token(tracking_combined, "tree")
            tasks_val = (
                _extract_kv_token(tracking_combined, "tasks")
                or _extract_kv_token(tracking_combined, "task_id")
                or _extract_kv_token(tracking_combined, "timeline_tasks")
            )
            if not tree_val or _is_placeholder(tree_val) or not tasks_val or _is_placeholder(tasks_val):
                findings.append(
                    _finding(
                        "MISSING_TIMELINE_BINDING",
                        f"DSH 模式下 Timeline 绑定不完整，须同时包含非空 tree= 与 tasks=/task_id=（当前: '{tracking_combined[:80]}'）",
                    )
                )

    # ③b 串行前置依赖（必填，允许显式写“无”或具体前置任务）
    serial_pred = _extract_section_or_field(text, (r"串行前置依赖",))
    if not serial_pred or _is_placeholder(serial_pred):
        findings.append(
            _finding(
                "MISSING_SERIAL_PREDECESSOR",
                "缺少非空的 '串行前置依赖' 声明（无前置依赖请显式写 '无'）",
            )
        )

    # ④ 允许写入 (write_scopes) 或 资源锁 (service_uris)
    w_scopes = _extract_section_or_field(
        text,
        (r"允许写入(?:\s*\(write_scopes\))?", r"write_scopes"),
    )
    s_uris = _extract_section_or_field(
        text,
        (r"资源锁(?:\s*\(service_uris\))?", r"service_uris"),
    )
    scope_val = w_scopes if (w_scopes is not None and w_scopes != "") else s_uris
    if scope_val is None or not scope_val.strip() or _is_placeholder(scope_val):
        findings.append(
            _finding(
                "MISSING_WRITE_SCOPES",
                "缺少 '允许写入 (write_scopes)' 或 '资源锁 (service_uris)'（只读任务须显式写 '[] (只读)'）",
            )
        )
    else:
        cleaned_scope = scope_val.strip()
        if VAGUE_SCOPE_RE.match(cleaned_scope):
            findings.append(_finding("VAGUE_WRITE_SCOPES", f"write_scopes 禁止空泛未声明: '{cleaned_scope}'"))
        elif re.search(r"(?:^|[/\\])\.\.(?:[/\\]|$)", cleaned_scope):
            findings.append(_finding("WRITE_SCOPE_TRAVERSAL", f"write_scopes 含非法 '..' 越界路径段: '{cleaned_scope}'"))
        elif ("只读" in cleaned_scope or "read-only" in cleaned_scope.lower()) and "[]" not in cleaned_scope:
            findings.append(
                _finding("READONLY_SCOPE_FORMAT_INVALID", "只读任务必须显式写明 '[] (只读)'")
            )
        elif cleaned_scope == "[]":
            findings.append(
                _finding("READONLY_SCOPE_MISSING_LABEL", "空写作用域 '[]' 须显式注明 '[] (只读)' 以防漏填误判")
            )

    # ⑤ 只读参照
    ro_refs = _extract_section_or_field(text, (r"只读参照", r"冻结契约与只读参照", r"冻结契约与上游输入"))
    if not ro_refs or _is_placeholder(ro_refs):
        findings.append(_finding("MISSING_READONLY_REFS", "缺少非空的 '只读参照' 清单"))

    # ⑥ 可复跑验收判据
    acceptance = _extract_section_or_field(
        text,
        (r"可复跑验收判据", r"客观验收与回执", r"可复跑验收命令", r"验收判据"),
    )
    if not acceptance or _is_placeholder(acceptance):
        findings.append(_finding("MISSING_ACCEPTANCE_CRITERIA", "缺少 '可复跑验收判据'"))
    elif VAGUE_ACCEPTANCE_ONLY_RE.match(acceptance.strip()) or not CONCRETE_ACCEPTANCE_RE.search(acceptance):
        findings.append(
            _finding(
                "VAGUE_ACCEPTANCE_CRITERIA",
                f"可复跑验收判据必须包含具体命令或客观检查项，禁止空话: '{acceptance[:60]}'",
            )
        )

    # ⑦ 回执闭环契约要求（须显式要求回带 delegation_ref 与 task_id/timeline_tasks/tasks）
    if not _check_mandate_receipt_contract(text):
        findings.append(
            _finding(
                "MISSING_RECEIPT_CONTRACT_IN_MANDATE",
                "Mandate 缺少回执闭环契约要求：须显式要求子代理在回执中回带 delegation_ref 与 task_id/timeline_tasks/tasks（或内嵌回执骨架）",
            )
        )

    # ⑧ 不可逆人门 (Human Gates)
    hgates = _extract_section_or_field(
        text,
        (r"不可逆人门(?:\s*\(Human\s*Gates?\))?", r"Human\s*Gates?", r"资源锁与工具人门"),
    )
    if not hgates or _is_placeholder(hgates):
        findings.append(_finding("MISSING_HUMAN_GATES", "缺少 '不可逆人门 (Human Gates)' 边界声明"))

    # ⑨ 归属四格留痕
    quad = _extract_attribution_quad(text)
    missing_code_map = {
        "actor": "MISSING_ACTOR",
        "on_behalf_of": "MISSING_ON_BEHALF_OF",
        "recorded_by": "MISSING_RECORDED_BY",
        "delegation_ref": "MISSING_DELEGATION_REF",
    }
    for qk, rcode in missing_code_map.items():
        qv = quad.get(qk, "")
        if not qv or _is_placeholder(qv):
            findings.append(_finding(rcode, f"归属四格留痕缺失或为空: '{qk}'"))

    actor_val = quad.get("actor", "")
    if caller == "bot" and actor_val.lower().startswith("human:"):
        findings.append(
            _finding(
                "FORGED_HUMAN_ACTOR",
                f"--caller bot 严禁伪造人类身份 actor='{actor_val}'（human:* 仅限真人直接操作）",
                {"caller": caller, "actor": actor_val},
            )
        )

    # ⑩ 拦截静态绝对零差异陷阱
    if ABSOLUTE_ZERO_DIFF_RE.search(text) and not SOURCE_LINKAGE_RULE_RE.search(text):
        findings.append(
            _finding(
                "ABSOLUTE_ZERO_DIFF_WITHOUT_SOURCE_RULE",
                "Mandate 包含静态“差异必须为 0 / 差异=0”禁改约束，但未写明权威源/主文档/联动/上报/例外口径规则",
            )
        )

    # ⑪ 全文零明文密钥
    findings.extend(_scan_secrets(text))
    return findings


def validate_receipt(text: str, *, tier: str = "standard") -> list[dict[str, Any]]:
    if tier not in RECEIPT_LINE_LIMITS:
        raise ValueError(f"不支持的回执档位: {tier}")
    max_lines = RECEIPT_LINE_LIMITS[tier]

    findings: list[dict[str, Any]] = []
    lines = text.splitlines()
    non_empty_lines = [ln for ln in lines if ln.strip()]

    # ① 非空总行数 <= 档位上限（standard=15, complex=25）
    if len(non_empty_lines) > max_lines:
        findings.append(
            _finding(
                "RECEIPT_TOO_LONG",
                f"回执非空行数 = {len(non_empty_lines)} > {max_lines} 行上限（tier={tier}）；请将长正文落盘并改传磁盘读指针",
                {"tier": tier, "non_empty_lines": len(non_empty_lines), "max_allowed": max_lines},
            )
        )

    # ② 允许 <=6 行短原文实证代码块；严禁 diff --git 或连续 >6 行代码块
    if re.search(r"(?:^diff --git\s|^@@\s+-\d+)", text, re.MULTILINE):
        findings.append(
            _finding(
                "INLINE_DUMP_FORBIDDEN",
                "回执内禁止直接粘贴 'diff --git' 补丁倾倒，请落盘后传文件路径读指针",
            )
        )
    else:
        in_fence = False
        fence_lines = 0
        max_fence_lines = 0
        for ln in lines:
            if ln.lstrip().startswith("```"):
                if not in_fence:
                    in_fence = True
                    fence_lines = 0
                else:
                    max_fence_lines = max(max_fence_lines, fence_lines)
                    in_fence = False
            elif in_fence:
                fence_lines += 1
        if in_fence:
            max_fence_lines = max(max_fence_lines, fence_lines)
        if max_fence_lines > MAX_INLINE_CODE_BLOCK_LINES:
            findings.append(
                _finding(
                    "INLINE_DUMP_FORBIDDEN",
                    f"回执内代码块长达 {max_fence_lines} 行（超过 {MAX_INLINE_CODE_BLOCK_LINES} 行上限），禁止源码/长日志内联倾倒",
                    {"code_block_lines": max_fence_lines, "max_allowed": MAX_INLINE_CODE_BLOCK_LINES},
                )
            )

    # ③ 强制闭环回带 delegation_ref 与 task_id / timeline_tasks / tasks
    deleg_val = _extract_kv_token(text, "delegation_ref")
    if not deleg_val or _is_placeholder(deleg_val):
        findings.append(
            _finding(
                "MISSING_RECEIPT_DELEGATION_REF",
                "回执缺少非空的 'delegation_ref=<id>' 归属回绑字段",
            )
        )

    tasks_val = (
        _extract_kv_token(text, "task_id")
        or _extract_kv_token(text, "timeline_tasks")
        or _extract_kv_token(text, "tasks")
    )
    if not tasks_val or _is_placeholder(tasks_val):
        findings.append(
            _finding(
                "MISSING_TASK_ID_REF",
                "回执缺少非空的 'task_id=<id>'、'timeline_tasks=<id>' 或 'tasks=<id>' 任务回绑字段",
            )
        )

    # ④ 核心要素校验
    status_raw = _extract_section_or_field(text, (r"状态", r"Status"))
    status_val = (status_raw or "").strip().upper()
    valid_statuses = ("DONE", "PARTIAL", "BLOCKED", "HANDBACK")
    if status_val not in valid_statuses:
        findings.append(
            _finding(
                "INVALID_RECEIPT_STATUS",
                f"回执 '状态' 必须为 {valid_statuses} 之一（当前: '{status_raw or ''}'）",
            )
        )

    rw_manifest = _extract_section_or_field(text, (r"实际读写清单", r"产物与读指针", r"读写清单"))
    if not rw_manifest or _is_placeholder(rw_manifest):
        findings.append(_finding("MISSING_RW_MANIFEST", "回执缺少 '实际读写清单'"))

    verif = _extract_section_or_field(text, (r"实跑验收", r"验收读数"))
    if not verif or _is_placeholder(verif):
        findings.append(_finding("MISSING_VERIFICATION", "回执缺少 '实跑验收'"))
        if status_val == "DONE":
            findings.append(_finding("UNVERIFIED_DONE", "状态为 DONE 时必须提供实跑 EXIT 退出码与时间/树锚点"))
    elif status_val == "DONE":
        has_exit = bool(EXIT_CODE_EVIDENCE_RE.search(verif))
        has_anchor = bool(TIME_OR_TREE_ANCHOR_RE.search(verif))
        if not (has_exit and has_anchor):
            findings.append(
                _finding(
                    "UNVERIFIED_DONE",
                    f"状态为 DONE 但 '实跑验收' 缺少 EXIT 码或时间/树锚点 (has_exit={has_exit}, has_anchor={has_anchor})",
                )
            )

    # ⑤ 写盘类 DONE 强制盘面实证（防口头假完成）
    is_readonly_rw = bool(rw_manifest and READONLY_RW_RE.search(rw_manifest))
    if status_val == "DONE" and rw_manifest and not is_readonly_rw:
        disk_proof = _extract_section_or_field(text, (r"盘面实证", r"落盘实证", r"盘面证据"))
        if not disk_proof or _is_placeholder(disk_proof):
            findings.append(
                _finding(
                    "MISSING_DISK_PROOF",
                    "写盘类任务状态为 DONE 时必须提供 '盘面实证'（grep 计数 / sha256 / 字节数 / 行号 L<n> / 改后原文摘录）",
                )
            )
        elif VAGUE_DISK_PROOF_ONLY_RE.match(disk_proof.strip()) or not CONCRETE_DISK_PROOF_RE.search(disk_proof):
            findings.append(
                _finding(
                    "MISSING_DISK_PROOF",
                    f"'盘面实证' 缺乏可核对客观证据（禁止仅写“已更新/已完成”空话）: '{disk_proof[:60]}'",
                )
            )

    unrun = _extract_section_or_field(
        text,
        (r"未跑项/判不到声明", r"未跑项与三态声明", r"未跑项声明", r"未跑项"),
    )
    if not unrun or _is_placeholder(unrun):
        findings.append(_finding("MISSING_UNRUN_DECLARATION", "回执缺少 '未跑项/判不到声明'"))

    pointer_or_q = _extract_section_or_field(
        text,
        (r"溢出读指针或阻塞单问", r"阻塞/人门提请", r"溢出读指针", r"阻塞单问", r"阻塞"),
    )
    if not pointer_or_q or _is_placeholder(pointer_or_q):
        findings.append(_finding("MISSING_POINTER_OR_BLOCKER", "回执缺少 '溢出读指针或阻塞单问'"))

    is_pass_raw = _extract_section_or_field(text, (r"IS_PASS",))
    is_pass_val = (is_pass_raw or "").strip().upper()
    if is_pass_val not in ("YES", "NO"):
        findings.append(
            _finding(
                "INVALID_IS_PASS",
                f"回执必须包含 'IS_PASS: YES' 或 'IS_PASS: NO'（当前: '{is_pass_raw or ''}'）",
            )
        )
    elif status_val in valid_statuses:
        if status_val == "DONE" and is_pass_val != "YES":
            findings.append(
                _finding(
                    "STATUS_IS_PASS_MISMATCH",
                    "状态为 DONE 但 IS_PASS 为 NO，状态与通过结论自相矛盾",
                )
            )
        elif status_val != "DONE" and is_pass_val == "YES":
            findings.append(
                _finding(
                    "STATUS_IS_PASS_MISMATCH",
                    f"状态为 {status_val}（未完成）但 IS_PASS 却标为 YES，禁止未完报喜",
                )
            )

    findings.extend(_scan_secrets(text))
    return findings


def validate_handback(text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    orig_ref = _extract_section_or_field(text, (r"原单/消息标识", r"原单标识", r"消息标识"))
    if not orig_ref or _is_placeholder(orig_ref):
        findings.append(_finding("MISSING_ORIGINAL_REF", "handback 退单缺少 '原单/消息标识'"))

    reason = _extract_section_or_field(text, (r"超界原因",))
    if not reason or _is_placeholder(reason):
        findings.append(_finding("MISSING_OUT_OF_SCOPE_REASON", "handback 退单缺少 '超界原因'"))

    touched = _extract_section_or_field(text, (r"已触碰写面声明",))
    if not touched or _is_placeholder(touched):
        findings.append(_finding("MISSING_TOUCHED_SURFACE", "handback 退单缺少 '已触碰写面声明'"))
    elif not SAFE_HANDBACK_SURFACE_RE.search(touched):
        findings.append(
            _finding(
                "UNSAFE_TOUCHED_SURFACE",
                "handback '已触碰写面声明' 必须明示零越界写入或已回滚快照",
            )
        )

    reroute = _extract_section_or_field(text, (r"重路由建议",))
    if not reroute or _is_placeholder(reroute):
        findings.append(_finding("MISSING_REROUTE_ADVICE", "handback 退单缺少 '重路由建议'"))

    findings.extend(_scan_secrets(text))
    return findings


def check_envelope(
    mode: str,
    text: str,
    *,
    caller: str = "lead",
    tier: str = "standard",
    host_mode: str = "universal",
    source: str = "<memory>",
) -> dict[str, Any]:
    if mode == "mandate":
        findings = validate_mandate(text, caller=caller, host_mode=host_mode)
    elif mode == "receipt":
        findings = validate_receipt(text, tier=tier)
    elif mode == "handback":
        findings = validate_handback(text)
    else:
        raise ValueError(f"不支持的模式: {mode}")

    codes = list(dict.fromkeys(f["rule_code"] for f in findings))
    return {
        "schema": SCHEMA_VERSION,
        "mode": mode,
        "host_mode": host_mode if mode == "mandate" else None,
        "caller": caller,
        "tier": tier if mode == "receipt" else None,
        "source": source,
        "ok": len(findings) == 0,
        "violation_count": len(findings),
        "rule_codes": codes,
        "findings": findings,
    }


COMPLIANT_MANDATE_UNIVERSAL_SAMPLE = """# Mandate 派活信封
- Mandate ID: M-20261212-U2
- 归属四格: actor=pm-agent-root | on_behalf_of=human:anyi | recorded_by=super-agent-pm | delegation_ref=camp-20261212/t2-scripts@v1
- 任务追踪: task_id=t2-scripts
- 串行前置依赖: 无
- 目标与交付物: 补齐 super-agent-pm 全部校验脚本并通过沙箱变异自证
- 允许写入 (write_scopes): [scripts/mandate_envelope_check.py, scripts/campaign_doc_check.py]
- 只读参照: [SKILL.md, references/manifest.yml]
- 不可逆人门 (Human Gates): 严禁跑任何 git 写命令、严禁修改 write_scopes 外文件或外发通知
- 可复跑验收判据: 运行 `python -B scripts/mandate_envelope_check.py --selftest` 期望 EXIT 0；回执须回带 delegation_ref 与 task_id 并附盘面实证。
"""

COMPLIANT_MANDATE_DSH_SAMPLE = """# Mandate 派活信封
- Mandate ID: M-20261212-D3
- 归属四格: actor=session-00000000-0000-0000-0000-000000000001 | on_behalf_of=human:anyi | recorded_by=super-agent-pm | delegation_ref=tree-4d2f6f7dabf202ca/t2-scripts@v1
- Timeline: tree=tree-4d2f6f7dabf202ca; tasks=t2-scripts
- 串行前置依赖: 无
- 目标与交付物: 在 DSH 宿主升级 super-agent-pm 配套脚本并通过全部沙箱变异自证
- 允许写入 (write_scopes): [scripts/mandate_envelope_check.py, scripts/dsh_pm_probe.py]
- 只读参照: [SKILL.md, references/adapters/dsh.md]
- 不可逆人门 (Human Gates): 严禁跑任何 git 写命令、严禁修改 write_scopes 外文件或外发通知
- 可复跑验收判据: 运行 `python -B scripts/scope_guard.py --selftest` 等命令期望 EXIT 0；回执须回带 delegation_ref 与 timeline_tasks 并附盘面实证。
"""

COMPLIANT_RECEIPT_STANDARD_SAMPLE = """## 执行回执 (t2-scripts)
- 状态: DONE
- 归属回绑: delegation_ref=tree-4d2f6f7dabf202ca/t2-scripts@v1 | task_id=t2-scripts | actor=worker-01
- 实际读写清单: 写 [scripts/scope_guard.py (35066 B)]；读 [SKILL.md]
- 实跑验收: `python -B scripts/scope_guard.py --selftest` -> EXIT 0 (2026-12-12T23:30:00+08:00, branch=feature/demo)
- 盘面实证: scope_guard.py 35066B L1-L933, grep 命中 2/2 对照 + 7/7 变异
```python
def detect_scope_conflict(a, b):
    return "SCOPE_EXACT_CONFLICT"
```
- 未跑项与三态声明: 活进程 GUI 下拉框热重载态标为 UNKNOWN
- 溢出读指针或阻塞单问: 无阻塞；详情见 scripts/scope_guard.py
- IS_PASS: YES
"""

COMPLIANT_RECEIPT_COMPLEX_SAMPLE = """## 执行回执 (t2-scripts-complex)
- 状态: DONE
- 归属回绑: delegation_ref=tree-4d2f6f7dabf202ca/t2-scripts@v1 | timeline_tasks=t2-scripts | actor=worker-01
- 实际读写清单: 写 [scripts/scope_guard.py, scripts/mandate_envelope_check.py, scripts/campaign_doc_check.py, scripts/dsh_pm_probe.py, scripts/ledger_check.py]；读 [SKILL.md, references/manifest.yml]
- 实跑验收: 五脚本 `--selftest`/`--help` 全部 EXIT 0 (2026-12-12T23:35:00+08:00, branch=feature/demo)
- 盘面实证:
  - scope_guard.py: 35066 B, L1-L933, 2/2 对照 + 7/7 变异 EXIT 0
  - mandate_envelope_check.py: 23000 B, L1-L720, 双模对照 + 19/19 变异 EXIT 0
  - campaign_doc_check.py: 17000 B, L1-L550, 1/1 对照 + 9/9 变异 EXIT 0
  - dsh_pm_probe.py: 50000 B, L1-L1550, 1/1 对照 + 14/14 变异 EXIT 0
  - ledger_check.py: 19000 B, 无损收编, `--help` EXIT 0
  - 字节校验: 5 个脚本均无 UTF-8 BOM、纯 LF 行尾
  - 双模适配: mandate 支持 universal 与 dsh 双宿主模式
  - 回执双档: standard<=15 行、complex<=25 行
  - 盘面实证规则: 拦截口头假完成 MISSING_DISK_PROOF
  - 闭环回绑: 兼容 task_id / timeline_tasks / tasks
  - 静态陷阱规则: 拦截无权威源联动说明的差异=0 约束
- 未跑项与三态声明: 活进程 GUI 预设下拉框热重载态标为 UNKNOWN
- 溢出读指针或阻塞单问: 无阻塞
- IS_PASS: YES
"""

COMPLIANT_HANDBACK_SAMPLE = """## 超界退单信封 (HANDBACK)
- 原单/消息标识: M-20261212-RO-01 (tree-4d2f6f7dabf202ca/r1@v1)
- 超界原因: 只读排查发现需修改目标配置才能修复，超出只读轻档授权边界
- 已触碰写面声明: 零越界写入（0 文件修改，工作树与派单前完全一致）
- 重路由建议: 请 PM 升档至中档写任务并重新签发包含目标路径 write_scopes 的 v2 Mandate
"""


def _extract_skill_md_templates(skill_md_text: str) -> dict[str, str]:
    """从 SKILL.md 提取 Mandate、Receipt、HANDBACK 三个 Markdown 代码块模板。"""
    templates: dict[str, str] = {}
    fence_re = re.compile(r"^```(?:markdown|md)?[ \t]*\n(.*?)\n^```[ \t]*$", re.MULTILINE | re.DOTALL)
    for m in fence_re.finditer(skill_md_text):
        block = m.group(1).strip()
        if "Mandate 委派信封模板" in block or re.search(r"^##\s+\[?Mandate\b", block, re.MULTILINE):
            templates["mandate"] = block + "\n"
        elif "读指针紧凑回执" in block or "紧凑回执" in block:
            templates["receipt"] = block + "\n"
        elif "HANDBACK" in block and "退单信封" in block:
            templates["handback"] = block + "\n"
    return templates


def _fill_template_placeholders(template_text: str, *, readonly_scope: bool = False) -> str:
    """仅替换模板占位符（<...> 与无尖括号枚举选项）为合法示例值，不触碰任何字段名或行结构。"""

    def _repl(match: re.Match[str]) -> str:
        tok = match.group(1).strip()
        if "DONE" in tok and "PARTIAL" in tok:
            return "DONE"
        if "YES" in tok and "NO" in tok:
            return "YES"
        if "退出码" in tok:
            return "0"
        if "ISO" in tok or "时间戳" in tok:
            return "2026-12-12T23:30:00+08:00, branch=feature/demo"
        if "验收命令" in tok:
            return "python -B scripts/mandate_envelope_check.py --selftest"
        if "[]" in tok and "只读" in tok:
            return "[] (只读)" if readonly_scope else "scripts/target_module.py"
        if "零越界" in tok or "已回滚" in tok:
            return "零越界写入（0 文件修改）"
        if "MND-" in tok or "Mandate ID" in tok:
            return "M-20261212-01"
        if "日期" in tok or "批次" in tok:
            return "20261212"
        if tok == "序号":
            return "01"
        if "盘面实证" in tok or "grep" in tok.lower() or "sha256" in tok.lower() or "行号" in tok or "原文" in tok:
            return "scripts/target_module.py 1024B L1-L40, grep 命中 3/3"
        if tok in ("pm_session_id", "pm_agent_or_session_id"):
            return "session-pm-root"
        if tok == "human_owner":
            return "human:anyi"
        if tok in ("worker_session_id", "worker_id"):
            return "session-worker-01"
        if tok in ("tree_id", "campaign_or_tree_id"):
            return "tree-demo"
        if tok in ("task_id", "task_ids", "timeline_tasks"):
            return "task-01"
        if tok == "原值":
            return "tree-demo/task-01@v1"
        if "路径" in tok or "字节" in tok:
            return "scripts/target_module.py (1024 B)"
        return "示例合规内容"

    # 先处理 [<...只读...>] 外层带方括号的只读/写路径占位形态
    if readonly_scope:
        filled = re.sub(r"\[<[^>\n]*\[\]\s*\(只读\)[^>\n]*>\]", "[] (只读)", template_text)
    else:
        filled = re.sub(r"\[<[^>\n]*\[\]\s*\(只读\)[^>\n]*>\]", "[scripts/target_module.py]", template_text)

    filled = re.sub(r"<无\s*\|\s*[^>\n]*<[^>\n]+>[^>\n]*>", "无", filled)
    filled = re.sub(r"<([^>\n]+)>", _repl, filled)
    # 兼容无尖括号的枚举占位（如 `- 状态: DONE | PARTIAL | BLOCKED | HANDBACK` 与 `- IS_PASS: YES | NO`）
    filled = re.sub(
        r"(?m)^(\s*[-*+]\s*状态\s*[:：]\s*)DONE\s*\|\s*PARTIAL\s*\|\s*BLOCKED\s*\|\s*HANDBACK\s*$",
        r"\1DONE",
        filled,
    )
    filled = re.sub(
        r"(?m)^(\s*[-*+]\s*IS_PASS\s*[:：]\s*)YES\s*\|\s*NO\s*$",
        r"\1YES",
        filled,
    )
    return filled


def run_selftest(*, as_json: bool = False, skip_live_skill: bool = False) -> int:
    cases: list[dict[str, Any]] = []
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="mandate_envelope_selftest_") as tmp:
        tmp_dir = Path(tmp)

        def _run_file_case(
            name: str,
            mode: str,
            content: str,
            *,
            caller: str = "lead",
            tier: str = "standard",
            host_mode: str = "universal",
            expect_ok: bool = False,
            expected_code: str | None = None,
        ) -> None:
            fpath = tmp_dir / f"{name}.md"
            with open(fpath, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
            res = check_envelope(
                mode,
                fpath.read_text(encoding="utf-8"),
                caller=caller,
                tier=tier,
                host_mode=host_mode,
                source=str(fpath),
            )
            if expect_ok:
                passed = res["ok"] is True and res["violation_count"] == 0
                if not passed:
                    failures.append(f"对照组 {name} 失败: codes={res['rule_codes']}")
            else:
                assert expected_code is not None
                passed = (not res["ok"]) and (expected_code in res["rule_codes"])
                if not passed:
                    failures.append(
                        f"变异组 {name} 未命中期望规则 {expected_code}: actual={res['rule_codes']}"
                    )
            cases.append(
                {
                    "case": name,
                    "mode": mode,
                    "host_mode": host_mode if mode == "mandate" else None,
                    "caller": caller,
                    "tier": tier if mode == "receipt" else None,
                    "expected": "OK (EXIT 0)" if expect_ok else expected_code,
                    "actual_codes": res["rule_codes"],
                    "passed": passed,
                }
            )

        # 合规对照组：universal + dsh 双模 mandate + standard/complex 回执 + handback + SKILL.md 实况模板双模校验
        _run_file_case(
            "C1a_compliant_mandate_universal",
            "mandate",
            COMPLIANT_MANDATE_UNIVERSAL_SAMPLE,
            host_mode="universal",
            expect_ok=True,
        )
        _run_file_case(
            "C1b_compliant_mandate_dsh",
            "mandate",
            COMPLIANT_MANDATE_DSH_SAMPLE,
            host_mode="dsh",
            expect_ok=True,
        )
        _run_file_case(
            "C2a_compliant_receipt_standard",
            "receipt",
            COMPLIANT_RECEIPT_STANDARD_SAMPLE,
            tier="standard",
            expect_ok=True,
        )
        assert len([ln for ln in COMPLIANT_RECEIPT_COMPLEX_SAMPLE.splitlines() if ln.strip()]) == 20
        _run_file_case(
            "C2b_compliant_receipt_complex_20lines",
            "receipt",
            COMPLIANT_RECEIPT_COMPLEX_SAMPLE,
            tier="complex",
            expect_ok=True,
        )
        _run_file_case("C3_compliant_handback", "handback", COMPLIANT_HANDBACK_SAMPLE, expect_ok=True)

        if not skip_live_skill:
            skill_md_path = Path(__file__).resolve().parent.parent / "SKILL.md"
            c4_codes: list[str] = []
            if not skill_md_path.is_file():
                c4_codes.append("SKILL_MD_NOT_FOUND")
            else:
                tpl_map = _extract_skill_md_templates(skill_md_path.read_text(encoding="utf-8"))
                for req_mode in ("mandate", "receipt", "handback"):
                    if req_mode not in tpl_map:
                        c4_codes.append(f"MISSING_TEMPLATE_{req_mode.upper()}")
                if not c4_codes:
                    checks_to_run = (
                        ("mandate", "universal", _fill_template_placeholders(tpl_map["mandate"], readonly_scope=False)),
                        ("mandate", "universal", _fill_template_placeholders(tpl_map["mandate"], readonly_scope=True)),
                        ("mandate", "dsh", _fill_template_placeholders(tpl_map["mandate"], readonly_scope=False)),
                        ("mandate", "dsh", _fill_template_placeholders(tpl_map["mandate"], readonly_scope=True)),
                        ("receipt", "universal", _fill_template_placeholders(tpl_map["receipt"])),
                        ("handback", "universal", _fill_template_placeholders(tpl_map["handback"])),
                    )
                    for sub_idx, (t_mode, t_host, filled_txt) in enumerate(checks_to_run, start=1):
                        t_file = tmp_dir / f"C4_live_tpl_{sub_idx}_{t_mode}_{t_host}.md"
                        with open(t_file, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(filled_txt)
                        t_res = check_envelope(
                            t_mode,
                            t_file.read_text(encoding="utf-8"),
                            caller="lead",
                            tier="standard",
                            host_mode=t_host,
                            source=f"{skill_md_path}#{t_mode}({t_host})",
                        )
                        if not t_res["ok"]:
                            c4_codes.extend(f"{t_mode}[{t_host}]:{rc}" for rc in t_res["rule_codes"])
            c4_passed = len(c4_codes) == 0
            if not c4_passed:
                failures.append(f"对照组 C4_live_skill_md_templates 失败: codes={c4_codes}")
            cases.append(
                {
                    "case": "C4_live_skill_md_templates",
                    "mode": "mandate(universal+dsh)+receipt+handback",
                    "host_mode": "universal+dsh",
                    "caller": "lead",
                    "tier": "standard",
                    "expected": "OK (EXIT 0)",
                    "actual_codes": c4_codes,
                    "passed": c4_passed,
                }
            )

        # 单点坏输入变异组（保留全部原有 15 项［17 子用例］ + 新增 M16 与 M17 = 19 用例）
        # M1: bot 伪造 actor: human:anyi
        m1 = COMPLIANT_MANDATE_UNIVERSAL_SAMPLE.replace("actor=pm-agent-root", "actor=human:anyi", 1)
        _run_file_case("M1_bot_forged_human_actor", "mandate", m1, caller="bot", expected_code="FORGED_HUMAN_ACTOR")

        # M2: Mandate 缺 delegation_ref
        m2 = re.sub(r"\|\s*delegation_ref=[^\n]+", "", COMPLIANT_MANDATE_UNIVERSAL_SAMPLE, count=1)
        _run_file_case("M2_missing_delegation_ref", "mandate", m2, expected_code="MISSING_DELEGATION_REF")

        # M3: 20 行复杂回执在 --tier standard 必红（对照 C2b 在 --tier complex 必绿！）
        _run_file_case(
            "M3_receipt_20_lines_standard_overflow",
            "receipt",
            COMPLIANT_RECEIPT_COMPLEX_SAMPLE,
            tier="standard",
            expected_code="RECEIPT_TOO_LONG",
        )

        # M4: 回执贴 diff --git 源码块
        m4 = (
            COMPLIANT_RECEIPT_STANDARD_SAMPLE.rstrip("\n")
            + "\ndiff --git a/foo.py b/foo.py\n--- a/foo.py\n+++ b/foo.py\n"
        )
        _run_file_case("M4_receipt_inline_git_diff", "receipt", m4, expected_code="INLINE_DUMP_FORBIDDEN")

        # M4b: 回执内联代码块 7 行超 6 行上限
        m4b = COMPLIANT_RECEIPT_STANDARD_SAMPLE.replace(
            'def detect_scope_conflict(a, b):\n    return "SCOPE_EXACT_CONFLICT"',
            "\n".join(f"line_{i} = {i}" for i in range(1, 8)),
            1,
        )
        _run_file_case(
            "M4b_receipt_7_line_codeblock_overflow",
            "receipt",
            m4b,
            tier="complex",
            expected_code="INLINE_DUMP_FORBIDDEN",
        )

        # M5: 状态 DONE 但无 EXIT 读数
        m5 = COMPLIANT_RECEIPT_STANDARD_SAMPLE.replace(
            "`python -B scripts/scope_guard.py --selftest` -> EXIT 0 (2026-12-12T23:30:00+08:00, branch=feature/demo)",
            "已在本地全部自测通过，功能一切正常 (2026-12-12T23:30:00+08:00)",
            1,
        )
        _run_file_case("M5_done_without_exit_code", "receipt", m5, expected_code="UNVERIFIED_DONE")

        # M6: DONE 却标 IS_PASS: NO
        m6 = COMPLIANT_RECEIPT_STANDARD_SAMPLE.replace("- IS_PASS: YES", "- IS_PASS: NO", 1)
        _run_file_case("M6_done_with_is_pass_no", "receipt", m6, expected_code="STATUS_IS_PASS_MISMATCH")

        # M7: Mandate 塞入伪造 Bearer eyJ... 令牌
        fake_jwt = "Bearer " + "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" + ".eyJzdWIiOiJ0ZXN0In0.sig"
        m7 = COMPLIANT_MANDATE_UNIVERSAL_SAMPLE.rstrip("\n") + f"\n- 调试头: Authorization: {fake_jwt}\n"
        _run_file_case("M7_mandate_plaintext_bearer_jwt", "mandate", m7, expected_code="PLAINTEXT_SECRET_DETECTED")

        # M8: 回执缺 delegation_ref
        m8 = COMPLIANT_RECEIPT_STANDARD_SAMPLE.replace(
            "delegation_ref=tree-4d2f6f7dabf202ca/t2-scripts@v1 | ",
            "",
            1,
        )
        _run_file_case(
            "M8_receipt_missing_delegation_ref",
            "receipt",
            m8,
            expected_code="MISSING_RECEIPT_DELEGATION_REF",
        )

        # M9: 回执缺 task_id / timeline_tasks / tasks
        m9 = COMPLIANT_RECEIPT_STANDARD_SAMPLE.replace("task_id=t2-scripts | ", "", 1)
        _run_file_case(
            "M9_receipt_missing_task_id_ref",
            "receipt",
            m9,
            expected_code="MISSING_TASK_ID_REF",
        )

        # M10: 写盘类 DONE 缺盘面实证（或仅空话“已更新”）
        m10 = re.sub(r"- 盘面实证:.*?```\n", "", COMPLIANT_RECEIPT_STANDARD_SAMPLE, flags=re.DOTALL)
        _run_file_case(
            "M10_write_done_missing_disk_proof",
            "receipt",
            m10,
            expected_code="MISSING_DISK_PROOF",
        )

        m10b = re.sub(
            r"- 盘面实证:.*?```\n",
            "- 盘面实证: 已更新完成。\n",
            COMPLIANT_RECEIPT_STANDARD_SAMPLE,
            flags=re.DOTALL,
        )
        _run_file_case(
            "M10b_write_done_vague_disk_proof",
            "receipt",
            m10b,
            expected_code="MISSING_DISK_PROOF",
        )

        # M11: complex 档 26 行超 25 行上限
        extra_6 = "\n".join(f"- 溢出补充行 {i}: 冗余过程说明" for i in range(1, 7))
        m11 = COMPLIANT_RECEIPT_COMPLEX_SAMPLE.rstrip("\n") + "\n" + extra_6 + "\n"
        assert len([ln for ln in m11.splitlines() if ln.strip()]) == 26
        _run_file_case(
            "M11_complex_tier_26_lines_overflow",
            "receipt",
            m11,
            tier="complex",
            expected_code="RECEIPT_TOO_LONG",
        )

        # M12: DSH 模式下 Mandate 缺 Timeline 绑定行
        m12 = "\n".join(ln for ln in COMPLIANT_MANDATE_DSH_SAMPLE.splitlines() if "Timeline:" not in ln) + "\n"
        _run_file_case(
            "M12_mandate_missing_timeline_binding",
            "mandate",
            m12,
            host_mode="dsh",
            expected_code="MISSING_TIMELINE_BINDING",
        )

        # M13: Mandate 缺回执闭环契约要求
        m13 = COMPLIANT_MANDATE_UNIVERSAL_SAMPLE.replace(
            "回执须回带 delegation_ref 与 task_id 并附盘面实证。",
            "完成后回报即可。",
            1,
        )
        _run_file_case(
            "M13_mandate_missing_receipt_contract",
            "mandate",
            m13,
            expected_code="MISSING_RECEIPT_CONTRACT_IN_MANDATE",
        )

        # M14: Mandate 静态绝对零差异陷阱（无权威源/联动/上报口径）
        m14 = COMPLIANT_MANDATE_UNIVERSAL_SAMPLE.rstrip("\n") + "\n- 额外约束: 两个文件差异必须为 0。\n"
        _run_file_case(
            "M14_mandate_absolute_zero_diff_trap",
            "mandate",
            m14,
            expected_code="ABSOLUTE_ZERO_DIFF_WITHOUT_SOURCE_RULE",
        )

        # M15: Mandate 缺串行前置依赖
        m15 = "\n".join(ln for ln in COMPLIANT_MANDATE_UNIVERSAL_SAMPLE.splitlines() if "串行前置依赖:" not in ln) + "\n"
        _run_file_case(
            "M15_mandate_missing_serial_predecessor",
            "mandate",
            m15,
            expected_code="MISSING_SERIAL_PREDECESSOR",
        )

        # M16: universal 模式下 Mandate 缺任务追踪字段
        m16 = "\n".join(ln for ln in COMPLIANT_MANDATE_UNIVERSAL_SAMPLE.splitlines() if "任务追踪:" not in ln) + "\n"
        _run_file_case(
            "M16_universal_mandate_missing_task_tracking",
            "mandate",
            m16,
            host_mode="universal",
            expected_code="MISSING_TASK_TRACKING",
        )

        # M17: dsh 模式下仅含 task_id 但缺 tree=（同一样本在 universal 下 C1a 绿、在 dsh 下必红）
        _run_file_case(
            "M17_dsh_mode_missing_tree",
            "mandate",
            COMPLIANT_MANDATE_UNIVERSAL_SAMPLE,
            host_mode="dsh",
            expected_code="MISSING_TIMELINE_BINDING",
        )

    controls = [c for c in cases if c["case"].startswith("C")]
    mutations = [c for c in cases if not c["case"].startswith("C")]
    ctrl_ok = all(c["passed"] for c in controls)
    mut_passed = sum(1 for m in mutations if m["passed"])
    all_ok = len(failures) == 0

    payload = {
        "selftest": "mandate_envelope_check",
        "ok": all_ok,
        "skip_live_skill": skip_live_skill,
        "controls_passed": sum(1 for c in controls if c["passed"]),
        "controls_total": len(controls),
        "mutations_passed": mut_passed,
        "mutations_total": len(mutations),
        "cases": cases,
        "failures": failures,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        verdict = "PASS" if (all_ok and ctrl_ok) else "FAIL"
        live_tag = "已跳过SKILL.md实检" if skip_live_skill else "含SKILL.md双模实况模板"
        print(
            f"[mandate_envelope_check --selftest] {verdict} | "
            f"对照组({live_tag}): {payload['controls_passed']}/{payload['controls_total']} 绿 | "
            f"单点变异组: {mut_passed}/{len(mutations)} 必红命中"
        )
        for c in cases:
            tag = "OK" if c["passed"] else "ERR"
            extras = []
            if c.get("host_mode"):
                extras.append(f"host={c['host_mode']}")
            if c.get("tier"):
                extras.append(f"tier={c['tier']}")
            extra_s = f",{','.join(extras)}" if extras else ""
            print(f"  [{tag}] {c['case']} ({c['mode']}{extra_s}): expected={c['expected']} -> actual={c['actual_codes']}")
        if failures:
            for msg in failures:
                print(f"  FAILURE: {msg}", file=sys.stderr)
    return 0 if all_ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mandate_envelope_check.py",
        description="Mandate 派活信封、四格留痕与双档读指针回执校验器（支持 universal|dsh 双模）",
    )
    parser.add_argument(
        "--mode",
        choices=MODES,
        default="mandate",
        help="校验模式: mandate | receipt | handback（默认 mandate）",
    )
    parser.add_argument(
        "--host-mode",
        choices=HOST_MODES,
        default="universal",
        help="mandate 宿主模式: universal（默认，校验任务追踪 task_id/tasks）| dsh（强校验 tree= 与 tasks=/task_id=）",
    )
    parser.add_argument("--file", default=None, help="待校验的 UTF-8 文本文件路径")
    parser.add_argument("--stdin", action="store_true", help="从标准输入读取待校验文本")
    parser.add_argument(
        "--caller",
        choices=CALLERS,
        default="lead",
        help="调用主体类别: lead | bot（默认 lead；bot 伪造 human:* 直接判红）",
    )
    parser.add_argument(
        "--tier",
        choices=RECEIPT_TIERS,
        default="standard",
        help="回执模式行数上限档位: standard (<=15行，默认) | complex (<=25行)",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出 JSON 格式结果")
    parser.add_argument("--selftest", action="store_true", help="运行沙箱双模对照组 + 19 组单点变异自证")
    parser.add_argument(
        "--skip-live-skill",
        action="store_true",
        help="仅在 --selftest 时允许跳过相邻 ../SKILL.md 实况模板校验（默认不跳过）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        return 0 if code == 0 else 2

    if args.selftest:
        return run_selftest(as_json=args.as_json, skip_live_skill=args.skip_live_skill)

    if args.file and args.stdin:
        print("用法错误: --file 与 --stdin 互斥，请只传其一", file=sys.stderr)
        return 2
    if not args.file and not args.stdin:
        print("用法错误: 请指定 --file <path>、--stdin 或 --selftest", file=sys.stderr)
        return 2

    if args.stdin:
        raw_stdin = sys.stdin.buffer.read()
        try:
            content = raw_stdin.decode("utf-8")
        except UnicodeDecodeError:
            content = raw_stdin.decode("gb18030", errors="replace")
        source = "<stdin>"
    else:
        fpath = Path(args.file)
        if not fpath.is_file():
            print(f"用法错误: 文件不存在 {fpath}", file=sys.stderr)
            return 2
        try:
            content = fpath.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"用法错误: 无法读取文件 {fpath}: {exc}", file=sys.stderr)
            return 2
        source = str(fpath)

    report = check_envelope(
        args.mode,
        content,
        caller=args.caller,
        tier=args.tier,
        host_mode=args.host_mode,
        source=source,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "RED"
        host_str = f" host_mode={report['host_mode']}" if report.get("host_mode") else ""
        tier_str = f" tier={report['tier']}" if report.get("tier") else ""
        print(
            f"[mandate_envelope_check] {status} | mode={report['mode']}{host_str} caller={report['caller']}{tier_str} "
            f"violations={report['violation_count']}"
        )
        for item in report["findings"]:
            print(f"  [RED] {item['rule_code']}: {item['message']}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
