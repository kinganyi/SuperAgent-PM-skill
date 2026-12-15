#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""战役级派前写面与跨系统资源 URI 冲突账本（scope_guard.py）。

在 PM 派发任何写盘类子代理或并行会话之前，将目标文件/目录写作用域（scopes）与
跨系统资源 URI（services，如 mcp://...、cloud://...、desktop://...）登记进本地 JSON
战役账本（同目录临时文件 + os.replace 原子写入）。若与未过期的其他持有人存在路径分量重叠
或资源 URI 冲突，立即返回 EXIT 1 阻断派发，根治并发写同文件靠人肉脑记的问题。

命令行子命令：
  claim    登记或刷新指定 --owner 的作用域与服务 URI（有冲突或畸形则 EXIT 1 且不落盘）
  check    只读预检冲突，不修改账本文件
  release  释放指定 --owner 或 --all 的占用
  list     列出当前未过期的活跃占用（自动过滤过期锁）
  --selftest  在 tempfile.TemporaryDirectory() 沙箱中执行 2 对照 + 7 变异自证

退出码语义：
  0 = ok / pass（无冲突；或 --selftest 全通过）
  1 = blocked / conflict / violation（存在冲突、畸形路径、空声明或 --selftest 失败）
  2 = usage_error（命令行参数非法）
"""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import dataclass
import datetime as _dt
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any


SCHEMA_VERSION = "super-agent-pm/scope-guard@1"
WIN_DRIVE_RE = re.compile(r"^([A-Za-z]):(?:/(.*))?$")


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _parse_iso_utc(raw: str | None) -> _dt.datetime:
    if not raw:
        return _dt.datetime.now(_dt.timezone.utc)
    s = raw.strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    dt = _dt.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc)


def _format_iso_utc(dt: _dt.datetime) -> str:
    return dt.astimezone(_dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class NormalizedScope:
    raw: str
    canonical: str
    kind: str  # "workspace_dot" | "rel" | "win_abs" | "posix_abs"
    root: str  # "" | "c:" | "/"
    cmp_parts: tuple[str, ...]


def normalize_scope(raw_scope: str) -> NormalizedScope:
    """严格规范化路径作用域并拒绝 '..' 路径逃逸与控制字符。"""
    s = raw_scope.strip()
    if not s:
        raise ValueError("空路径作用域")
    if any(ord(ch) < 32 for ch in s):
        raise ValueError(f"作用域含非法控制字符: {raw_scope!r}")

    unified = s.replace("\\", "/")
    # 先于任何折叠检查 '..' 分段，杜绝 a/../b 或 ../outside 绕过
    raw_segments = unified.split("/")
    for seg in raw_segments:
        if seg == "..":
            raise ValueError(f"作用域含非法 '..' 路径逃逸段: {raw_scope!r}")

    m_win = WIN_DRIVE_RE.match(unified)
    if m_win:
        drive = m_win.group(1).lower() + ":"
        rest = m_win.group(2) or ""
        parts = [p for p in rest.split("/") if p and p != "."]
        canonical = f"{drive}/{'/'.join(parts)}" if parts else f"{drive}/"
        cmp_parts = tuple(p.lower() for p in parts)
        return NormalizedScope(
            raw=raw_scope,
            canonical=canonical,
            kind="win_abs",
            root=drive,
            cmp_parts=cmp_parts,
        )

    if unified.startswith("/"):
        parts = [p for p in unified.split("/") if p and p != "."]
        canonical = "/" + "/".join(parts)
        return NormalizedScope(
            raw=raw_scope,
            canonical=canonical,
            kind="posix_abs",
            root="/",
            cmp_parts=tuple(parts),
        )

    # 相对路径或整工作区 '.'
    parts = [p for p in unified.split("/") if p and p != "."]
    if not parts:
        return NormalizedScope(
            raw=raw_scope,
            canonical=".",
            kind="workspace_dot",
            root="",
            cmp_parts=(),
        )
    return NormalizedScope(
        raw=raw_scope,
        canonical="/".join(parts),
        kind="rel",
        root="",
        cmp_parts=tuple(parts),
    )


def normalize_service_uri(raw_uri: str) -> str:
    """规范化跨系统资源 URI（小写 scheme、去尾部多余 '/'）。"""
    s = raw_uri.strip()
    if not s:
        raise ValueError("空资源 URI")
    if any(ord(ch) <= 32 for ch in s):
        raise ValueError(f"资源 URI 含空白或控制字符: {raw_uri!r}")
    if "://" in s:
        scheme, rest = s.split("://", 1)
        scheme = scheme.lower()
        rest_clean = rest.rstrip("/") if rest.strip("/") else rest
        return f"{scheme}://{rest_clean}"
    return s.rstrip("/") if len(s) > 1 else s


def detect_scope_conflict(a: NormalizedScope, b: NormalizedScope) -> str | None:
    """严格按路径分量判定两个规范化作用域是否重叠。

    返回冲突规则码，无冲突返回 None：
      - SCOPE_WORKSPACE_DOT_CONFLICT: '.' 与 '.' 或任意相对路径冲突
      - SCOPE_EXACT_CONFLICT: 完全相同的路径
      - SCOPE_PARENT_CHILD_CONFLICT: 父目录与子路径覆盖（如 src/a 与 src/a/b.ts）
    保证 src/a 与 src/ab.ts 绝不误报冲突。
    """
    if a.kind == "workspace_dot" or b.kind == "workspace_dot":
        other = b if a.kind == "workspace_dot" else a
        if other.kind in ("workspace_dot", "rel"):
            return "SCOPE_WORKSPACE_DOT_CONFLICT"
        return None

    if a.kind != b.kind or a.root != b.root:
        return None

    if a.cmp_parts == b.cmp_parts:
        return "SCOPE_EXACT_CONFLICT"

    min_len = min(len(a.cmp_parts), len(b.cmp_parts))
    if a.cmp_parts[:min_len] == b.cmp_parts[:min_len]:
        return "SCOPE_PARENT_CHILD_CONFLICT"
    return None


def _split_csv_arg(raw_values: list[str] | None) -> list[str]:
    if not raw_values:
        return []
    out: list[str] = []
    for item in raw_values:
        if item is None:
            continue
        for part in item.split(","):
            trimmed = part.strip()
            if trimmed:
                out.append(trimmed)
    return out


def _load_ledger(ledger_path: Path) -> tuple[dict[str, Any], str | None]:
    if not ledger_path.exists():
        return {"schema": SCHEMA_VERSION, "updated_at": None, "claims": []}, None
    try:
        raw = ledger_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
            return {}, "账本 JSON 顶层必须是含 claims 数组的对象"
        return data, None
    except Exception as exc:  # noqa: BLE001
        return {}, f"读取或解析账本失败: {exc}"


def _atomic_write_ledger(ledger_path: Path, data: dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(ledger_path.parent),
            prefix=f".{ledger_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_name = tmp_fh.name
            tmp_fh.write(payload)
            tmp_fh.flush()
            os.fsync(tmp_fh.fileno())
        os.replace(tmp_name, str(ledger_path))
        tmp_name = None
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _reap_expired(
    claims: list[dict[str, Any]],
    now_dt: _dt.datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    active: list[dict[str, Any]] = []
    reaped: list[dict[str, Any]] = []
    for entry in claims:
        if not isinstance(entry, dict):
            continue
        exp_raw = entry.get("expires_at")
        try:
            exp_dt = _parse_iso_utc(str(exp_raw)) if exp_raw else now_dt
        except ValueError:
            reaped.append(entry)
            continue
        if exp_dt <= now_dt:
            reaped.append(entry)
        else:
            active.append(entry)
    return active, reaped


def evaluate_and_apply(
    *,
    action: str,
    ledger_path: Path,
    owner: str | None = None,
    raw_scopes: list[str] | None = None,
    raw_services: list[str] | None = None,
    ttl_min: float = 180.0,
    note: str = "",
    release_all: bool = False,
    now_iso: str | None = None,
) -> dict[str, Any]:
    now_dt = _parse_iso_utc(now_iso)
    now_str = _format_iso_utc(now_dt)

    ledger_data, load_err = _load_ledger(ledger_path)
    if load_err is not None:
        return {
            "schema": SCHEMA_VERSION,
            "action": action,
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": False,
            "rule_codes": ["LEDGER_JSON_CORRUPT"],
            "conflicts": [],
            "errors": [load_err],
            "reaped_count": 0,
            "active_claims": [],
        }

    active_claims, reaped_claims = _reap_expired(ledger_data.get("claims", []), now_dt)

    if action == "list":
        return {
            "schema": SCHEMA_VERSION,
            "action": "list",
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": True,
            "rule_codes": [],
            "reaped_count": len(reaped_claims),
            "active_count": len(active_claims),
            "active_claims": active_claims,
        }

    if action == "release":
        before_cnt = len(active_claims)
        if release_all:
            remaining: list[dict[str, Any]] = []
            released_owners = [str(c.get("owner", "")) for c in active_claims]
        else:
            remaining = [c for c in active_claims if c.get("owner") != owner]
            released_owners = [str(c.get("owner", "")) for c in active_claims if c.get("owner") == owner]
        if ledger_path.exists() or reaped_claims or len(remaining) != before_cnt:
            _atomic_write_ledger(
                ledger_path,
                {
                    "schema": SCHEMA_VERSION,
                    "updated_at": now_str,
                    "claims": remaining,
                },
            )
        return {
            "schema": SCHEMA_VERSION,
            "action": "release",
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": True,
            "rule_codes": [],
            "released_count": len(released_owners),
            "released_owners": released_owners,
            "reaped_count": len(reaped_claims),
            "active_count": len(remaining),
            "active_claims": remaining,
        }

    # claim / check
    assert action in ("claim", "check")
    owner_norm = (owner or "").strip()
    scope_tokens = _split_csv_arg(raw_scopes)
    service_tokens = _split_csv_arg(raw_services)

    if not scope_tokens and not service_tokens:
        return {
            "schema": SCHEMA_VERSION,
            "action": action,
            "owner": owner_norm,
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": False,
            "rule_codes": ["EMPTY_CLAIM_REJECTED"],
            "conflicts": [],
            "errors": ["scopes 与 services 均为空，拒绝无目标盲占"],
            "reaped_count": len(reaped_claims),
            "active_claims": active_claims,
        }

    norm_scopes: list[NormalizedScope] = []
    errors: list[str] = []
    rule_codes: list[str] = []

    for tok in scope_tokens:
        try:
            norm_scopes.append(normalize_scope(tok))
        except ValueError as exc:
            rule_codes.append("MALFORMED_SCOPE")
            errors.append(str(exc))

    norm_services: list[str] = []
    for tok in service_tokens:
        try:
            norm_services.append(normalize_service_uri(tok))
        except ValueError as exc:
            rule_codes.append("MALFORMED_SERVICE_URI")
            errors.append(str(exc))

    if errors:
        return {
            "schema": SCHEMA_VERSION,
            "action": action,
            "owner": owner_norm,
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": False,
            "rule_codes": list(dict.fromkeys(rule_codes)),
            "conflicts": [],
            "errors": errors,
            "reaped_count": len(reaped_claims),
            "active_claims": active_claims,
        }

    # 去重保序
    uniq_scopes: list[NormalizedScope] = []
    seen_scope_keys: set[tuple[str, str, tuple[str, ...]]] = set()
    for ns in norm_scopes:
        key = (ns.kind, ns.root, ns.cmp_parts)
        if key not in seen_scope_keys:
            seen_scope_keys.add(key)
            uniq_scopes.append(ns)
    uniq_services = list(dict.fromkeys(norm_services))

    conflicts: list[dict[str, Any]] = []
    for existing in active_claims:
        other_owner = str(existing.get("owner", ""))
        if owner_norm and other_owner == owner_norm:
            continue
        other_scopes_raw = existing.get("scopes") or []
        other_services_raw = existing.get("services") or []

        for other_s in other_scopes_raw:
            try:
                other_ns = normalize_scope(str(other_s))
            except ValueError:
                continue
            for my_ns in uniq_scopes:
                code = detect_scope_conflict(my_ns, other_ns)
                if code is not None:
                    rule_codes.append(code)
                    conflicts.append(
                        {
                            "rule_code": code,
                            "kind": "scope",
                            "requested": my_ns.canonical,
                            "held_by": other_owner,
                            "held_value": other_ns.canonical,
                            "held_expires_at": existing.get("expires_at"),
                            "held_note": existing.get("note", ""),
                        }
                    )

        other_services_set = set()
        for other_u in other_services_raw:
            try:
                other_services_set.add(normalize_service_uri(str(other_u)))
            except ValueError:
                continue
        for my_u in uniq_services:
            if my_u in other_services_set:
                rule_codes.append("SERVICE_URI_CONFLICT")
                conflicts.append(
                    {
                        "rule_code": "SERVICE_URI_CONFLICT",
                        "kind": "service",
                        "requested": my_u,
                        "held_by": other_owner,
                        "held_value": my_u,
                        "held_expires_at": existing.get("expires_at"),
                        "held_note": existing.get("note", ""),
                    }
                )

    if conflicts:
        return {
            "schema": SCHEMA_VERSION,
            "action": action,
            "owner": owner_norm,
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": False,
            "rule_codes": list(dict.fromkeys(rule_codes)),
            "conflicts": conflicts,
            "errors": [],
            "reaped_count": len(reaped_claims),
            "active_claims": active_claims,
        }

    expires_dt = now_dt + _dt.timedelta(minutes=ttl_min)
    new_entry = {
        "owner": owner_norm,
        "scopes": [ns.canonical for ns in uniq_scopes],
        "services": uniq_services,
        "note": note,
        "claimed_at": now_str,
        "expires_at": _format_iso_utc(expires_dt),
    }

    if action == "claim":
        updated_claims = [c for c in active_claims if c.get("owner") != owner_norm]
        updated_claims.append(new_entry)
        _atomic_write_ledger(
            ledger_path,
            {
                "schema": SCHEMA_VERSION,
                "updated_at": now_str,
                "claims": updated_claims,
            },
        )
        return {
            "schema": SCHEMA_VERSION,
            "action": "claim",
            "owner": owner_norm,
            "ledger": str(ledger_path),
            "as_of": now_str,
            "ok": True,
            "rule_codes": [],
            "claim": new_entry,
            "conflicts": [],
            "reaped_count": len(reaped_claims),
            "active_count": len(updated_claims),
            "active_claims": updated_claims,
        }

    # check ok (read-only)
    return {
        "schema": SCHEMA_VERSION,
        "action": "check",
        "owner": owner_norm,
        "ledger": str(ledger_path),
        "as_of": now_str,
        "ok": True,
        "rule_codes": [],
        "requested_scopes": [ns.canonical for ns in uniq_scopes],
        "requested_services": uniq_services,
        "conflicts": [],
        "reaped_count": len(reaped_claims),
        "active_count": len(active_claims),
        "active_claims": active_claims,
    }


def run_selftest(*, as_json: bool = False) -> int:
    """在 tempfile.TemporaryDirectory() 沙箱中运行 2 组正向对照 + 7 组单点变异自证。"""
    cases: list[dict[str, Any]] = []
    failures: list[str] = []
    t0 = "2026-12-12T10:00:00+08:00"
    t5 = "2026-12-12T10:05:00+08:00"
    t15 = "2026-12-12T10:15:00+08:00"

    with tempfile.TemporaryDirectory(prefix="scope_guard_selftest_") as tmp:
        tmp_dir = Path(tmp)

        # C0: 正向生命周期对照组
        c0_ledger = tmp_dir / "c0.json"
        r_a1 = evaluate_and_apply(
            action="claim",
            ledger_path=c0_ledger,
            owner="agent-A",
            raw_scopes=["src/a"],
            raw_services=["mcp://x/1"],
            now_iso=t0,
        )
        r_b1 = evaluate_and_apply(
            action="claim",
            ledger_path=c0_ledger,
            owner="agent-B",
            raw_scopes=["src/ab.ts,src/c"],
            now_iso=t0,
        )
        r_a2 = evaluate_and_apply(
            action="claim",
            ledger_path=c0_ledger,
            owner="agent-A",
            raw_scopes=["src/a"],
            raw_services=["mcp://x/1"],
            ttl_min=240,
            now_iso=t5,
        )
        r_rel = evaluate_and_apply(
            action="release",
            ledger_path=c0_ledger,
            owner="agent-A",
            now_iso=t5,
        )
        r_b2 = evaluate_and_apply(
            action="claim",
            ledger_path=c0_ledger,
            owner="agent-B",
            raw_scopes=["src/a"],
            now_iso=t5,
        )
        c0_ok = all(r["ok"] for r in (r_a1, r_b1, r_a2, r_rel, r_b2))
        c0_codes = [c for r in (r_a1, r_b1, r_a2, r_rel, r_b2) for c in r.get("rule_codes", [])]
        if not c0_ok:
            failures.append(f"对照组 C0_compliant_lifecycle 失败: codes={c0_codes}")
        cases.append(
            {
                "case": "C0_compliant_lifecycle",
                "expected": "OK (EXIT 0)",
                "actual_codes": c0_codes,
                "passed": c0_ok,
            }
        )

        # C1: CLI 省略 --owner 的 check + 缺省 .scope-guard.json 与文档完整参数双轨验证
        c1_dir = tmp_dir / "c1_default_ledger"
        c1_dir.mkdir(parents=True, exist_ok=True)
        c1_explicit = tmp_dir / "c1_explicit.json"
        orig_cwd = os.getcwd()

        def _run_cli(argv_list: list[str]) -> int:
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                return main(argv_list)

        try:
            os.chdir(c1_dir)
            rc_claim_def = _run_cli(["claim", "--owner", "task-alpha", "--paths", "src/core.py", "--now", t0])
            rc_chk_conflict_no_owner = _run_cli(["check", "--paths", "src/core.py", "--now", t0])
            rc_chk_ok_no_owner = _run_cli(["check", "--paths", "src/other.py", "--now", t0])
            rc_chk_reenter = _run_cli(["check", "--owner", "task-alpha", "--paths", "src/core.py", "--now", t0])
            rc_list_def = _run_cli(["list", "--now", t0])
            rc_rel_def = _run_cli(["release", "--owner", "task-alpha", "--now", t5])
            rc_chk_after_rel = _run_cli(["check", "--paths", "src/core.py", "--now", t5])
            default_file_exists = (c1_dir / ".scope-guard.json").is_file()
        finally:
            os.chdir(orig_cwd)

        rc_doc_claim = _run_cli(
            [
                "claim",
                "--ledger",
                str(c1_explicit),
                "--owner",
                "task-beta",
                "--paths",
                "docs/index.html",
                "--note",
                "M-C1",
                "--now",
                t0,
            ]
        )
        rc_doc_chk_conflict = _run_cli(["check", "--ledger", str(c1_explicit), "--paths", "docs/index.html", "--now", t0])
        rc_doc_list = _run_cli(["list", "--ledger", str(c1_explicit), "--now", t0])
        rc_doc_rel = _run_cli(["release", "--ledger", str(c1_explicit), "--owner", "task-beta", "--now", t5])
        rc_doc_chk_ok = _run_cli(["check", "--ledger", str(c1_explicit), "--paths", "docs/index.html", "--now", t5])

        c1_ok = (
            default_file_exists
            and rc_claim_def == 0
            and rc_chk_conflict_no_owner == 1
            and rc_chk_ok_no_owner == 0
            and rc_chk_reenter == 0
            and rc_list_def == 0
            and rc_rel_def == 0
            and rc_chk_after_rel == 0
            and rc_doc_claim == 0
            and rc_doc_chk_conflict == 1
            and rc_doc_list == 0
            and rc_doc_rel == 0
            and rc_doc_chk_ok == 0
        )
        c1_exit_trace = [
            f"default_ledger={default_file_exists}",
            f"def=[{rc_claim_def},{rc_chk_conflict_no_owner},{rc_chk_ok_no_owner},{rc_chk_reenter},{rc_list_def},{rc_rel_def},{rc_chk_after_rel}]",
            f"doc=[{rc_doc_claim},{rc_doc_chk_conflict},{rc_doc_list},{rc_doc_rel},{rc_doc_chk_ok}]",
        ]
        if not c1_ok:
            failures.append(f"对照组 C1_check_without_owner_and_default_ledger 失败: {c1_exit_trace}")
        cases.append(
            {
                "case": "C1_check_without_owner_and_default_ledger",
                "expected": "def=[0,1,0,0,0,0,0] & doc=[0,1,0,0,0]",
                "actual_codes": c1_exit_trace,
                "passed": c1_ok,
            }
        )

        # M1: 同文件精确冲突
        l1 = tmp_dir / "m1.json"
        evaluate_and_apply(action="claim", ledger_path=l1, owner="agent-A", raw_scopes=["src/a/b.ts"], now_iso=t0)
        m1 = evaluate_and_apply(action="claim", ledger_path=l1, owner="agent-B", raw_scopes=["src/a/b.ts"], now_iso=t0)
        m1_ok = (not m1["ok"]) and ("SCOPE_EXACT_CONFLICT" in m1["rule_codes"])
        if not m1_ok:
            failures.append(f"M1_exact_file_conflict 未命中: {m1['rule_codes']}")
        cases.append(
            {
                "case": "M1_exact_file_conflict",
                "expected": "SCOPE_EXACT_CONFLICT",
                "actual_codes": m1["rule_codes"],
                "passed": m1_ok,
            }
        )

        # M2: 父子目录覆盖冲突 (src/a vs src/a/sub.ts)
        l2 = tmp_dir / "m2.json"
        evaluate_and_apply(action="claim", ledger_path=l2, owner="agent-A", raw_scopes=["src/a"], now_iso=t0)
        m2 = evaluate_and_apply(action="claim", ledger_path=l2, owner="agent-B", raw_scopes=["src/a/sub.ts"], now_iso=t0)
        m2_ok = (not m2["ok"]) and ("SCOPE_PARENT_CHILD_CONFLICT" in m2["rule_codes"])
        if not m2_ok:
            failures.append(f"M2_parent_child_dir_conflict 未命中: {m2['rule_codes']}")
        cases.append(
            {
                "case": "M2_parent_child_dir_conflict",
                "expected": "SCOPE_PARENT_CHILD_CONFLICT",
                "actual_codes": m2["rule_codes"],
                "passed": m2_ok,
            }
        )

        # M3: 整工作区 '.' 与 docs/readme.md 冲突
        l3 = tmp_dir / "m3.json"
        evaluate_and_apply(action="claim", ledger_path=l3, owner="agent-A", raw_scopes=["."], now_iso=t0)
        m3 = evaluate_and_apply(
            action="claim", ledger_path=l3, owner="agent-B", raw_scopes=["docs/readme.md"], now_iso=t0
        )
        m3_ok = (not m3["ok"]) and ("SCOPE_WORKSPACE_DOT_CONFLICT" in m3["rule_codes"])
        if not m3_ok:
            failures.append(f"M3_workspace_dot_conflict 未命中: {m3['rule_codes']}")
        cases.append(
            {
                "case": "M3_workspace_dot_conflict",
                "expected": "SCOPE_WORKSPACE_DOT_CONFLICT",
                "actual_codes": m3["rule_codes"],
                "passed": m3_ok,
            }
        )

        # M4: 同资源 URI 冲突
        l4 = tmp_dir / "m4.json"
        evaluate_and_apply(
            action="claim", ledger_path=l4, owner="agent-A", raw_services=["mcp://moga/p1"], now_iso=t0
        )
        m4 = evaluate_and_apply(
            action="claim", ledger_path=l4, owner="agent-B", raw_services=["MCP://moga/p1/"], now_iso=t0
        )
        m4_ok = (not m4["ok"]) and ("SERVICE_URI_CONFLICT" in m4["rule_codes"])
        if not m4_ok:
            failures.append(f"M4_service_uri_conflict 未命中: {m4['rule_codes']}")
        cases.append(
            {
                "case": "M4_service_uri_conflict",
                "expected": "SERVICE_URI_CONFLICT",
                "actual_codes": m4["rule_codes"],
                "passed": m4_ok,
            }
        )

        # M5: 畸形 '..' 路径逃逸拦截
        l5 = tmp_dir / "m5.json"
        m5 = evaluate_and_apply(
            action="claim", ledger_path=l5, owner="agent-A", raw_scopes=["../outside.txt"], now_iso=t0
        )
        m5_ok = (not m5["ok"]) and ("MALFORMED_SCOPE" in m5["rule_codes"])
        if not m5_ok:
            failures.append(f"M5_malformed_parent_traversal 未命中: {m5['rule_codes']}")
        cases.append(
            {
                "case": "M5_malformed_parent_traversal",
                "expected": "MALFORMED_SCOPE",
                "actual_codes": m5["rule_codes"],
                "passed": m5_ok,
            }
        )

        # M6: 反面边界验证——未过期时必拦，超过 TTL 后自动收割放行
        l6 = tmp_dir / "m6.json"
        evaluate_and_apply(
            action="claim", ledger_path=l6, owner="agent-A", raw_scopes=["src/a"], ttl_min=10, now_iso=t0
        )
        m6_before = evaluate_and_apply(
            action="check", ledger_path=l6, owner="agent-B", raw_scopes=["src/a"], now_iso=t5
        )
        m6_after = evaluate_and_apply(
            action="claim", ledger_path=l6, owner="agent-B", raw_scopes=["src/a"], ttl_min=60, now_iso=t15
        )
        m6_ok = (
            (not m6_before["ok"])
            and ("SCOPE_EXACT_CONFLICT" in m6_before["rule_codes"])
            and m6_after["ok"]
            and m6_after["reaped_count"] == 1
        )
        if not m6_ok:
            failures.append(
                f"M6_expired_lock_reaped 异常: before={m6_before['rule_codes']}, after_ok={m6_after['ok']}, reaped={m6_after['reaped_count']}"
            )
        cases.append(
            {
                "case": "M6_expired_lock_reaped",
                "expected": "blocked@+5m then reaped+OK@+15m",
                "actual_codes": m6_before["rule_codes"] + ([f"reaped={m6_after['reaped_count']}"] if m6_after["ok"] else m6_after["rule_codes"]),
                "passed": m6_ok,
            }
        )

        # M7: scopes 与 services 均为空时拒绝盲占
        l7 = tmp_dir / "m7.json"
        m7 = evaluate_and_apply(
            action="claim", ledger_path=l7, owner="agent-A", raw_scopes=[""], raw_services=[], now_iso=t0
        )
        m7_ok = (not m7["ok"]) and ("EMPTY_CLAIM_REJECTED" in m7["rule_codes"])
        if not m7_ok:
            failures.append(f"M7_empty_claim_rejected 未命中: {m7['rule_codes']}")
        cases.append(
            {
                "case": "M7_empty_claim_rejected",
                "expected": "EMPTY_CLAIM_REJECTED",
                "actual_codes": m7["rule_codes"],
                "passed": m7_ok,
            }
        )

    controls = [c for c in cases if c["case"].startswith("C")]
    muts = [c for c in cases if not c["case"].startswith("C")]
    ctrl_passed = sum(1 for c in controls if c["passed"])
    muts_passed = sum(1 for m in muts if m["passed"])
    all_ok = len(failures) == 0

    payload = {
        "selftest": "scope_guard",
        "ok": all_ok,
        "control_passed": ctrl_passed,
        "control_total": len(controls),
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
            f"[scope_guard --selftest] {verdict} | "
            f"对照组: {ctrl_passed}/{len(controls)} 绿 | "
            f"变异/边界组: {muts_passed}/{len(muts)} 命中"
        )
        for row in cases:
            mark = "OK" if row["passed"] else "ERR"
            print(f"  [{mark}] {row['case']}: expected={row['expected']} -> actual={row['actual_codes']}")
        for f_msg in failures:
            print(f"  FAILURE: {f_msg}", file=sys.stderr)
    return 0 if all_ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scope_guard.py",
        description="战役级派前写面与跨系统资源 URI 冲突账本",
    )
    parser.add_argument("--selftest", action="store_true", help="运行沙箱 2 对照 + 7 变异自证")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON 结果")

    subparsers = parser.add_subparsers(dest="command")

    def _add_common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--ledger", default=".scope-guard.json", help="本地战役账本 JSON 路径（默认 .scope-guard.json）")
        sub.add_argument("--now", default=None, help="可选 ISO-8601 当前时间（供确定性测试）")
        sub.add_argument("--json", action="store_true", dest="sub_json", default=argparse.SUPPRESS, help="输出 JSON")

    p_claim = subparsers.add_parser("claim", help="登记或刷新写作用域与服务 URI")
    _add_common(p_claim)
    p_claim.add_argument("--owner", required=True, help="持有人标识（agent 名或 delegation_ref）")
    p_claim.add_argument("--scopes", "--paths", dest="scopes", action="append", default=[], help="逗号分隔的文件/目录写作用域")
    p_claim.add_argument("--services", action="append", default=[], help="逗号分隔的跨系统资源 URI")
    p_claim.add_argument("--ttl-min", type=float, default=180.0, help="锁有效期分钟数（默认 180）")
    p_claim.add_argument("--note", default="", help="本次占用说明")

    p_check = subparsers.add_parser("check", help="只读预检冲突（不写盘）")
    _add_common(p_check)
    p_check.add_argument(
        "--owner",
        required=False,
        default="",
        help="可选：拟派发持有人标识（省略时检测所有未过期活跃持有人冲突；传入时跳过自身重入）",
    )
    p_check.add_argument("--scopes", "--paths", dest="scopes", action="append", default=[], help="逗号分隔的文件/目录写作用域")
    p_check.add_argument("--services", action="append", default=[], help="逗号分隔的跨系统资源 URI")

    p_release = subparsers.add_parser("release", help="释放占用")
    _add_common(p_release)
    rel_grp = p_release.add_mutually_exclusive_group(required=True)
    rel_grp.add_argument("--owner", default=None, help="要释放的持有人标识")
    rel_grp.add_argument("--all", action="store_true", dest="release_all", help="清空账本内全部占用")

    p_list = subparsers.add_parser("list", help="列出活跃占用")
    _add_common(p_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        return 0 if code == 0 else 2

    as_json = bool(getattr(args, "as_json", False) or getattr(args, "sub_json", False))

    if args.selftest:
        return run_selftest(as_json=as_json)

    if not args.command:
        print("用法错误: 请指定子命令 claim | check | release | list，或使用 --selftest", file=sys.stderr)
        return 2

    if args.now:
        try:
            _parse_iso_utc(args.now)
        except ValueError as exc:
            print(f"用法错误: --now 非合法 ISO-8601 时间: {exc}", file=sys.stderr)
            return 2

    if args.command == "claim" and args.ttl_min <= 0:
        print("用法错误: --ttl-min 必须为正数", file=sys.stderr)
        return 2

    result = evaluate_and_apply(
        action=args.command,
        ledger_path=Path(args.ledger),
        owner=getattr(args, "owner", None),
        raw_scopes=getattr(args, "scopes", None),
        raw_services=getattr(args, "services", None),
        ttl_min=getattr(args, "ttl_min", 180.0),
        note=getattr(args, "note", ""),
        release_all=bool(getattr(args, "release_all", False)),
        now_iso=getattr(args, "now", None),
    )

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "OK" if result["ok"] else "BLOCKED"
        codes_str = f" [{', '.join(result['rule_codes'])}]" if result.get("rule_codes") else ""
        print(f"[scope_guard:{result['action']}] {status}{codes_str} | ledger={result['ledger']} | as_of={result['as_of']}")
        if result["action"] == "list":
            print(f"  active={result['active_count']}, reaped={result['reaped_count']}")
            for item in result["active_claims"]:
                print(
                    f"  - owner={item['owner']} scopes={item['scopes']} services={item['services']} "
                    f"expires_at={item['expires_at']} note={item.get('note', '')}"
                )
        for err in result.get("errors", []):
            print(f"  [ERR] {err}", file=sys.stderr)
        for conf in result.get("conflicts", []):
            print(
                f"  [CONFLICT] {conf['rule_code']}: requested={conf['requested']} "
                f"overlaps held_by={conf['held_by']} ({conf['held_value']}, expires={conf['held_expires_at']})"
            )

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
