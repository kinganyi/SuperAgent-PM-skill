#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""战役唯一总台账、SESSION_STATE.md 抗压缩快照与防 F-31 文档增殖校验器（campaign_doc_check.py）。

核心校验域（super-agent-pm 跨宿主通用版）：
  --state      核验 SESSION_STATE.md 严格具备五段 H2 标题（① 当前聚焦 / ② 进行中|半成品 /
               ③ 待用户决策 / ④ 下一步 / ⑤ 环境指针）、顶部含 as-of 时间戳、段落非空、
               第②段显式包含后台待收任务声明（pending_jobs / 后台待收 / 后台任务 / 未收后台 / 无未收）、
               零明文凭证、零诱导换会话/交棒违禁词。
  --ledger     核验战役唯一总台账顶部含树/时刻锚点（as-of 或 时刻）、正文兼容三态/四态标记
               （已验/已验通过、跳过/不做、判不到、可选进行中）、至少含一条带原文出处锚点
               （路径/行号/命令 EXIT/rev）的验收读数、无空头全绿、零明文凭证。
  --live-docs  防 F-31 文档增殖：活区 .md 总数 <= --max-docs（默认 12，忽略 archive/历史版本 归档子目录），
               拦截增殖后缀（-v2 / _final / -最终版 / -副本 / _backup / -复核2 / -20261209），
               并字节级扫描：SKILL.md 禁 BOM、.ps1 必含 UTF-8 BOM (EF BB BF)、.cmd 必为 CRLF。

退出码语义：
  0 = ok / pass（全部检查项全绿；或 --selftest 1 对照组全绿且 9 组单点变异全部精确变红）
  1 = red / violation（存在至少 1 项红灯违规；或 --selftest 断言失败）
  2 = usage_error（命令行参数错误或指定路径不存在）
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any


SCHEMA_VERSION = "super-agent-pm/campaign-doc-check@2"

ARCHIVE_DIR_NAMES = frozenset({"archive", "archives", "历史版本", "归档", ".git", "node_modules"})
PROLIFERATION_WHITELIST = frozenset({"credential_v1.1.md", "凭证管理_v1.1.md"})

PROLIFERATION_SUFFIX_RE = re.compile(
    r"[-_](?:v\d+(?:\.\d+)*|final\d*|最终版|副本|backup|bak|复核\d*|\d{8})\.md$",
    re.IGNORECASE,
)

TOP_ASOF_RE = re.compile(
    r"(?:as[-_\s]?of|时刻|读数时刻|更新时刻|快照时刻)[^\n\d]{0,24}\d{4}-\d{2}-\d{2}",
    re.IGNORECASE,
)

TREE_ANCHOR_RE = re.compile(
    r"(?:as[-_\s]?of|时刻|tree|branch|分支|commit|工作树|HEAD)\s*[:：=]?\s*\S+",
    re.IGNORECASE,
)

STATE_SECTIONS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("S1_FOCUS", "① 当前聚焦", re.compile(r"(?:①.*当前聚焦|当前聚焦)")),
    ("S2_IN_PROGRESS", "② 进行中/半成品", re.compile(r"(?:②.*(?:进行中|半成品)|进行中|半成品)")),
    ("S3_USER_DECISION", "③ 待用户决策", re.compile(r"(?:③.*待用户决策|待用户决策)")),
    ("S4_NEXT_STEPS", "④ 下一步动作", re.compile(r"(?:④.*下一步|下一步)")),
    ("S5_ENV_POINTERS", "⑤ 环境指针", re.compile(r"(?:⑤.*环境指针|环境指针)")),
)

PENDING_JOBS_RE = re.compile(
    r"(?:pending_jobs|后台待收|后台任务|未收后台|无未收)",
    re.IGNORECASE,
)

FORBIDDEN_HANDOFF_RE = re.compile(
    r"(?:"
    r"建议(?:您|用户)?(?:开|开启|新建|换|另开)(?:一个)?新会话"
    r"|请(?:开|开启|新建|切换)(?:一个)?新会话(?:继续|交棒)?"
    r"|(?:新建|开启|另开|切换)会话(?:来)?交棒"
    r"|建议换(?:个|一个)?(?:新)?(?:会话|窗口)(?:继续|交棒)?"
    r"|上下文将满.*?(?:开新会话|换会话|新建会话)"
    r")"
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("BEARER_JWT", re.compile(r"\bBearer\s+eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]{4,})+")),
    ("API_KEY_SK", re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b")),
    ("GITHUB_PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("PRIVATE_KEY_PEM", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("HEX32_SECRET", re.compile(r"(?<![0-9a-fA-F-])[0-9a-fA-F]{32,}(?![0-9a-fA-F-])")),
)

# 排除仅含 ISO 时间戳的情况，要求真正的命令/退出码/文件路径/行号/rev 锚点
EVIDENCE_SUPPORT_RE = re.compile(
    r"(`[^`]+`|\bEXIT\s*[:=]?\s*\d+\b|\bexit\s*=\s*\d+\b|退出码\s*[:=]?\s*\d+"
    r"|\brev\s+[A-Za-z0-9._-]+\b|\brev\d+\b"
    r"|[A-Za-z]:[\\/]\S+|\.[A-Za-z0-9]{1,8}:\d+\b|\bL\d+(?:-L?\d+)?\b"
    r"|\b[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8}\b)",
    re.IGNORECASE,
)

LEDGER_EVIDENCE_ANCHOR_RE = re.compile(
    r"(?:\bEXIT\s*[:=]?\s*\d+\b|\bexit\s*=\s*\d+\b|退出码\s*[:=]?\s*\d+"
    r"|\brev\s+[A-Za-z0-9._-]+\b|\brev\d+\b"
    r"|[A-Za-z]:[\\/]\S+|\.[A-Za-z0-9]{1,8}:\d+\b|\bL\d+(?:-L?\d+)?\b"
    r"|\b[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8}\b"
    r"|`[^`\n]*\.(?:py|ts|tsx|js|mjs|cjs|md|yml|yaml|json|ps1|cmd|sh)`)",
    re.IGNORECASE,
)


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _finding(rule_code: str, path: str, message: str) -> dict[str, Any]:
    return {
        "level": "red",
        "rule_code": rule_code,
        "path": path,
        "message": message,
    }


def _scan_secrets(text: str, path_str: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # 豁免显式 sha256 摘要，避免合法校验和误报 HEX32_SECRET
    scrubbed = re.sub(r"\bsha256\s*[:=]\s*[0-9a-fA-F]{32,64}\b", "sha256=<digest>", text, flags=re.IGNORECASE)
    for kind, pat in SECRET_PATTERNS:
        if pat.search(scrubbed):
            out.append(
                _finding(
                    "PLAINTEXT_SECRET_DETECTED",
                    path_str,
                    f"文档包含疑似明文凭证特征 ({kind})，违反凭证红线",
                )
            )
    return out


def check_session_state_file(state_path: Path) -> list[dict[str, Any]]:
    p_str = str(state_path)
    findings: list[dict[str, Any]] = []
    raw = state_path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        findings.append(_finding("STATE_UTF8_BOM_FORBIDDEN", p_str, "SESSION_STATE.md 禁止带 UTF-8 BOM"))

    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()

    # 1. 顶部含 as-of 时间戳（前 20 行内）
    top_chunk = "\n".join(lines[:20])
    if not TOP_ASOF_RE.search(top_chunk):
        findings.append(
            _finding(
                "STATE_MISSING_AS_OF",
                p_str,
                "SESSION_STATE.md 顶部（前 20 行）缺少 'as-of: YYYY-MM-DD...' 时间戳锚点",
            )
        )

    # 2. 解析全部 H2 段落
    h2_re = re.compile(r"^##\s+(.+?)\s*$")
    h2_blocks: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_body: list[str] = []

    for ln in lines:
        m = h2_re.match(ln)
        if m:
            if current_title is not None:
                h2_blocks.append((current_title, current_body))
            current_title = m.group(1).strip()
            current_body = []
        elif current_title is not None:
            current_body.append(ln)
    if current_title is not None:
        h2_blocks.append((current_title, current_body))

    matched_indices: list[int] = []
    sec2_body_text = ""
    sec2_found = False
    for sec_id, label, sec_re in STATE_SECTIONS:
        hit_idx = -1
        for idx, (title, _body) in enumerate(h2_blocks):
            if sec_re.search(title):
                hit_idx = idx
                break
        if hit_idx == -1:
            findings.append(
                _finding(
                    "STATE_SECTION_MISSING",
                    p_str,
                    f"SESSION_STATE.md 缺少必需的五段式 H2 章节: '{label}' ({sec_id})",
                )
            )
        else:
            matched_indices.append(hit_idx)
            non_empty_body = [
                b.strip()
                for b in h2_blocks[hit_idx][1]
                if b.strip() and not b.strip().startswith("<!--")
            ]
            if not non_empty_body:
                findings.append(
                    _finding(
                        "STATE_EMPTY_SECTION_BODY",
                        p_str,
                        f"SESSION_STATE.md 章节 '{h2_blocks[hit_idx][0]}' 正文为空",
                    )
                )
            if sec_id == "S2_IN_PROGRESS":
                sec2_found = True
                sec2_body_text = "\n".join(non_empty_body)

    if len(h2_blocks) != 5 and len(matched_indices) == 5:
        findings.append(
            _finding(
                "STATE_SECTION_COUNT_MISMATCH",
                p_str,
                f"SESSION_STATE.md 严格要求 5 个 H2 段落，当前检测到 {len(h2_blocks)} 个 H2 标题",
            )
        )
    elif len(matched_indices) == 5 and matched_indices != sorted(matched_indices):
        findings.append(
            _finding(
                "STATE_SECTION_ORDER_INVALID",
                p_str,
                "SESSION_STATE.md 五段式 H2 章节顺序颠倒，必须按 ① -> ② -> ③ -> ④ -> ⑤ 排列",
            )
        )

    # 3. 第②段（进行中/半成品）必须显式声明后台待收任务（防压缩失忆与遗忘后台任务）
    if sec2_found and not PENDING_JOBS_RE.search(sec2_body_text):
        findings.append(
            _finding(
                "STATE_MISSING_PENDING_JOBS",
                p_str,
                "SESSION_STATE.md 第②段（进行中/半成品）缺少后台待收任务声明（须含 pending_jobs / 后台待收 / 后台任务 / 未收后台 / 无未收）",
            )
        )

    # 4. 反交棒诱导换会话违禁词检查
    handoff_hit = FORBIDDEN_HANDOFF_RE.search(text)
    if handoff_hit:
        findings.append(
            _finding(
                "FORBIDDEN_HANDOFF_PHRASE",
                p_str,
                f"检测到诱导换会话违禁词: '{handoff_hit.group(0)}'（上下文将满时只准落盘续跑，严禁劝开新会话）",
            )
        )

    # 5. 零明文凭证
    findings.extend(_scan_secrets(text, p_str))
    return findings


def check_ledger_file(ledger_path: Path) -> list[dict[str, Any]]:
    p_str = str(ledger_path)
    findings: list[dict[str, Any]] = []
    raw = ledger_path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()

    # 1. 顶部含树/时刻锚点（as-of 或 时刻）
    top_chunk = "\n".join(lines[:25])
    if not TOP_ASOF_RE.search(top_chunk) or not TREE_ANCHOR_RE.search(top_chunk):
        findings.append(
            _finding(
                "LEDGER_MISSING_TIME_TREE_ANCHOR",
                p_str,
                "总台账顶部（前 25 行）必须包含时刻（as-of 或 时刻）与树/分支锚点",
            )
        )

    # 2. 兼容三态/四态标记：已验（含已验通过）、跳过/不做、判不到（允许可选“进行中”）
    if "已验" not in text:
        findings.append(
            _finding("LEDGER_MISSING_VERIFIED_STATE", p_str, "总台账缺少显式 '已验' / '已验通过' 状态段或标记")
        )
    if ("跳过" not in text) and ("不做" not in text):
        findings.append(
            _finding("LEDGER_MISSING_SKIP_STATE", p_str, "总台账缺少显式 '跳过' 或 '不做' 边界声明")
        )
    if "判不到" not in text:
        findings.append(
            _finding(
                "LEDGER_MISSING_UNJUDGEABLE_STATE",
                p_str,
                "总台账缺少显式 '判不到' 边界段（缺证据项必须诚实归入判不到，严禁隐瞒或假冒已验）",
            )
        )

    # 3. 核验至少包含一条带原文出处锚点的验收读数（路径 / 行号 / 命令 EXIT / rev）
    non_header_lines = [
        ln for ln in lines if not re.match(r"^\s*(?:#\s+|-\s*(?:时刻|as[-_\s]?of|工作树锚点)\b)", ln, re.IGNORECASE)
    ]
    body_text = "\n".join(non_header_lines)
    if not LEDGER_EVIDENCE_ANCHOR_RE.search(body_text):
        findings.append(
            _finding(
                "LEDGER_MISSING_EVIDENCE_ANCHOR",
                p_str,
                "总台账缺少带原文出处锚点的验收读数（须含文件路径、行号 L<n>/.ext:<n>、命令 EXIT 码或 rev <id>）",
            )
        )

    # 4. 拦截空头全绿（声称已验/全绿但无任何命令、退出码或文件出处支撑）
    verified_lines = [
        ln for ln in lines if ("已验" in ln or "全绿" in ln or "PASS" in ln) and not ln.lstrip().startswith("#")
    ]
    if "已验" in text and not EVIDENCE_SUPPORT_RE.search(body_text):
        findings.append(
            _finding(
                "LEDGER_HOLLOW_GREEN_CLAIM",
                p_str,
                "总台账存在 '已验' 结论但全文无任何命令、EXIT 退出码或证据路径支撑（空头全绿）",
            )
        )
    elif verified_lines and not any(EVIDENCE_SUPPORT_RE.search(ln) for ln in verified_lines):
        if "```" not in body_text and "EXIT" not in body_text:
            findings.append(
                _finding(
                    "LEDGER_HOLLOW_GREEN_CLAIM",
                    p_str,
                    "总台账中的 '已验/PASS' 条目均未附带具体验收命令、退出码或产物路径出处",
                )
            )

    # 5. 反交棒词与明文凭证
    handoff_hit = FORBIDDEN_HANDOFF_RE.search(text)
    if handoff_hit:
        findings.append(
            _finding(
                "FORBIDDEN_HANDOFF_PHRASE",
                p_str,
                f"总台账出现诱导换会话违禁词: '{handoff_hit.group(0)}'",
            )
        )
    findings.extend(_scan_secrets(text, p_str))
    return findings


def _is_archived_relpath(rel_parts: tuple[str, ...]) -> bool:
    for part in rel_parts[:-1]:
        if part.lower() in ARCHIVE_DIR_NAMES or part in ARCHIVE_DIR_NAMES:
            return True
    return False


def check_live_docs_dir(live_dir: Path, *, max_docs: int = 12) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    live_md_files: list[Path] = []

    for root, dirs, files in os.walk(live_dir):
        dirs[:] = [
            d
            for d in sorted(dirs)
            if d not in ARCHIVE_DIR_NAMES and d.lower() not in ARCHIVE_DIR_NAMES
        ]
        root_p = Path(root)
        for fname in sorted(files):
            fpath = root_p / fname
            rel_parts = fpath.relative_to(live_dir).parts
            if _is_archived_relpath(rel_parts):
                continue

            lower_name = fname.lower()
            raw = fpath.read_bytes()

            if lower_name.endswith(".md"):
                live_md_files.append(fpath)
                if fname not in PROLIFERATION_WHITELIST and lower_name not in PROLIFERATION_WHITELIST:
                    if PROLIFERATION_SUFFIX_RE.search(fname):
                        findings.append(
                            _finding(
                                "DOC_PROLIFERATION_SUFFIX",
                                str(fpath),
                                f"活区检测到带增殖后缀的派生文档 '{fname}'（防 F-31：请原地更新主文档或移入 archive/）",
                            )
                        )
                if fname == "SKILL.md":
                    if raw.startswith(b"\xef\xbb\xbf"):
                        findings.append(
                            _finding(
                                "SKILL_UTF8_BOM_FORBIDDEN",
                                str(fpath),
                                "SKILL.md 含 UTF-8 BOM (EF BB BF)，会导致 Agent 宿主静默丢弃技能",
                            )
                        )
                    if b"\r" in raw:
                        findings.append(
                            _finding(
                                "SKILL_CRLF_FORBIDDEN",
                                str(fpath),
                                "SKILL.md 含 CRLF 行尾，必须保持纯 LF",
                            )
                        )

            elif lower_name.endswith(".ps1"):
                if not raw.startswith(b"\xef\xbb\xbf"):
                    findings.append(
                        _finding(
                            "PS1_MISSING_UTF8_BOM",
                            str(fpath),
                            f"PowerShell 脚本 '{fname}' 缺少 UTF-8 BOM (EF BB BF)，在 Windows PS 5.1 下会按 GBK 解码引发语法错误",
                        )
                    )

            elif lower_name.endswith(".cmd"):
                bare_lf = re.search(rb"(?<!\r)\n", raw)
                if bare_lf is not None or (b"\n" not in raw and len(raw) == 0):
                    findings.append(
                        _finding(
                            "CMD_PURE_LF_FORBIDDEN",
                            str(fpath),
                            f"Windows 批处理 '{fname}' 存在纯 LF 换行（必须全部使用 CRLF，否则 %~dp0 展开会异常为空）",
                        )
                    )

    if len(live_md_files) > max_docs:
        findings.append(
            _finding(
                "LIVE_DOCS_COUNT_EXCEEDED",
                str(live_dir),
                f"活区 .md 文档数 = {len(live_md_files)} 超过上限 --max-docs={max_docs}（防 F-31 文档增殖）",
            )
        )

    return findings


def run_checks(
    *,
    state_file: Path | None = None,
    ledger_file: Path | None = None,
    live_docs_dir: Path | None = None,
    max_docs: int = 12,
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    checked_targets: dict[str, Any] = {}

    if state_file is not None:
        checked_targets["state"] = str(state_file)
        findings.extend(check_session_state_file(state_file))
    if ledger_file is not None:
        checked_targets["ledger"] = str(ledger_file)
        findings.extend(check_ledger_file(ledger_file))
    if live_docs_dir is not None:
        checked_targets["live_docs"] = str(live_docs_dir)
        checked_targets["max_docs"] = max_docs
        findings.extend(check_live_docs_dir(live_docs_dir, max_docs=max_docs))

    codes = list(dict.fromkeys(f["rule_code"] for f in findings))
    return {
        "schema": SCHEMA_VERSION,
        "targets": checked_targets,
        "ok": len(findings) == 0,
        "violation_count": len(findings),
        "rule_codes": codes,
        "findings": findings,
    }


COMPLIANT_STATE_MD = """# SESSION_STATE 抗压缩断点快照
as-of: 2026-12-12T23:30:00+08:00
tree: camp-20261212-super-agent-pm

## ① 当前聚焦
完成 super-agent-pm 配套纯标准库自检脚本落盘与沙箱变异自证。

## ② 进行中/半成品
- `t2-scripts` 全部脚本正在执行终端 `--selftest` 实跑核验。
- 后台待收 (pending_jobs): 无未收后台任务。

## ③ 待用户决策
- 当前无待决阻塞项（所有核心口径均已按权威方案冻结）。

## ④ 下一步动作
- 将全部 `--selftest` 实测读数按紧凑回执上报主控 `lead` 进入 Phase 2 独立盲审。

## ⑤ 环境指针
- 战役控制目录: `./campaigns/super-agent-pm`
- 技能脚本目录: `./skills/super-agent-pm/scripts`
- 工作分支: `main`
"""

COMPLIANT_LEDGER_MD = """# Super Agent PM 构建战役唯一总台账
- 时刻 (as-of): 2026-12-12T23:30:00+08:00
- 工作树锚点: tree=camp-20261212-super-agent-pm | branch=main

## 验收四态总览

### 1. 已验通过 (PASS)
- [已验通过] 信封双模自证：`python -B scripts/mandate_envelope_check.py --selftest` -> EXIT 0 (rev 2.0.0, 2026-12-12T23:30:00+08:00)
- [已验通过] 写面锁账本自证：`python -B scripts/scope_guard.py --selftest` -> EXIT 0 (scripts/scope_guard.py:1)

### 2. 进行中 (IN_PROGRESS)
- [进行中] Phase 2 异构模型独立盲审收口

### 3. 跳过 / 不做 (SKIP)
- [不做] 远端云端同步垫片：本次本地单机闭环按设计不做。

### 4. 判不到 (UNKNOWN)
- [判不到] 活进程宿主 GUI 界面热重载显示：CLI 子进程无法直连未授权前端状态，需在 GUI 界面核验或重启宿主后复查。
"""


def _build_compliant_campaign_fixture(base_dir: Path) -> tuple[Path, Path, Path]:
    live_dir = base_dir / "live-docs"
    archive_dir = live_dir / "archive" / "2026-12"
    live_dir.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)

    state_p = live_dir / "SESSION_STATE.md"
    ledger_p = live_dir / "00-战役总台账.md"
    skill_p = live_dir / "SKILL.md"
    ps1_p = live_dir / "verify-links.ps1"
    cmd_p = live_dir / "run-check.cmd"
    archived_old = archive_dir / "旧方案-v1.md"

    with open(state_p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(COMPLIANT_STATE_MD)
    with open(ledger_p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(COMPLIANT_LEDGER_MD)
    with open(skill_p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('---\nname: super-agent-pm\ndescription: "demo"\n---\n\n# Demo\n')
    with open(archived_old, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 已归档历史稿（归档子目录不受活区增殖拦截）\n")

    ps1_p.write_bytes(b"\xef\xbb\xbf" + "Write-Host 'UTF-8 BOM OK'\r\n".encode("utf-8"))
    cmd_p.write_bytes("@echo off\r\npushd \"%~dp0\"\r\necho OK\r\npopd\r\n".encode("utf-8"))

    return state_p, ledger_p, live_dir


def run_selftest(*, as_json: bool = False) -> int:
    cases: list[dict[str, Any]] = []
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="campaign_doc_check_selftest_") as tmp:
        tmp_root = Path(tmp)

        def _exec_case(
            case_name: str,
            mutator: Any = None,
            *,
            max_docs: int = 12,
            expect_ok: bool = False,
            expected_code: str | None = None,
        ) -> None:
            c_dir = tmp_root / case_name
            state_p, ledger_p, live_dir = _build_compliant_campaign_fixture(c_dir)
            if mutator is not None:
                mutator(state_p, ledger_p, live_dir)
            rep = run_checks(
                state_file=state_p,
                ledger_file=ledger_p,
                live_docs_dir=live_dir,
                max_docs=max_docs,
            )
            if expect_ok:
                passed = rep["ok"] is True and rep["violation_count"] == 0
                if not passed:
                    failures.append(f"对照组 {case_name} 未全绿: codes={rep['rule_codes']}")
            else:
                assert expected_code is not None
                passed = (not rep["ok"]) and (expected_code in rep["rule_codes"])
                if not passed:
                    failures.append(
                        f"变异 {case_name} 未命中期望规则 {expected_code}: actual={rep['rule_codes']}"
                    )
            cases.append(
                {
                    "case": case_name,
                    "expected": "OK (EXIT 0)" if expect_ok else expected_code,
                    "actual_codes": rep["rule_codes"],
                    "passed": passed,
                }
            )

        # 0. 合规对照组
        _exec_case("C0_compliant_control", expect_ok=True)

        # ① SESSION_STATE.md 缺第③段
        def mut_1_missing_sec3(state_p: Path, _ledger_p: Path, _live_dir: Path) -> None:
            txt = state_p.read_text(encoding="utf-8")
            txt = re.sub(r"## ③ 待用户决策.*?(?=## ④)", "", txt, flags=re.DOTALL)
            with open(state_p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        # ② SESSION_STATE.md 出现“建议开新会话”
        def mut_2_handoff_phrase(state_p: Path, _ledger_p: Path, _live_dir: Path) -> None:
            with open(state_p, "a", encoding="utf-8", newline="\n") as fh:
                fh.write("\n备注：当前上下文已较长，建议开新会话继续下一阶段。\n")

        # ③ 总台账缺 `判不到` 边界段
        def mut_3_missing_unjudgeable(_state_p: Path, ledger_p: Path, _live_dir: Path) -> None:
            txt = ledger_p.read_text(encoding="utf-8")
            txt = txt.split("### 4. 判不到")[0]
            with open(ledger_p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        # ④ live-docs 出现 `方案-v2.md` 增殖文件
        def mut_4_proliferation_v2(_state_p: Path, _ledger_p: Path, live_dir: Path) -> None:
            with open(live_dir / "方案-v2.md", "w", encoding="utf-8", newline="\n") as fh:
                fh.write("# 派生出来的第二版方案\n")

        # ⑤ live-docs 文件数超 max_docs
        def mut_5_exceed_max_docs(_state_p: Path, _ledger_p: Path, live_dir: Path) -> None:
            for idx in range(1, 6):
                with open(live_dir / f"模块设计说明-{idx}.md", "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(f"# 模块 {idx}\n")

        # ⑥ .ps1 丢 UTF-8 BOM
        def mut_6_ps1_no_bom(_state_p: Path, _ledger_p: Path, live_dir: Path) -> None:
            (live_dir / "verify-links.ps1").write_bytes("Write-Host 'No BOM中文会乱码'\r\n".encode("utf-8"))

        # ⑦ .cmd 被写成纯 LF
        def mut_7_cmd_pure_lf(_state_p: Path, _ledger_p: Path, live_dir: Path) -> None:
            (live_dir / "run-check.cmd").write_bytes("@echo off\ncd /d \"%~dp0\"\necho bad\n".encode("utf-8"))

        # ⑧ SESSION_STATE.md 第②段缺后台待收任务声明
        def mut_8_missing_pending_jobs(state_p: Path, _ledger_p: Path, _live_dir: Path) -> None:
            txt = state_p.read_text(encoding="utf-8")
            txt = "\n".join(ln for ln in txt.splitlines() if "pending_jobs" not in ln and "后台待收" not in ln) + "\n"
            with open(state_p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        # ⑨ 总台账全为纯口头结论，无任何路径/行号/EXIT/rev 证据锚点
        def mut_9_ledger_missing_evidence_anchor(_state_p: Path, ledger_p: Path, _live_dir: Path) -> None:
            hollow_ledger = (
                "# Super Agent PM 构建战役唯一总台账\n"
                "- 时刻 (as-of): 2026-12-12T23:30:00+08:00\n"
                "- 工作树锚点: tree=camp-20261212-super-agent-pm | branch=main\n\n"
                "## 验收四态总览\n\n"
                "### 1. 已验通过\n"
                "- [已验通过] 所有模块均已开发并测试正常，功能完美无瑕。\n\n"
                "### 2. 进行中\n"
                "- [进行中] 正在收尾。\n\n"
                "### 3. 跳过 / 不做\n"
                "- [不做] 云端同步垫片。\n\n"
                "### 4. 判不到\n"
                "- [判不到] 界面热重载待人工确认。\n"
            )
            with open(ledger_p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(hollow_ledger)

        _exec_case("M1_state_missing_section_3", mut_1_missing_sec3, expected_code="STATE_SECTION_MISSING")
        _exec_case("M2_state_forbidden_handoff", mut_2_handoff_phrase, expected_code="FORBIDDEN_HANDOFF_PHRASE")
        _exec_case(
            "M3_ledger_missing_unjudgeable",
            mut_3_missing_unjudgeable,
            expected_code="LEDGER_MISSING_UNJUDGEABLE_STATE",
        )
        _exec_case(
            "M4_live_docs_proliferation_v2",
            mut_4_proliferation_v2,
            expected_code="DOC_PROLIFERATION_SUFFIX",
        )
        _exec_case(
            "M5_live_docs_exceed_max_docs",
            mut_5_exceed_max_docs,
            max_docs=5,
            expected_code="LIVE_DOCS_COUNT_EXCEEDED",
        )
        _exec_case("M6_ps1_missing_utf8_bom", mut_6_ps1_no_bom, expected_code="PS1_MISSING_UTF8_BOM")
        _exec_case("M7_cmd_pure_lf_line_ending", mut_7_cmd_pure_lf, expected_code="CMD_PURE_LF_FORBIDDEN")
        _exec_case("M8_state_missing_pending_jobs", mut_8_missing_pending_jobs, expected_code="STATE_MISSING_PENDING_JOBS")
        _exec_case(
            "M9_ledger_missing_evidence_anchor",
            mut_9_ledger_missing_evidence_anchor,
            expected_code="LEDGER_MISSING_EVIDENCE_ANCHOR",
        )

    ctrl_passed = 1 if cases[0]["passed"] else 0
    muts = cases[1:]
    muts_passed = sum(1 for m in muts if m["passed"])
    all_ok = len(failures) == 0

    payload = {
        "selftest": "campaign_doc_check",
        "ok": all_ok,
        "control_passed": ctrl_passed,
        "control_total": 1,
        "mutations_passed": muts_passed,
        "mutations_total": len(muts),
        "cases": cases,
        "failures": failures,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        verdict = "PASS" if all_ok else "FAIL"
        print(
            f"[campaign_doc_check --selftest] {verdict} | "
            f"对照组: {ctrl_passed}/1 绿 | "
            f"单点变异组: {muts_passed}/{len(muts)} 必红命中"
        )
        for row in cases:
            mark = "OK" if row["passed"] else "ERR"
            print(f"  [{mark}] {row['case']}: expected={row['expected']} -> actual={row['actual_codes']}")
        if failures:
            for f_msg in failures:
                print(f"  FAILURE: {f_msg}", file=sys.stderr)

    return 0 if all_ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="campaign_doc_check.py",
        description="项目唯一总台账、SESSION_STATE.md 抗压缩快照与防文档增殖校验器（super-agent-pm）",
    )
    parser.add_argument("--state", default=None, help="SESSION_STATE.md 文件路径")
    parser.add_argument("--ledger", default=None, help="项目唯一总台账 .md 文件路径")
    parser.add_argument("--live-docs", "--dir", dest="live_docs", default=None, help="活区文档目录路径")
    parser.add_argument("--max-docs", type=int, default=12, help="活区允许的最大 .md 文件数（默认 12）")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON 结果")
    parser.add_argument("--selftest", action="store_true", help="运行沙箱 1 对照 + 9 组单点变异自证")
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
        return run_selftest(as_json=args.as_json)

    if args.max_docs < 1:
        print("用法错误: --max-docs 必须为正整数", file=sys.stderr)
        return 2

    if not args.state and not args.ledger and not args.live_docs:
        print(
            "用法错误: 请至少指定 --state、--ledger、--live-docs 之一，或使用 --selftest",
            file=sys.stderr,
        )
        return 2

    state_p = Path(args.state) if args.state else None
    ledger_p = Path(args.ledger) if args.ledger else None
    live_dir = Path(args.live_docs) if args.live_docs else None

    if state_p is not None and not state_p.is_file():
        print(f"用法错误: --state 文件不存在: {state_p}", file=sys.stderr)
        return 2
    if ledger_p is not None and not ledger_p.is_file():
        print(f"用法错误: --ledger 文件不存在: {ledger_p}", file=sys.stderr)
        return 2
    if live_dir is not None and not live_dir.is_dir():
        print(f"用法错误: --live-docs 目录不存在: {live_dir}", file=sys.stderr)
        return 2

    if live_dir is not None and state_p is None and (live_dir / "SESSION_STATE.md").is_file():
        state_p = live_dir / "SESSION_STATE.md"

    report = run_checks(
        state_file=state_p,
        ledger_file=ledger_p,
        live_docs_dir=live_dir,
        max_docs=args.max_docs,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        verdict = "PASS" if report["ok"] else "RED"
        print(f"[campaign_doc_check] {verdict} | violations={report['violation_count']}")
        for item in report["findings"]:
            print(f"  [RED] {item['rule_code']} ({item['path']}): {item['message']}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
