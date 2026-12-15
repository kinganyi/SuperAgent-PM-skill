#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DSH 满血加速卡专属底盘与 Super Agent PM 实况探针（dsh_pm_probe.py）。

全面适配 DSH 0.3.0-alpha.1+ 与通用技能 super-agent-pm（内置 DSH 满血加速卡）。
八大探测项（四态 ok | warn | unjudgeable | red + 证据路径）：
  P1.topology                      核验 DSH-Home 五目录与 .dsh / skills / memories / plugins 链接拓扑及废止路径
  P2.runtime_version               无解压直读 app.asar Header JSON 提取 dsh/package.json 版本并核验 exe
  P3.profile_and_preset_admission  调用 DSH 自身 Electron Node 运行时执行官方 loadProfileDirectory /
                                   composeEntries / entryListProblem，并核验 0.3.0 预设健康细项
                                   （tool-goal blockedAfterConsecutiveRounds>=50、order 不与内置 1..5 撞号、
                                   tool-jobs maxConsecutiveWakes/inlineOutputBytes、tool-session-control 挂载态）
  P4.de_session_bridge             核验 home/.agent-presets/<preset-id> 目录白名单桥接完好性
  P5.collab_plane                  实读 plugin-state.json 与 role-takeover.json 核验门档位、并发上限与接管归属
  P6.skill_health                  字节级核验 SKILL.md（Codex 5 键白名单）、sffunction@1 职能库（含 adapters/）
                                   及全部 scripts/*.py（无 BOM / 纯 LF / 非空 / 零明文密钥）
  P7.live_process                  只读报告宿主进程状态，对未通过活体 RPC 抽查的内存热重载态诚实标 unjudgeable
  P8.env_pitfalls                  事前环境坑自检（PowerShell 5.1 陷阱 / ELECTRON_RUN_AS_NODE / lark-cli 只读目录 / Python）

退出码语义：
  0 = ok / pass（无 red 项；或 --selftest 对照组全绿且全部单点变异精确命中）
  1 = red / violation（存在至少 1 项 red；或 --selftest 断言失败）
  2 = usage_error（命令行参数非法）
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any


SCHEMA_VERSION = "super-agent-pm/probe@3"
VALID_STATES = ("ok", "warn", "unjudgeable", "red")
REQUIRED_ROOT_DIRS = ("app", "home", ".dsh-data", "checkout", "workspace")
DATA_JUNCTIONS = ("skills", "memories", "plugins")
BUILTIN_PRESET_ORDERS_030 = (1, 2, 3, 4, 5)  # standard(1)/chat(2)/ptc(3)/minimal(4)/cordis(5)
MIN_TOOL_GOAL_BLOCKED_ROUNDS = 50

RETIRED_DIR_NAMES = (
    "DeepSeek Harness",
    "DSH-Desktop",
    "DoubaoWork",
    "dsh-cold-backup-20261005",
    "dsh-devware-20261004",
    "dsh-final2step-20261005",
    "dsh-glm-probe-20261005",
    "dsh-rehearsal-20261004",
    "dsh-unlock-20261004",
    "DSH升级备份-20260821",
    "DSH升级备份-20260822",
    "DSH升级备份-20260910",
    "DSH升级备份-20260924",
    "DSH升级备份-20260925-rc2",
)


def _retired_abs_paths(dsh_root: Path) -> tuple[str, ...]:
    base = dsh_root.parent
    return tuple(str(base / name) for name in RETIRED_DIR_NAMES)


def _retired_ref_tokens(dsh_root: Path) -> tuple[str, ...]:
    base = dsh_root.parent
    tokens: list[str] = []
    for name in ("DeepSeek Harness", "DSH-Desktop"):
        raw = str(base / name)
        tokens.extend([
            raw,
            raw.replace("\\", "/"),
            raw.replace("\\", "//").replace("/", "//"),
        ])
    return tuple(tokens)

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_SKILL_TOP_KEYS = frozenset({"name", "description", "license", "allowed-tools", "metadata"})
FORBIDDEN_SKILL_KEYS = ("userInvocable", "modelInvocable", "disableModelInvocation")
STEP_HEADING_RE = re.compile(r"^##\s+Step\s+(\d+)(?:\s*[:：].*)?\s*$", re.MULTILINE)
CRITERIA_OWNER_RE = re.compile(r"^归属:\s*\S+")

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("API_KEY_SK", re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b")),
    ("BEARER_TOKEN", re.compile(r"\bBearer\s+eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("PRIVATE_KEY_PEM", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("HEX32_SECRET", re.compile(r"(?<![0-9a-fA-F-])[0-9a-fA-F]{32,}(?![0-9a-fA-F-])")),
)

FORBIDDEN_PRESET_GLOBALS = (
    "dsh-hive",
    "dsh-superfish",
    "@deepseek-ai/dsh-timeline",
    "@deepseek-ai/dsh-agent-team",
    "@deepseek-ai/dsh-client-ui-agent-team",
)


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _norm_real(path: Path | str) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _create_dir_link(target: Path, link: Path) -> None:
    if os.name == "nt":
        import _winapi  # type: ignore[import-not-found]

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(str(target), str(link), target_is_directory=True)


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(str(path))
        reparse = getattr(st, "st_file_attributes", 0) & 0x0400  # FILE_ATTRIBUTE_REPARSE_POINT
        if reparse:
            return True
    except OSError:
        pass
    try:
        return _norm_real(path) != os.path.normcase(os.path.abspath(str(path)))
    except OSError:
        return False


def resolve_dsh_root(explicit_dsh_home: str | None) -> tuple[Path, Path]:
    """解析 (dsh_root, user_dot_dsh)。支持传入 DSH-Home 根目录或其下 home 子目录。"""
    user_dot_dsh = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".dsh"
    if explicit_dsh_home:
        candidate = Path(explicit_dsh_home).resolve()
        if (candidate / "app").is_dir() and (candidate / "home").is_dir():
            return candidate, user_dot_dsh
        if candidate.name.lower() == "home" and (candidate.parent / "app").is_dir():
            return candidate.parent, user_dot_dsh
        return candidate, user_dot_dsh

    env_home = os.environ.get("DSH_HOME", "").strip()
    if env_home:
        candidate = Path(env_home).resolve()
        if (candidate / "app").is_dir() and (candidate / "home").is_dir():
            return candidate, user_dot_dsh
        if candidate.name.lower() == "home" and (candidate.parent / "app").is_dir():
            return candidate.parent, user_dot_dsh

    if user_dot_dsh.exists():
        real_home = Path(os.path.realpath(str(user_dot_dsh)))
        if real_home.name.lower() == "home":
            return real_home.parent, user_dot_dsh
        return real_home, user_dot_dsh

    return user_dot_dsh, user_dot_dsh


def read_asar_dsh_package(asar_path: Path) -> dict[str, Any]:
    """不解压直接按 Chromium Pickle Header 读取 app.asar 内 dsh/package.json。"""
    with open(asar_path, "rb") as fh:
        header_prefix = fh.read(16)
        if len(header_prefix) < 16:
            raise ValueError("app.asar 头部不足 16 字节")
        _pickle_size, header_data_size, _header_payload_size, json_len = struct.unpack(
            "<IIII", header_prefix
        )
        if json_len <= 0 or json_len > 64 * 1024 * 1024:
            raise ValueError(f"app.asar header JSON 长度异常: {json_len}")
        raw_header = fh.read(json_len)
        if len(raw_header) < json_len:
            raise ValueError("app.asar header JSON 读取截断")
        header_obj = json.loads(raw_header.decode("utf-8").rstrip("\x00"))
        dsh_node = header_obj.get("files", {}).get("dsh", {}).get("files", {})
        pkg_meta = dsh_node.get("package.json")
        if not isinstance(pkg_meta, dict) or "offset" not in pkg_meta or "size" not in pkg_meta:
            raise ValueError("app.asar header 未找到 dsh/package.json 条目")
        base_offset = 8 + header_data_size
        pkg_offset = base_offset + int(pkg_meta["offset"])
        pkg_size = int(pkg_meta["size"])
        fh.seek(pkg_offset)
        pkg_bytes = fh.read(pkg_size)
        if len(pkg_bytes) < pkg_size:
            raise ValueError("app.asar dsh/package.json 内容截断")
        parsed = json.loads(pkg_bytes.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("dsh/package.json 不是 JSON 对象")
        return parsed


def build_minimal_asar(asar_path: Path, dsh_pkg: dict[str, Any]) -> None:
    """在沙箱中构造合法的 Chromium Pickle app.asar 二进制夹具供 P2 实测读取。"""
    asar_path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(dsh_pkg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    header_dict = {
        "files": {
            "dsh": {
                "files": {
                    "package.json": {
                        "offset": "0",
                        "size": len(payload),
                    }
                }
            }
        }
    }
    json_bytes = json.dumps(header_dict, separators=(",", ":")).encode("utf-8")
    pad_len = (4 - (len(json_bytes) % 4)) % 4
    padded_json = json_bytes + (b"\x00" * pad_len)
    header_payload_size = 4 + len(padded_json)
    header_data_size = 4 + header_payload_size
    prefix = struct.pack("<IIII", 4, header_data_size, header_payload_size, len(json_bytes))
    with open(asar_path, "wb") as fh:
        fh.write(prefix)
        fh.write(padded_json)
        fh.write(payload)


def _make_item(
    probe_id: str,
    status: str,
    summary: str,
    evidence_paths: list[str],
    rule_codes: list[str] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if status not in VALID_STATES:
        raise ValueError(f"非法状态: {status}")
    return {
        "id": probe_id,
        "status": status,
        "summary": summary,
        "rule_codes": list(rule_codes or []),
        "evidence_paths": evidence_paths,
        "details": details or {},
    }


def probe_p1_topology(
    dsh_root: Path,
    user_dot_dsh: Path,
    *,
    retired_paths: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    evidence = [str(dsh_root), str(user_dot_dsh)]
    codes: list[str] = []
    missing_dirs: list[str] = []
    if retired_paths is None:
        retired_paths = _retired_abs_paths(dsh_root)

    for sub in REQUIRED_ROOT_DIRS:
        sub_path = dsh_root / sub
        evidence.append(str(sub_path))
        if not sub_path.is_dir():
            missing_dirs.append(sub)
    if missing_dirs:
        codes.append("TOPOLOGY_DIR_MISSING")

    home_dir = dsh_root / "home"
    data_dir = dsh_root / ".dsh-data"
    broken_links: list[str] = []

    if not user_dot_dsh.exists() or not _is_link_or_junction(user_dot_dsh):
        broken_links.append(f"{user_dot_dsh} (not link/junction)")
    elif home_dir.is_dir() and _norm_real(user_dot_dsh) != _norm_real(home_dir):
        broken_links.append(f"{user_dot_dsh} -> {os.path.realpath(str(user_dot_dsh))} != {home_dir}")

    for name in DATA_JUNCTIONS:
        link_p = home_dir / name
        target_p = data_dir / name
        evidence.append(str(link_p))
        if not link_p.exists() or not _is_link_or_junction(link_p):
            broken_links.append(f"home/{name} (missing or not link/junction)")
        elif not target_p.is_dir() or _norm_real(link_p) != _norm_real(target_p):
            broken_links.append(f"home/{name} -> {os.path.realpath(str(link_p))} != {target_p}")

    if broken_links:
        codes.append("TOPOLOGY_LINK_BROKEN")

    existing_retired = [p for p in retired_paths if os.path.exists(p)]
    if existing_retired:
        codes.append("RETIRED_PATH_RESURRECTED")

    active_retired_refs: list[str] = []
    for cfg_rel in (
        Path("home/profiles/desktop/package.json"),
        Path("home/profiles/desktop/cordis.patch.yml"),
    ):
        cfg_p = dsh_root / cfg_rel
        if cfg_p.is_file():
            try:
                lines = cfg_p.read_text(encoding="utf-8").splitlines()
            except OSError:
                lines = []
            for lineno, line in enumerate(lines, start=1):
                stripped = line.lstrip()
                if stripped.startswith("#"):
                    continue
                for tok in _retired_ref_tokens(dsh_root):
                    if tok.lower() in stripped.lower():
                        active_retired_refs.append(f"{cfg_p}:{lineno} ({tok})")
    if active_retired_refs:
        codes.append("RETIRED_PATH_REFERENCED")

    details = {
        "dsh_root": str(dsh_root),
        "missing_dirs": missing_dirs,
        "broken_links": broken_links,
        "existing_retired_paths": existing_retired,
        "active_retired_refs": active_retired_refs,
    }
    if codes:
        return _make_item(
            "P1.topology",
            "red",
            f"拓扑或链接异常: {', '.join(codes)}",
            evidence,
            codes,
            details,
        )
    return _make_item(
        "P1.topology",
        "ok",
        "DSH-Home 五目录、.dsh 入口与 skills/memories/plugins 三条数据链接全部完好，零废止路径残留",
        evidence,
        [],
        details,
    )


def probe_p2_runtime_version(dsh_root: Path) -> tuple[dict[str, Any], str | None]:
    exe_path = dsh_root / "app" / "DeepSeek Harness.exe"
    asar_path = dsh_root / "app" / "resources" / "app.asar"
    evidence = [str(exe_path), str(asar_path)]
    codes: list[str] = []

    if not exe_path.is_file():
        codes.append("RUNTIME_EXE_MISSING")
    if not asar_path.is_file():
        codes.append("RUNTIME_ASAR_MISSING")
        return (
            _make_item(
                "P2.runtime_version",
                "red",
                f"运行时核心文件缺失: {', '.join(codes)}",
                evidence,
                codes,
                {"exe_exists": exe_path.is_file(), "asar_exists": False},
            ),
            None,
        )

    try:
        pkg = read_asar_dsh_package(asar_path)
    except Exception as exc:  # noqa: BLE001
        codes.append("RUNTIME_ASAR_CORRUPT")
        return (
            _make_item(
                "P2.runtime_version",
                "red",
                f"直读 app.asar 失败: {exc}",
                evidence,
                codes,
                {"error": str(exc)},
            ),
            None,
        )

    version = str(pkg.get("version") or "").strip()
    pkg_name = str(pkg.get("name") or "").strip()
    if not version:
        codes.append("RUNTIME_VERSION_EMPTY")

    details = {
        "version": version or None,
        "package_name": pkg_name or None,
        "exe_exists": exe_path.is_file(),
    }
    if codes:
        return (
            _make_item(
                "P2.runtime_version",
                "red",
                f"运行时校验失败: {', '.join(codes)}",
                evidence,
                codes,
                details,
            ),
            version or None,
        )
    return (
        _make_item(
            "P2.runtime_version",
            "ok",
            f"DeepSeek Harness.exe 存在，直读 app.asar 确认运行版本 = {version}",
            evidence,
            [],
            details,
        ),
        version,
    )


def _locate_dsh_source_tree(
    dsh_root: Path,
    runtime_version: str | None,
    src_override: Path | None = None,
) -> Path | None:
    req_rel_1 = Path("packages/boot/app-boot/src/profile.ts")
    req_rel_2 = Path("packages/preset/agent-preset-registry/src/definition.ts")

    candidates: list[Path] = []
    if src_override is not None:
        candidates.append(src_override)

    build_roots = [dsh_root.parent / "dsh-build"]
    for b_root in build_roots:
        if not b_root.is_dir():
            continue
        if runtime_version:
            candidates.append(b_root / f"src-{runtime_version}")
        src_dirs = sorted(
            (p for p in b_root.iterdir() if p.is_dir() and p.name.startswith("src-")),
            key=lambda p: p.name,
            reverse=True,
        )
        candidates.extend(src_dirs)

    candidates.append(dsh_root / "checkout")

    for cand in candidates:
        if (cand / req_rel_1).is_file() and (cand / req_rel_2).is_file():
            return cand.resolve()
    return None


def probe_p3_profile_and_preset(
    dsh_root: Path,
    preset_id: str,
    runtime_version: str | None,
    *,
    electron_exe_override: Path | None = None,
    dsh_src_override: Path | None = None,
    install_anchor_override: Path | None = None,
) -> tuple[dict[str, Any], bool]:
    profile_dir = dsh_root / "home" / "profiles" / "desktop"
    patch_file = profile_dir / "cordis.patch.yml"
    manifest_file = profile_dir / "package.json"
    exe_path = electron_exe_override or (dsh_root / "app" / "DeepSeek Harness.exe")
    install_anchor = install_anchor_override or (
        dsh_root / "app" / "resources" / "app.asar" / "dsh" / "package.json"
    )
    src_tree = _locate_dsh_source_tree(dsh_root, runtime_version, dsh_src_override)

    evidence = [str(manifest_file), str(patch_file)]
    if src_tree:
        evidence.append(str(src_tree / "packages/boot/app-boot/src/profile.ts"))
        evidence.append(str(src_tree / "packages/preset/agent-preset-registry/src/definition.ts"))

    if not profile_dir.is_dir() or not manifest_file.is_file():
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "red",
                "profiles/desktop 或其 package.json 不存在",
                evidence,
                ["PROFILE_DESKTOP_MISSING"],
            ),
            False,
        )
    if not exe_path.is_file():
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "unjudgeable",
                f"未找到可执行宿主 {exe_path}，无法运行官方准入函数",
                evidence,
                ["HOST_RUNNER_UNAVAILABLE"],
            ),
            False,
        )
    if src_tree is None:
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "unjudgeable",
                "未定位到包含 profile.ts 与 definition.ts 的 DSH 源码树",
                evidence,
                ["DSH_SOURCE_TREE_UNAVAILABLE"],
            ),
            False,
        )

    profile_ts_uri = (src_tree / "packages/boot/app-boot/src/profile.ts").resolve().as_uri()
    definition_ts_uri = (
        src_tree / "packages/preset/agent-preset-registry/src/definition.ts"
    ).resolve().as_uri()

    esm_script = f"""
import {{ loadProfileDirectory, composeEntries }} from {json.dumps(profile_ts_uri)};
import {{ entryListProblem }} from {json.dumps(definition_ts_uri)};

const profileDir = {json.dumps(str(profile_dir.resolve()))};
const installAnchor = {json.dumps(str(install_anchor))};
const targetPresetId = {json.dumps(preset_id)};
const forbiddenGlobals = new Set({json.dumps(list(FORBIDDEN_PRESET_GLOBALS))});
const builtinOrders = new Set({json.dumps(list(BUILTIN_PRESET_ORDERS_030))});

const profile = loadProfileDirectory('dsh', profileDir, installAnchor);
const composeWarnings = [];
const layers = [...profile.layers.map(l => l.patches), profile.patches];
const composed = composeEntries(layers, msg => composeWarnings.push(msg));
const composedProblem = entryListProblem(composed) ?? null;

const bareIdIssues = [];
const includeIssues = [];

const inspectPatchList = (patches, sourceLabel) => {{
  for (let i = 0; i < (patches || []).length; i++) {{
    const p = patches[i];
    if (!p || typeof p !== 'object') continue;
    const keys = Object.keys(p);
    if (p.id && !p.name && !p.insert) {{
      if (p.id === 'superfish' || keys.every(k => k === 'id')) {{
        bareIdIssues.push(`${{sourceLabel}}#patch[${{i + 1}}]: bare id "${{p.id}}" without name`);
      }}
    }}
    const walkInsert = (rows, pathLabel) => {{
      for (let j = 0; j < (rows || []).length; j++) {{
        const row = rows[j];
        if (!row || typeof row !== 'object') continue;
        const rName = typeof row.name === 'string' ? row.name : '';
        if (!rName) {{
          bareIdIssues.push(`${{pathLabel}}/row[${{j + 1}}](id=${{row.id ?? 'none'}}): missing plugin name`);
        }}
        if (rName === 'cordis:include' || rName === '@deepseek-ai/cordis-plugin-include') {{
          includeIssues.push(`${{pathLabel}}/row[${{j + 1}}](id=${{row.id ?? 'none'}}): uses ${{rName}}`);
        }}
        if (Array.isArray(row.config)) walkInsert(row.config, `${{pathLabel}}/${{row.id || rName || j}}`);
        if (Array.isArray(row.config?.plugins)) walkInsert(row.config.plugins, `${{pathLabel}}/${{row.id || rName || j}}.plugins`);
      }}
    }};
    if (Array.isArray(p.insert)) walkInsert(p.insert, `${{sourceLabel}}#patch[${{i + 1}}].insert`);
  }}
}};

for (const layer of profile.layers) {{
  inspectPatchList(layer.patches, `bundle:${{layer.packageName}}`);
}}
inspectPatchList(profile.patches, 'profile:cordis.patch.yml');

const presetRow = composed.find(
  e => e && (e.id === `preset-${{targetPresetId}}` || e.config?.id === targetPresetId)
) ?? null;

let presetFound = false;
let presetDisabled = null;
let presetEntryProblem = null;
let personaCount = 0;
const duplicateGlobals = [];

let presetOrder = null;
let presetOrderCollision = false;
let toolGoalFound = false;
let toolGoalBlockedThreshold = null;
let toolJobsFound = false;
let toolJobsMaxConsecutiveWakes = null;
let toolJobsInlineOutputBytes = null;
let toolSessionControlMounted = false;

if (presetRow) {{
  presetFound = true;
  presetDisabled = presetRow.disabled === true;
  presetOrder = typeof presetRow.config?.order === 'number' ? presetRow.config.order : null;
  presetOrderCollision = presetOrder !== null && builtinOrders.has(presetOrder);
  const plugins = presetRow.config?.plugins;
  presetEntryProblem = entryListProblem(plugins) ?? null;
  const walkPresetPlugins = (rows) => {{
    for (const r of rows || []) {{
      if (!r || typeof r !== 'object') continue;
      if (r.name === '@deepseek-ai/dsh-persona') personaCount += 1;
      if (typeof r.name === 'string' && forbiddenGlobals.has(r.name)) duplicateGlobals.push(r.name);
      if (typeof r.id === 'string' && forbiddenGlobals.has(r.id)) duplicateGlobals.push(r.id);
      if (r.name === 'cordis:include' || r.name === '@deepseek-ai/cordis-plugin-include') {{
        includeIssues.push(`preset:${{targetPresetId}} plugin uses ${{r.name}}`);
      }}
      if (r.id === 'tool-goal' || r.name === '@deepseek-ai/dsh-tool-goal') {{
        toolGoalFound = true;
        if (r.config && typeof r.config === 'object' && typeof r.config.blockedAfterConsecutiveRounds === 'number') {{
          toolGoalBlockedThreshold = r.config.blockedAfterConsecutiveRounds;
        }}
      }}
      if (r.id === 'tool-jobs' || r.name === '@deepseek-ai/dsh-tool-jobs') {{
        toolJobsFound = true;
        if (r.config && typeof r.config === 'object') {{
          if (typeof r.config.maxConsecutiveWakes === 'number') {{
            toolJobsMaxConsecutiveWakes = r.config.maxConsecutiveWakes;
          }}
          if (typeof r.config.inlineOutputBytes === 'number') {{
            toolJobsInlineOutputBytes = r.config.inlineOutputBytes;
          }}
        }}
      }}
      if ((r.id === 'tool-session-control' || r.name === '@deepseek-ai/dsh-tool-session-control') && r.disabled !== true) {{
        toolSessionControlMounted = true;
      }}
      if ((r.group === true || r.name === 'cordis:group' || r.name === '@deepseek-ai/cordis-plugin-group') && Array.isArray(r.config)) {{
        walkPresetPlugins(r.config);
      }}
    }}
  }};
  if (Array.isArray(plugins)) walkPresetPlugins(plugins);
}}

const out = {{
  sourceTree: {json.dumps(str(src_tree))},
  layerCount: profile.layers.length,
  skippedBundles: profile.skippedBundles,
  composedCount: composed.length,
  composeWarnings,
  composedProblem,
  bareIdIssues,
  includeIssues,
  presetFound,
  presetRowId: presetRow?.id ?? null,
  presetDisabled,
  presetEntryProblem,
  personaCount,
  duplicateGlobals,
  presetOrder,
  presetOrderCollision,
  toolGoalFound,
  toolGoalBlockedThreshold,
  toolJobsFound,
  toolJobsMaxConsecutiveWakes,
  toolJobsInlineOutputBytes,
  toolSessionControlMounted,
}};
process.stdout.write(JSON.stringify(out) + '\\n');
"""

    env = dict(os.environ)
    env["ELECTRON_RUN_AS_NODE"] = "1"
    try:
        proc = subprocess.run(
            [str(exe_path), "--experimental-transform-types", "-e", esm_script],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "red",
                f"执行官方准入脚本异常: {exc}",
                evidence,
                ["PROFILE_LOAD_EXEC_ERROR"],
            ),
            False,
        )

    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or "").strip()[-600:]
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "red",
                f"loadProfileDirectory / composeEntries 抛出错误 (exit={proc.returncode}): {err_tail}",
                evidence,
                ["PROFILE_LOAD_FAILED"],
                {"returncode": proc.returncode, "stderr": err_tail},
            ),
            False,
        )

    json_lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip().startswith("{")]
    if not json_lines:
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "red",
                "官方准入脚本未返回有效 JSON 结果",
                evidence,
                ["PROFILE_OUTPUT_INVALID"],
                {"stdout": proc.stdout, "stderr": proc.stderr},
            ),
            False,
        )

    data = json.loads(json_lines[-1])
    red_codes: list[str] = []
    warn_codes: list[str] = []
    warn_notes: list[str] = []

    if data.get("skippedBundles"):
        red_codes.append("SKIPPED_BUNDLES_PRESENT")
    if data.get("bareIdIssues") or data.get("composedProblem"):
        red_codes.append("BARE_ID_WITHOUT_NAME")
    if data.get("includeIssues"):
        red_codes.append("CORDIS_INCLUDE_FORBIDDEN")
    if not data.get("presetFound"):
        red_codes.append("PRESET_NOT_FOUND")
    else:
        if data.get("presetDisabled") is True:
            red_codes.append("PRESET_DISABLED")
        if data.get("presetEntryProblem") is not None:
            red_codes.append("PRESET_ENTRY_LIST_PROBLEM")
        if data.get("personaCount") != 1:
            red_codes.append("PERSONA_COUNT_INVALID")
        if data.get("duplicateGlobals"):
            red_codes.append("DUPLICATE_GLOBAL_PLUGIN_IN_PRESET")

        # 0.3.0 预设健康细项校验（重点面向 super-agent-pm）
        if preset_id == "super-agent-pm":
            tg_threshold = data.get("toolGoalBlockedThreshold")
            if (not data.get("toolGoalFound")) or (
                not isinstance(tg_threshold, int) or tg_threshold < MIN_TOOL_GOAL_BLOCKED_ROUNDS
            ):
                warn_codes.append("TOOL_GOAL_BLOCKED_THRESHOLD_LOW")
                warn_notes.append(
                    f"tool-goal 未显式配置 blockedAfterConsecutiveRounds >= {MIN_TOOL_GOAL_BLOCKED_ROUNDS} "
                    f"(当前: {tg_threshold}，缺省会退化为 3)"
                )

            if data.get("presetOrderCollision"):
                warn_codes.append("PRESET_ORDER_COLLISION")
                warn_notes.append(
                    f"preset order={data.get('presetOrder')} 与 0.3.0 内置预设 "
                    f"standard(1)/chat(2)/ptc(3)/minimal(4)/cordis(5) 撞号"
                )

            tj_wakes = data.get("toolJobsMaxConsecutiveWakes")
            tj_inline = data.get("toolJobsInlineOutputBytes")
            if (not data.get("toolJobsFound")) or tj_wakes is None or tj_inline is None:
                warn_codes.append("TOOL_JOBS_030_CONFIG_INCOMPLETE")
                warn_notes.append(
                    f"tool-jobs 缺少 0.3.0 推荐键 maxConsecutiveWakes/inlineOutputBytes "
                    f"(当前: maxConsecutiveWakes={tj_wakes}, inlineOutputBytes={tj_inline})"
                )

    if data.get("composeWarnings"):
        warn_codes.append("COMPOSE_PATCH_WARNING")
        warn_notes.append(f"合成期非致命提示: {'; '.join(data['composeWarnings'])}")

    data["preset_health_warnings"] = warn_notes
    data["preset_health_warn_codes"] = warn_codes

    if red_codes:
        return (
            _make_item(
                "P3.profile_and_preset_admission",
                "red",
                f"Profile/Preset 官方准入检查未通过: {', '.join(red_codes)}",
                evidence,
                red_codes,
                data,
            ),
            bool(data.get("presetFound")),
        )

    sc_label = "已挂载" if data.get("toolSessionControlMounted") else "未挂载"
    status = "warn" if warn_codes else "ok"
    summary = (
        f"官方 loadProfileDirectory + composeEntries + entryListProblem 通过（源码树: {src_tree.name}）："
        f"合成 {data.get('composedCount')} 行，预设 '{preset_id}' 在册激活、order={data.get('presetOrder')}、"
        f"persona=1、tool-goal threshold={data.get('toolGoalBlockedThreshold')}、"
        f"tool-session-control={sc_label}"
    )
    if warn_notes:
        summary += f" | 告警: {'; '.join(warn_notes)}"
    return (
        _make_item(
            "P3.profile_and_preset_admission",
            status,
            summary,
            evidence,
            warn_codes,
            data,
        ),
        bool(data.get("presetFound")),
    )


def probe_p4_de_session_bridge(
    dsh_root: Path,
    preset_id: str,
    preset_registered: bool,
) -> dict[str, Any]:
    presets_root = dsh_root / "home" / ".agent-presets"
    target_bridge = presets_root / preset_id
    evidence = [str(presets_root), str(target_bridge)]

    existing_bridges: list[str] = []
    if presets_root.is_dir():
        existing_bridges = sorted(p.name for p in presets_root.iterdir() if p.is_dir())

    details = {
        "target_preset_id": preset_id,
        "bridge_exists": target_bridge.is_dir(),
        "available_bridges": existing_bridges,
        "preset_registered_in_profile": preset_registered,
    }
    if not target_bridge.is_dir():
        return _make_item(
            "P4.de_session_bridge",
            "red",
            (
                f"缺少桥接目录 {target_bridge}：de_session(spawn, agentPreset='{preset_id}') "
                f"会被 dsh-hive 目录白名单拒绝"
            ),
            evidence,
            ["MISSING_DE_SESSION_PRESET_BRIDGE"],
            details,
        )
    return _make_item(
        "P4.de_session_bridge",
        "ok",
        f"桥接目录 home/.agent-presets/{preset_id} 就绪（当前已桥接预设: {existing_bridges}）",
        evidence,
        [],
        details,
    )


def probe_p5_collab_plane(dsh_root: Path) -> dict[str, Any]:
    plugin_state_path = dsh_root / ".dsh-data" / "memories" / "plugin-state.json"
    if not plugin_state_path.is_file():
        alt = dsh_root / "home" / "memories" / "plugin-state.json"
        if alt.is_file():
            plugin_state_path = alt
    takeover_path = dsh_root / "home" / "profiles" / "desktop" / "data" / "role-takeover.json"
    evidence = [str(plugin_state_path), str(takeover_path)]

    codes: list[str] = []
    if not plugin_state_path.is_file():
        return _make_item(
            "P5.collab_plane",
            "red",
            f"缺少协同运行期状态文件: {plugin_state_path}",
            evidence,
            ["PLUGIN_STATE_MISSING"],
        )
    if not takeover_path.is_file():
        return _make_item(
            "P5.collab_plane",
            "red",
            f"缺少角色接管证据文件: {takeover_path}",
            evidence,
            ["ROLE_TAKEOVER_MISSING"],
        )

    try:
        pstate = json.loads(plugin_state_path.read_text(encoding="utf-8"))
        takeover = json.loads(takeover_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return _make_item(
            "P5.collab_plane",
            "red",
            f"解析协同配置 JSON 失败: {exc}",
            evidence,
            ["COLLAB_JSON_CORRUPT"],
        )

    gate = pstate.get("writeScopeGate")
    if gate is None:
        gate = "enforce" if pstate.get("wsCoordEnforceWrite") is True else "warn"
    max_concurrent = pstate.get("teamMaxConcurrent")
    broadcast_enabled = bool(pstate.get("broadcastEnabled", False))
    session_enabled = bool(pstate.get("sessionEnabled", False))
    ws_coord_enabled = bool(pstate.get("wsCoordEnabled", False))

    is_takeover = takeover.get("takeover") is True
    hive_takeover = takeover.get("hiveTakeover") is True
    registered_roles = takeover.get("registered") if isinstance(takeover.get("registered"), list) else []

    if is_takeover and len(registered_roles) < 8:
        codes.append("ROLE_TAKEOVER_INCOMPLETE")
        return _make_item(
            "P5.collab_plane",
            "red",
            f"roleToolTakeover 已开启但仅注册 {len(registered_roles)}/8 个角色工具 (reason={takeover.get('reason')})",
            evidence,
            codes,
            {"writeScopeGate": gate, "roleTakeover": takeover},
        )

    role_owner = (
        "dsh-superfish (delegating to dsh-hive factory)"
        if (is_takeover and hive_takeover)
        else ("dsh-superfish" if is_takeover else "dsh-hive")
    )

    status = "ok"
    notes: list[str] = []
    if gate == "enforce":
        status = "warn"
        codes.append("WRITE_SCOPE_GATE_ENFORCE_SHORT_ID_RISK")
        notes.append("writeScopeGate=enforce 存在 8 位父会话短署名不匹配误杀合法子代理写盘风险，建议保持 warn")
    elif gate != "warn":
        status = "warn"
        codes.append("WRITE_SCOPE_GATE_NON_WARN")
        notes.append(f"writeScopeGate={gate}（标准推荐值为 warn 配合双轨软锁）")

    if not (broadcast_enabled and session_enabled and ws_coord_enabled):
        status = "warn"
        codes.append("COLLAB_SUBMODULE_DISABLED")
        notes.append(
            f"部分协同开关未开启(broadcast={broadcast_enabled}, session={session_enabled}, wsCoord={ws_coord_enabled})"
        )

    handshake_protocol = "de_broadcast(send -> room:<id>) + de_session(wake) + wait 3~5s de_session(status==running)"
    details = {
        "writeScopeGate": gate,
        "teamMaxConcurrent": max_concurrent,
        "roleToolOwner": role_owner,
        "registeredRoleTools": registered_roles,
        "broadcastEnabled": broadcast_enabled,
        "sessionEnabled": session_enabled,
        "wsCoordEnabled": ws_coord_enabled,
        "broadcastHandshake": handshake_protocol,
        "notes": notes,
    }
    summary = (
        f"writeScopeGate={gate}, teamMaxConcurrent={max_concurrent}, "
        f"team_* 归属={role_owner} ({len(registered_roles)} 个在册)；"
        f"广播交接须走 room + wake + status 三步握手"
    )
    if notes:
        summary += f" | 提示: {'; '.join(notes)}"
    return _make_item("P5.collab_plane", status, summary, evidence, codes, details)


def _scan_secrets(text: str) -> list[str]:
    hits: list[str] = []
    scrubbed = re.sub(r"\bsha256\s*[:=]\s*[0-9a-fA-F]{32,64}\b", "sha256=<digest>", text, flags=re.IGNORECASE)
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(scrubbed):
            hits.append(label)
    return hits


def _parse_frontmatter(text: str) -> tuple[dict[str, str] | None, list[str], str]:
    """解析 YAML Frontmatter，返回 (顶层键值表, 顶层键顺序列表, 错误信息)。

    仅把无缩进的顶层键计入 top_keys，缩进子键（如 metadata 下的 schema/function_id/version）
    不误判为顶层非法键。
    """
    lines = text.split("\n")
    if not lines or lines[0] != "---":
        return None, [], "首行必须严格等于 '---'"
    end_idx = -1
    for idx in range(1, len(lines)):
        if lines[idx] == "---":
            end_idx = idx
            break
    if end_idx == -1:
        return None, [], "未找到闭合的 frontmatter '---'"
    fm: dict[str, str] = {}
    top_keys: list[str] = []
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            # 嵌套映射/列表子行（例如 metadata 下的字段）
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip()
        val = v.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        top_keys.append(key)
        fm[key] = val
    return fm, top_keys, ""


def probe_p6_skill_health(dsh_root: Path, skill_id: str) -> dict[str, Any]:
    skill_dir = dsh_root / "home" / "skills" / skill_id
    if not skill_dir.is_dir():
        alt = dsh_root / ".dsh-data" / "skills" / skill_id
        if alt.is_dir():
            skill_dir = alt
    skill_md = skill_dir / "SKILL.md"
    evidence = [str(skill_md)]
    codes: list[str] = []
    issues: list[str] = []

    if not skill_md.is_file():
        return _make_item(
            "P6.skill_health",
            "red",
            f"技能入口文件不存在: {skill_md}",
            evidence,
            ["SKILL_MD_MISSING"],
        )

    raw = skill_md.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        codes.append("SKILL_UTF8_BOM")
        issues.append("SKILL.md 首三字节含 UTF-8 BOM (EF BB BF)，会导致宿主静默丢弃整包技能")
    if b"\r" in raw:
        codes.append("SKILL_CRLF_LINE_ENDING")
        issues.append("SKILL.md 含 CR/CRLF 字节，必须为纯 LF")
    if not raw.strip():
        codes.append("SKILL_MD_EMPTY")
        issues.append("SKILL.md 内容为空")

    text = raw.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]

    secret_hits = _scan_secrets(text)
    if secret_hits:
        codes.append("SECRET_DETECTED_IN_SKILL")
        issues.append(f"SKILL.md 命中疑似明文凭证特征: {secret_hits}")

    fm, fm_top_keys, fm_err = _parse_frontmatter(text)
    if fm is None:
        codes.append("SKILL_FRONTMATTER_INVALID")
        issues.append(f"SKILL.md frontmatter 非法: {fm_err}")
    else:
        name_val = fm.get("name", "")
        if not SKILL_NAME_RE.match(name_val):
            codes.append("SKILL_INVALID_NAME")
            issues.append(f"frontmatter name '{name_val}' 不匹配 kebab-case 正则")
        forbidden_hit = [k for k in fm_top_keys if k in FORBIDDEN_SKILL_KEYS]
        if forbidden_hit:
            codes.append("SKILL_FORBIDDEN_CAMEL_KEY")
            issues.append(f"frontmatter 含禁用驼峰键: {forbidden_hit}")
        illegal_top_keys = [
            k for k in fm_top_keys if k not in ALLOWED_SKILL_TOP_KEYS and k not in FORBIDDEN_SKILL_KEYS
        ]
        if illegal_top_keys:
            codes.append("SKILL_ILLEGAL_TOP_KEY")
            issues.append(
                f"frontmatter 含超出 Codex 5 键白名单 (name/description/license/allowed-tools/metadata) 的顶层非法键: {illegal_top_keys}"
            )
        desc_val = fm.get("description", "")
        if not desc_val or len(desc_val) > 500:
            codes.append("SKILL_DESCRIPTION_LENGTH")
            issues.append(f"frontmatter description 长度异常 ({len(desc_val)}，须 1..500)")

    refs_dir = skill_dir / "references"
    checked_sffunction_files = 0
    checked_docs_list: list[str] = ["SKILL.md"]
    if refs_dir.is_dir():
        for yml_name in ("manifest.yml", "retrieval.yml"):
            yml_p = refs_dir / yml_name
            if yml_p.is_file():
                checked_sffunction_files += 1
                checked_docs_list.append(f"references/{yml_name}")
                evidence.append(str(yml_p))
                y_raw = yml_p.read_bytes()
                if y_raw.startswith(b"\xef\xbb\xbf") or b"\r" in y_raw:
                    codes.append("SFFUNCTION_ENCODING_INVALID")
                    issues.append(f"{yml_name} 含 BOM 或 CRLF")
                if not y_raw.strip():
                    codes.append("SFFUNCTION_EMPTY_DOC")
                    issues.append(f"{yml_name} 内容为空")
                y_txt = y_raw.decode("utf-8", errors="replace")
                if _scan_secrets(y_txt):
                    codes.append("SECRET_DETECTED_IN_SKILL")
                    issues.append(f"{yml_name} 命中疑似明文密钥")
                head_lines = [ln.strip() for ln in y_txt.splitlines()[:40]]
                schema_tags = [
                    ln.split(":", 1)[1].strip()
                    for ln in head_lines
                    if ln.startswith("schema:")
                ]
                if not schema_tags or schema_tags[0] != "sffunction@1":
                    codes.append("SFFUNCTION_SCHEMA_INVALID")
                    issues.append(f"{yml_name} 前 40 行缺少 'schema: sffunction@1'")

        proc_dir = refs_dir / "procedures"
        if proc_dir.is_dir():
            for md_p in sorted(proc_dir.glob("*.md")):
                checked_sffunction_files += 1
                checked_docs_list.append(f"references/procedures/{md_p.name}")
                evidence.append(str(md_p))
                p_raw = md_p.read_bytes()
                if p_raw.startswith(b"\xef\xbb\xbf") or b"\r" in p_raw:
                    codes.append("SFFUNCTION_ENCODING_INVALID")
                    issues.append(f"procedures/{md_p.name} 含 BOM 或 CRLF")
                if not p_raw.strip():
                    codes.append("SFFUNCTION_EMPTY_DOC")
                    issues.append(f"procedures/{md_p.name} 内容为空")
                if len(p_raw) >= 32768:
                    codes.append("PROCEDURE_TOO_LARGE")
                    issues.append(f"procedures/{md_p.name} 超过 32768 字节上限 ({len(p_raw)})")
                p_txt = p_raw.decode("utf-8", errors="replace")
                s_hits = _scan_secrets(p_txt)
                if s_hits:
                    codes.append("SECRET_DETECTED_IN_SKILL")
                    issues.append(f"procedures/{md_p.name} 命中疑似明文密钥: {s_hits}")
                steps = [int(m) for m in STEP_HEADING_RE.findall(p_txt)]
                expected_steps = list(range(1, len(steps) + 1))
                if not steps or steps != expected_steps:
                    codes.append("PROCEDURE_STEPS_NON_CONTIGUOUS")
                    issues.append(
                        f"procedures/{md_p.name} 的 '## Step N' 编号不连续: 实际={steps}, 期望={expected_steps or '[1..N]'}"
                    )
                else:
                    parts = STEP_HEADING_RE.split(p_txt)
                    for idx in range(1, len(parts), 2):
                        step_no = parts[idx]
                        step_body = parts[idx + 1] if idx + 1 < len(parts) else ""
                        for req_sub in ("### Instruction", "### Acceptance", "### Evidence Required"):
                            if req_sub not in step_body:
                                codes.append("PROCEDURE_STEP_SUBSECTIONS_MISSING")
                                issues.append(f"procedures/{md_p.name} Step {step_no} 缺少 '{req_sub}'")

        adapters_dir = refs_dir / "adapters"
        if adapters_dir.is_dir():
            for md_p in sorted(adapters_dir.glob("*.md")):
                checked_sffunction_files += 1
                checked_docs_list.append(f"references/adapters/{md_p.name}")
                evidence.append(str(md_p))
                ad_raw = md_p.read_bytes()
                if ad_raw.startswith(b"\xef\xbb\xbf") or b"\r" in ad_raw:
                    codes.append("SFFUNCTION_ENCODING_INVALID")
                    issues.append(f"adapters/{md_p.name} 含 BOM 或 CRLF")
                if not ad_raw.strip():
                    codes.append("SFFUNCTION_EMPTY_DOC")
                    issues.append(f"adapters/{md_p.name} 内容为空")
                ad_txt = ad_raw.decode("utf-8", errors="replace")
                ad_hits = _scan_secrets(ad_txt)
                if ad_hits:
                    codes.append("SECRET_DETECTED_IN_SKILL")
                    issues.append(f"adapters/{md_p.name} 命中疑似明文密钥: {ad_hits}")

        crit_dir = refs_dir / "criteria"
        if crit_dir.is_dir():
            for md_p in sorted(crit_dir.glob("*.md")):
                checked_sffunction_files += 1
                checked_docs_list.append(f"references/criteria/{md_p.name}")
                evidence.append(str(md_p))
                c_raw = md_p.read_bytes()
                if c_raw.startswith(b"\xef\xbb\xbf") or b"\r" in c_raw:
                    codes.append("SFFUNCTION_ENCODING_INVALID")
                    issues.append(f"criteria/{md_p.name} 含 BOM 或 CRLF")
                if not c_raw.strip():
                    codes.append("SFFUNCTION_EMPTY_DOC")
                    issues.append(f"criteria/{md_p.name} 内容为空")
                c_txt = c_raw.decode("utf-8", errors="replace")
                if _scan_secrets(c_txt):
                    codes.append("SECRET_DETECTED_IN_SKILL")
                    issues.append(f"criteria/{md_p.name} 命中疑似明文密钥")
                first_line = c_txt.splitlines()[0].strip() if c_txt.splitlines() else ""
                if not CRITERIA_OWNER_RE.match(first_line):
                    codes.append("CRITERIA_OWNER_HEADER_MISSING")
                    issues.append(f"criteria/{md_p.name} 首行缺少顶格 '归属: <principal>' 声明")

        cases_dir = refs_dir / "cases"
        if cases_dir.is_dir():
            for md_p in sorted(cases_dir.glob("*.md")):
                checked_sffunction_files += 1
                checked_docs_list.append(f"references/cases/{md_p.name}")
                evidence.append(str(md_p))
                cs_raw = md_p.read_bytes()
                if cs_raw.startswith(b"\xef\xbb\xbf") or b"\r" in cs_raw:
                    codes.append("SFFUNCTION_ENCODING_INVALID")
                    issues.append(f"cases/{md_p.name} 含 BOM 或 CRLF")
                if not cs_raw.strip():
                    codes.append("SFFUNCTION_EMPTY_DOC")
                    issues.append(f"cases/{md_p.name} 内容为空")
                cs_txt = cs_raw.decode("utf-8", errors="replace")
                cs_hits = _scan_secrets(cs_txt)
                if cs_hits:
                    codes.append("SECRET_DETECTED_IN_SKILL")
                    issues.append(f"cases/{md_p.name} 命中疑似明文密钥: {cs_hits}")

    # 扫描全部 scripts/*.py（无 UTF-8 BOM、纯 LF、合法 UTF-8、非空、零明文密钥）
    scripts_dir = skill_dir / "scripts"
    checked_scripts: list[str] = []
    if scripts_dir.is_dir():
        for py_p in sorted(scripts_dir.glob("*.py")):
            checked_scripts.append(py_p.name)
            evidence.append(str(py_p))
            py_raw = py_p.read_bytes()
            if py_raw.startswith(b"\xef\xbb\xbf") or b"\r" in py_raw:
                codes.append("SCRIPT_ENCODING_INVALID")
                issues.append(f"scripts/{py_p.name} 含 UTF-8 BOM 或 CR/CRLF 行尾（必须无 BOM + 纯 LF）")
            if not py_raw.strip():
                codes.append("SCRIPT_EMPTY")
                issues.append(f"scripts/{py_p.name} 内容为空")
            try:
                py_txt = py_raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                codes.append("SCRIPT_ENCODING_INVALID")
                issues.append(f"scripts/{py_p.name} 非合法 UTF-8 编码: {exc}")
                py_txt = None
            if py_txt is not None:
                py_secret_hits = _scan_secrets(py_txt)
                if py_secret_hits:
                    codes.append("SECRET_DETECTED_IN_SKILL")
                    issues.append(f"scripts/{py_p.name} 命中疑似明文密钥: {py_secret_hits}")

    total_docs_checked = 1 + checked_sffunction_files
    dedup_codes = list(dict.fromkeys(codes))
    details = {
        "skill_dir": str(skill_dir),
        "skill_md_bytes": len(raw),
        "sffunction_files_checked": checked_sffunction_files,
        "total_docs_checked": total_docs_checked,
        "docs_checked": checked_docs_list,
        "scripts_checked_count": len(checked_scripts),
        "scripts_checked": checked_scripts,
        "issues": issues,
    }
    if dedup_codes:
        return _make_item(
            "P6.skill_health",
            "red",
            f"技能包、sffunction@1 或 scripts 校验失败: {'; '.join(issues)}",
            evidence,
            dedup_codes,
            details,
        )
    return _make_item(
        "P6.skill_health",
        "ok",
        (
            f"技能 '{skill_id}' 共 {total_docs_checked} 个文档（SKILL.md + {checked_sffunction_files} 个 references）"
            f"与 {len(checked_scripts)} 个 scripts/*.py（{', '.join(checked_scripts) or '无'}）"
            f"均无 BOM、纯 LF、零明文密钥且通过结构校验"
        ),
        evidence,
        [],
        details,
    )


def probe_p7_live_process(dsh_root: Path, preset_id: str, *, sandbox_mode: bool = False) -> dict[str, Any]:
    exe_path = dsh_root / "app" / "DeepSeek Harness.exe"
    session_env_id = os.environ.get("DSH_SESSION_ID") or None
    running_pids: list[int] = []

    if not sandbox_mode and os.name == "nt":
        try:
            proc = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq DeepSeek Harness.exe", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                check=False,
            )
            for line in (proc.stdout or "").splitlines():
                if "DeepSeek Harness.exe" in line:
                    cols = [c.strip('"') for c in line.split('","')]
                    if len(cols) >= 2 and cols[1].isdigit():
                        running_pids.append(int(cols[1]))
        except Exception:  # noqa: BLE001
            pass

    verify_hint = (
        f"外部只读探针不伪造活进程 Cordis Loader 热重载完成态；若刚修改 cordis.patch.yml，"
        f"请在 DSH GUI 新建会话预设下拉框核验 '{preset_id}' 是否可见，或重启一次 DeepSeek Harness.exe 后生效。"
    )
    details = {
        "running_process_count": len(running_pids),
        "running_pids": running_pids,
        "ambient_dsh_session_id": session_env_id,
        "live_hmr_preset_table": "unjudgeable_without_authenticated_gui_rpc",
        "verification_hint": verify_hint,
    }
    return _make_item(
        "P7.live_process",
        "unjudgeable",
        (
            f"检测到 DeepSeek Harness.exe 进程数={len(running_pids)}；"
            f"活进程内存预设热重载态未经受控 RPC 抽查，诚实标为 unjudgeable（{verify_hint}）"
        ),
        [str(exe_path)],
        ["LIVE_HMR_STATE_UNPROBED"],
        details,
    )


def _is_dir_writable_probe(dir_path: Path) -> bool:
    try:
        if not dir_path.is_dir():
            return False
        norm_p = str(dir_path.resolve()).lower()
        if "\\program files" in norm_p or "\\windows\\" in norm_p or "app.asar" in norm_p:
            return False
        fd, tmp_p = tempfile.mkstemp(prefix=".dsh_pm_write_probe_", dir=str(dir_path))
        os.close(fd)
        os.unlink(tmp_p)
        return True
    except OSError:
        return False


def _detect_powershell_version() -> str | None:
    if os.name != "nt":
        return None
    for exe in ("powershell", "pwsh"):
        found = shutil.which(exe)
        if not found:
            continue
        try:
            proc = subprocess.run(
                [found, "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                check=False,
            )
            ver = (proc.stdout or "").strip().splitlines()
            if proc.returncode == 0 and ver:
                return ver[0].strip()
        except Exception:  # noqa: BLE001
            continue
    return None


def _detect_lark_cli() -> str | None:
    found = shutil.which("lark-cli")
    if found:
        return found
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    env_lark = os.environ.get("LARK_CLI_PATH", "").strip()
    if env_lark and Path(env_lark).is_file():
        return env_lark
    candidates = [
        home / ".local" / "bin" / "lark-cli.exe",
        home / ".local" / "bin" / "lark-cli",
        home / "AppData" / "Roaming" / "npm" / "lark-cli.cmd",
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def probe_p8_env_pitfalls(
    *,
    sandbox_mode: bool = False,
    env_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """事前环境坑自检（PowerShell 5.1 / ELECTRON_RUN_AS_NODE / lark-cli / Python）。"""
    py_exe = sys.executable
    py_ver = sys.version.split()[0]
    evidence = [py_exe]
    warn_codes: list[str] = []
    warnings: list[str] = []

    mock_env: dict[str, Any] | None = env_override
    if mock_env is None and sandbox_mode:
        mock_env = {
            "powershell_version": "7.4.0 (sandbox)",
            "electron_run_as_node": None,
            "lark_cli_path": None,
            "lark_cli_dir_writable": None,
        }

    ps_ver = mock_env.get("powershell_version") if mock_env is not None else _detect_powershell_version()
    if ps_ver and ps_ver.startswith("5."):
        warn_codes.append("PS51_UTF8_AND_REDIR_PITFALL")
        warnings.append(
            f"默认 PowerShell={ps_ver} (5.1)：含 < / > 的脚本必先落 .mjs/.py 文件，"
            f"禁 Get-Content 计 UTF-8 行数，.ps1 必留 UTF-8 BOM"
        )

    electron_node = (
        mock_env.get("electron_run_as_node")
        if mock_env is not None
        else os.environ.get("ELECTRON_RUN_AS_NODE")
    )
    if electron_node:
        warn_codes.append("ELECTRON_RUN_AS_NODE_SET")
        warnings.append(
            f"环境变量 ELECTRON_RUN_AS_NODE={electron_node!r} 滞留：启动外部 Electron GUI 程序前必须彻底删除该变量（置空不保险）"
        )

    lark_path = mock_env.get("lark_cli_path") if mock_env is not None else _detect_lark_cli()
    lark_writable: bool | None = None
    if lark_path:
        evidence.append(lark_path)
        lark_dir = Path(lark_path).resolve().parent
        if mock_env is not None and mock_env.get("lark_cli_dir_writable") is not None:
            lark_writable = bool(mock_env.get("lark_cli_dir_writable"))
        else:
            lark_writable = _is_dir_writable_probe(lark_dir)
        if not lark_writable:
            warn_codes.append("LARK_CLI_READONLY_DIR")
            warnings.append(
                f"lark-cli 位于受限/只读目录 ({lark_dir})：若遇 token 锁冲突请先迁至可写目录或按既定规程执行"
            )

    details = {
        "python_executable": py_exe,
        "python_version": py_ver,
        "powershell_version": ps_ver,
        "electron_run_as_node": electron_node,
        "lark_cli_path": lark_path,
        "lark_cli_dir_writable": lark_writable,
        "warnings": warnings,
    }
    lark_desc = f"{lark_path} (writable={lark_writable})" if lark_path else "未安装"
    summary = (
        f"Python={py_ver} ({py_exe}) | PowerShell={ps_ver or 'N/A'} | "
        f"ELECTRON_RUN_AS_NODE={electron_node or 'unset'} | lark-cli={lark_desc}"
    )
    if warnings:
        summary += f" | 事前避坑提示: {'; '.join(warnings)}"
    return _make_item(
        "P8.env_pitfalls",
        "warn" if warn_codes else "ok",
        summary,
        evidence,
        warn_codes,
        details,
    )


def run_probe(
    *,
    dsh_home: str | None = None,
    preset_id: str = "super-agent-pm",
    skill_id: str = "super-agent-pm",
    user_dot_dsh_override: Path | None = None,
    electron_exe_override: Path | None = None,
    dsh_src_override: Path | None = None,
    install_anchor_override: Path | None = None,
    retired_paths_override: tuple[str, ...] | None = None,
    sandbox_mode: bool = False,
    p8_env_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    dsh_root, auto_dot_dsh = resolve_dsh_root(dsh_home)
    user_dot_dsh = user_dot_dsh_override or auto_dot_dsh

    p1 = probe_p1_topology(
        dsh_root,
        user_dot_dsh,
        retired_paths=retired_paths_override,
    )
    p2, runtime_ver = probe_p2_runtime_version(dsh_root)
    p3, preset_registered = probe_p3_profile_and_preset(
        dsh_root,
        preset_id,
        runtime_ver,
        electron_exe_override=electron_exe_override,
        dsh_src_override=dsh_src_override,
        install_anchor_override=install_anchor_override,
    )
    p4 = probe_p4_de_session_bridge(dsh_root, preset_id, preset_registered)
    p5 = probe_p5_collab_plane(dsh_root)
    p6 = probe_p6_skill_health(dsh_root, skill_id)
    p7 = probe_p7_live_process(dsh_root, preset_id, sandbox_mode=sandbox_mode)
    p8 = probe_p8_env_pitfalls(sandbox_mode=sandbox_mode, env_override=p8_env_override)

    items = [p1, p2, p3, p4, p5, p6, p7, p8]
    counts = {st: sum(1 for it in items if it["status"] == st) for st in VALID_STATES}
    red_codes = [code for it in items for code in it["rule_codes"] if it["status"] == "red"]
    warn_codes = [code for it in items for code in it["rule_codes"] if it["status"] == "warn"]
    all_codes = [code for it in items for code in it["rule_codes"]]

    gate_mode = p5.get("details", {}).get("writeScopeGate", "unknown")
    capability = (
        "dsh-native-l3-full"
        if (p1["status"] != "red" and p2["status"] != "red" and p3["status"] != "red")
        else "degraded-or-broken"
    )
    enforcement = (
        f"advisory-dual-soft-lock (writeScopeGate={gate_mode})"
        if gate_mode in ("warn", "off", "enforce")
        else "unknown"
    )
    effective = "ready" if counts["red"] == 0 else "blocked"

    cannot_do = [
        "writeScopeGate=warn 下软锁不强制阻断底层 shell/进程写文件——并发多写者必须靠 scope_guard.py 派前锁账本 + Mandate 物理切分写面或独立 git worktree 隔离",
        "de_broadcast 发送房间消息不会自动唤醒 idle 会话——必须走 room:<id> + de_session(wake) + 3~5s de_session(status) 三步握手",
        "stdio MCP 单子进程跨会话共享且环境变量经 scrubbedParentEnv 清洗——有状态外部工具严禁无隔离并发混调",
        "外部 CLI 探针不冒充活进程内存热重载确认——刚改完 cordis.patch.yml 须在 GUI 预设列表核验或重启桌面端",
    ]

    return {
        "schema": SCHEMA_VERSION,
        "as_of": _now_iso(),
        "dsh_root": str(dsh_root),
        "runtime_version": runtime_ver,
        "target_preset_id": preset_id,
        "target_skill_id": skill_id,
        "boundary": {
            "capability": capability,
            "enforcement": enforcement,
            "effective": effective,
            "cannot_do": cannot_do,
        },
        "counts": counts,
        "red_rule_codes": red_codes,
        "warn_rule_codes": warn_codes,
        "all_rule_codes": all_codes,
        "ok": counts["red"] == 0,
        "probes": items,
    }


def format_human_report(report: dict[str, Any]) -> str:
    b = report["boundary"]
    c = report["counts"]
    lines = [
        f"=== DSH Super Agent PM 实况探针 ({report['as_of']}) ===",
        f"DSH 根目录: {report['dsh_root']} | 运行时版本: {report['runtime_version'] or 'unknown'} | 技能: {report['target_skill_id']}",
        f"三维边界  : capability={b['capability']} | enforcement={b['enforcement']} | effective={b['effective']}",
        f"探针统计  : ok={c['ok']}, warn={c['warn']}, unjudgeable={c['unjudgeable']}, red={c['red']}",
        "------------------------------------------------------------",
    ]
    for item in report["probes"]:
        tag = item["status"].upper().ljust(11)
        code_str = f" [{', '.join(item['rule_codes'])}]" if item["rule_codes"] else ""
        lines.append(f"[{tag}] {item['id']}: {item['summary']}{code_str}")
        if item["evidence_paths"]:
            lines.append(f"              evidence: {item['evidence_paths'][0]}")
    lines.append("------------------------------------------------------------")
    lines.append("本次部署明确边界（不能指望宿主自动代劳的事）：")
    for idx, lim in enumerate(b["cannot_do"], start=1):
        lines.append(f"  {idx}. {lim}")
    return "\n".join(lines)


def _populate_compliant_sandbox(
    case_dir: Path,
    *,
    preset_id: str = "super-agent-pm",
    skill_id: str = "super-agent-pm",
    runtime_version: str = "0.3.0-alpha.1",
) -> tuple[Path, Path, Path]:
    """在沙箱目录内建立完整最小合规 DSH-Home 0.3.0 + super-agent-pm（11 文档 + 5 脚本）夹具。"""
    dsh_root = case_dir / "DSH-Home"
    for sub in REQUIRED_ROOT_DIRS:
        (dsh_root / sub).mkdir(parents=True, exist_ok=True)

    for j_name in DATA_JUNCTIONS:
        target = dsh_root / ".dsh-data" / j_name
        target.mkdir(parents=True, exist_ok=True)
        _create_dir_link(target, dsh_root / "home" / j_name)

    fake_user = case_dir / "user_home"
    fake_user.mkdir(parents=True, exist_ok=True)
    user_dot_dsh = fake_user / ".dsh"
    _create_dir_link(dsh_root / "home", user_dot_dsh)

    exe_stub = dsh_root / "app" / "DeepSeek Harness.exe"
    exe_stub.write_bytes(b"MZ-sandbox-stub")
    build_minimal_asar(
        dsh_root / "app" / "resources" / "app.asar",
        {"name": "@deepseek-ai/dsh-desktop-runtime", "version": runtime_version},
    )

    anchor_pkg = case_dir / "anchor-package.json"
    anchor_pkg.write_text(
        json.dumps({"name": "@deepseek-ai/dsh-desktop-runtime", "version": runtime_version}) + "\n",
        encoding="utf-8",
    )

    profile_dir = dsh_root / "home" / "profiles" / "desktop"
    (profile_dir / "data").mkdir(parents=True, exist_ok=True)
    (profile_dir / "package.json").write_text(
        json.dumps(
            {
                "name": "dsh-profile-desktop",
                "private": True,
                "dependencies": {},
                "dsh": {"profile": {"bundles": []}},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    patch_yaml = (
        "- insert:\n"
        f"    - id: preset-{preset_id}\n"
        "      name: '@deepseek-ai/dsh-agent-preset'\n"
        "      config:\n"
        f"        id: {preset_id}\n"
        "        name: Super Agent PM\n"
        "        order: 6\n"
        "        plugins:\n"
        "          - id: persona\n"
        "            name: '@deepseek-ai/dsh-persona'\n"
        "            config:\n"
        "              prefix: 'You are Super Agent PM.'\n"
        "          - id: tool-ask-user\n"
        "            name: '@deepseek-ai/dsh-tool-ask-user'\n"
        "          - id: tool-goal\n"
        "            name: '@deepseek-ai/dsh-tool-goal'\n"
        "            config:\n"
        "              blockedAfterConsecutiveRounds: 50\n"
        "          - id: tool-jobs\n"
        "            name: '@deepseek-ai/dsh-tool-jobs'\n"
        "            config:\n"
        "              waitTimeoutMs: 15000\n"
        "              maxWaitTimeoutMs: 15000\n"
        "              maxConsecutiveWakes: 8\n"
        "              inlineOutputBytes: 1024\n"
        "          - id: tool-session-control\n"
        "            name: '@deepseek-ai/dsh-tool-session-control'\n"
    )
    with open(profile_dir / "cordis.patch.yml", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(patch_yaml)

    (dsh_root / "home" / ".agent-presets" / preset_id).mkdir(parents=True, exist_ok=True)

    with open(
        dsh_root / ".dsh-data" / "memories" / "plugin-state.json",
        "w",
        encoding="utf-8",
        newline="\n",
    ) as fh:
        fh.write(
            json.dumps(
                {
                    "broadcastEnabled": True,
                    "sessionEnabled": True,
                    "wsCoordEnabled": True,
                    "writeScopeGate": "warn",
                    "teamMaxConcurrent": 999,
                },
                indent=2,
            )
            + "\n"
        )

    with open(profile_dir / "data" / "role-takeover.json", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(
            json.dumps(
                {
                    "takeover": True,
                    "hiveTakeover": True,
                    "registered": [
                        "team_product_manager",
                        "team_architect",
                        "team_engineer",
                        "team_qa",
                        "team_reviewer",
                        "team_security",
                        "team_release",
                        "team_retro",
                    ],
                    "reason": None,
                },
                indent=2,
            )
            + "\n"
        )

    skill_dir = dsh_root / ".dsh-data" / "skills" / skill_id
    (skill_dir / "references" / "procedures").mkdir(parents=True, exist_ok=True)
    (skill_dir / "references" / "adapters").mkdir(parents=True, exist_ok=True)
    (skill_dir / "references" / "criteria").mkdir(parents=True, exist_ok=True)
    (skill_dir / "references" / "cases").mkdir(parents=True, exist_ok=True)
    (skill_dir / "scripts").mkdir(parents=True, exist_ok=True)

    # 1. SKILL.md（显式覆盖 Codex 5 键白名单合法键）
    with open(skill_dir / "SKILL.md", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(
            "---\n"
            f"name: {skill_id}\n"
            'description: "通用大型项目总控与多智能体编排技能（Super Agent PM），内置 DSH 0.3.0 满血加速卡。"\n'
            "license: MIT\n"
            "metadata:\n"
            "  schema: sffunction@1\n"
            "  function_id: func_super_agent_pm\n"
            '  version: "2.0.0"\n'
            "---\n\n"
            "# Super Agent PM\n\n"
            "## Covers\n\n- 跨宿主大型项目四拓扑总控\n\n"
            "## Does Not Cover\n\n- 单人常规任务\n"
        )
    # 2-3. manifest.yml + retrieval.yml
    with open(skill_dir / "references" / "manifest.yml", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"schema: sffunction@1\nname: {skill_id}\nrole: lead\n")
    with open(skill_dir / "references" / "retrieval.yml", "w", encoding="utf-8", newline="\n") as fh:
        fh.write("schema: sffunction@1\nqueries:\n  - 通用大型项目总控 多智能体编排\n")

    # 4-8. procedures/00..04（5 篇）
    proc_names = (
        "00-host-self-assessment.md",
        "01-arsenal-and-routing.md",
        "02-mandate-and-communication.md",
        "03-pluggable-tools-and-topologies.md",
        "04-attention-and-verification.md",
    )
    for idx, pname in enumerate(proc_names):
        with open(
            skill_dir / "references" / "procedures" / pname,
            "w",
            encoding="utf-8",
            newline="\n",
        ) as fh:
            fh.write(
                f"# 规程 0{idx}\n\n"
                "## Step 1: 路由判定\n\n"
                "### Instruction\n\n先核验宿主与身份。\n\n"
                "### Acceptance\n\n档位清晰。\n\n"
                "### Evidence Required\n\n台账记录。\n\n"
                "## Step 2: 派工隔离\n\n"
                "### Instruction\n\n隔离写面。\n\n"
                "### Acceptance\n\n零重叠。\n\n"
                "### Evidence Required\n\n回执读数。\n"
            )

    # 9. adapters/dsh.md
    with open(
        skill_dir / "references" / "adapters" / "dsh.md",
        "w",
        encoding="utf-8",
        newline="\n",
    ) as fh:
        fh.write("# DSH 0.3.0 满血加速卡\n\n## A. DSH 原生长期层\n\n- 原生子代理与 Timeline 树。\n")

    # 10. criteria/pm-orchestration-gates.md
    with open(
        skill_dir / "references" / "criteria" / "pm-orchestration-gates.md",
        "w",
        encoding="utf-8",
        newline="\n",
    ) as fh:
        fh.write("归属: human:anyi\n\n# 硬判据门禁\n\n- 正向必绿，变异必红。\n")

    # 11. cases/battle-lessons.md
    with open(
        skill_dir / "references" / "cases" / "battle-lessons.md",
        "w",
        encoding="utf-8",
        newline="\n",
    ) as fh:
        fh.write("# 实战先例库\n\n## CASE-PM-01 [P0] 示例先例\n\n- **症状**：示例。\n")

    # 5 个 scripts/*.py
    for py_name in (
        "scope_guard.py",
        "mandate_envelope_check.py",
        "campaign_doc_check.py",
        "dsh_pm_probe.py",
        "ledger_check.py",
    ):
        with open(skill_dir / "scripts" / py_name, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f'#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n"""stub {py_name}"""\n')

    return dsh_root, user_dot_dsh, anchor_pkg


def run_selftest(*, as_json: bool = False) -> int:
    real_root, _ = resolve_dsh_root(None)
    real_exe = real_root / "app" / "DeepSeek Harness.exe"
    detected_ver: str | None = None
    real_asar = real_root / "app" / "resources" / "app.asar"
    if real_asar.is_file():
        try:
            detected_ver = str(read_asar_dsh_package(real_asar).get("version") or "").strip() or None
        except Exception:  # noqa: BLE001
            detected_ver = None
    real_src = _locate_dsh_source_tree(real_root, detected_ver or "0.3.0-alpha.1")
    if not real_exe.is_file() or real_src is None:
        msg = f"自检前置缺失：需要本机 {real_exe} 与 DSH 源码树以真实调用 loadProfileDirectory / entryListProblem"
        if as_json:
            print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
        else:
            print(f"[SELFTEST FAIL] {msg}", file=sys.stderr)
        return 1

    results: list[dict[str, Any]] = []
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="dsh_pm_probe_selftest_") as tmp:
        tmp_path = Path(tmp)

        def _exec_case(
            case_name: str,
            mutator: Any = None,
            *,
            p8_env_override: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            c_dir = tmp_path / case_name
            dsh_root, dot_dsh, anchor_pkg = _populate_compliant_sandbox(
                c_dir,
                preset_id="super-agent-pm",
                skill_id="super-agent-pm",
                runtime_version=detected_ver or "0.3.0-alpha.1",
            )
            if mutator is not None:
                mutator(dsh_root)
            return run_probe(
                dsh_home=str(dsh_root),
                preset_id="super-agent-pm",
                skill_id="super-agent-pm",
                user_dot_dsh_override=dot_dsh,
                electron_exe_override=real_exe,
                dsh_src_override=real_src,
                install_anchor_override=anchor_pkg,
                retired_paths_override=(),
                sandbox_mode=True,
                p8_env_override=p8_env_override,
            )

        # 0. 正向对照组（必须 0 red、0 warn，P6 精确扫描 11 文档 + 5 脚本，P8 返回 ok）
        ctrl = _exec_case("control_compliant")
        ctrl_p6 = next((p for p in ctrl["probes"] if p["id"] == "P6.skill_health"), None)
        ctrl_p8 = next((p for p in ctrl["probes"] if p["id"] == "P8.env_pitfalls"), None)
        ctrl_passed = (
            ctrl["ok"] is True
            and ctrl["counts"]["red"] == 0
            and ctrl["counts"]["warn"] == 0
            and ctrl_p6 is not None
            and ctrl_p6["status"] == "ok"
            and ctrl_p6["details"].get("total_docs_checked") == 11
            and ctrl_p6["details"].get("scripts_checked_count") == 5
            and ctrl_p8 is not None
            and ctrl_p8["status"] == "ok"
            and ctrl_p8["rule_codes"] == []
        )
        results.append(
            {
                "case": "C0_compliant_control",
                "expected": "red == 0, warn == 0, P6=11docs+5scripts, P8=ok (EXIT 0)",
                "actual_red": ctrl["counts"]["red"],
                "actual_warn": ctrl["counts"]["warn"],
                "codes": ctrl["red_rule_codes"] + ctrl["warn_rule_codes"],
                "passed": ctrl_passed,
            }
        )
        if not ctrl_passed:
            failures.append(
                f"对照组未全绿: red={ctrl['red_rule_codes']}, warn={ctrl['warn_rule_codes']}, "
                f"p6_docs={ctrl_p6['details'].get('total_docs_checked') if ctrl_p6 else None}, "
                f"p6_scripts={ctrl_p6['details'].get('scripts_checked_count') if ctrl_p6 else None}"
            )

        # 14 组单点坏输入变异（全面适配 super-agent-pm 目录结构）
        def mut_1_bom(root: Path) -> None:
            p = root / ".dsh-data" / "skills" / "super-agent-pm" / "SKILL.md"
            p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())

        def mut_2_camel_key(root: Path) -> None:
            p = root / ".dsh-data" / "skills" / "super-agent-pm" / "SKILL.md"
            txt = p.read_text(encoding="utf-8").replace(
                "name: super-agent-pm\n",
                "name: super-agent-pm\nuserInvocable: true\n",
                1,
            )
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        def mut_3_two_personas(root: Path) -> None:
            p = root / "home" / "profiles" / "desktop" / "cordis.patch.yml"
            extra = (
                "          - id: persona-second\n"
                "            name: '@deepseek-ai/dsh-persona'\n"
                "            config:\n"
                "              prefix: 'duplicate persona'\n"
            )
            with open(p, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(extra)

        def mut_4a_cordis_include(root: Path) -> None:
            p = root / "home" / "profiles" / "desktop" / "cordis.patch.yml"
            with open(p, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(
                    "- insert:\n"
                    "    - id: bad-include\n"
                    "      name: 'cordis:include'\n"
                    "      config:\n"
                    "        path: './other.yml'\n"
                )

        def mut_4b_bare_id_no_name(root: Path) -> None:
            p = root / "home" / "profiles" / "desktop" / "cordis.patch.yml"
            with open(p, "a", encoding="utf-8", newline="\n") as fh:
                fh.write("- insert:\n    - id: superfish\n      disabled: false\n")

        def mut_5_remove_bridge(root: Path) -> None:
            shutil.rmtree(root / "home" / ".agent-presets" / "super-agent-pm")

        def mut_6a_broken_step_seq(root: Path) -> None:
            p = (
                root
                / ".dsh-data"
                / "skills"
                / "super-agent-pm"
                / "references"
                / "procedures"
                / "01-arsenal-and-routing.md"
            )
            txt = p.read_text(encoding="utf-8").replace("## Step 2:", "## Step 3:", 1)
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        def mut_6b_fake_sk_secret(root: Path) -> None:
            p = (
                root
                / ".dsh-data"
                / "skills"
                / "super-agent-pm"
                / "references"
                / "adapters"
                / "dsh.md"
            )
            fake_sk = "sk-" + "FAKE0000TEST1111KEY2222DO3333NOTUSE"
            with open(p, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(f"\n示例密钥泄露: {fake_sk}\n")

        def mut_6c_cases_bom_or_crlf(root: Path) -> None:
            p = root / ".dsh-data" / "skills" / "super-agent-pm" / "references" / "cases" / "battle-lessons.md"
            p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes().replace(b"\n", b"\r\n"))

        def mut_7_tool_goal_missing_threshold(root: Path) -> None:
            p = root / "home" / "profiles" / "desktop" / "cordis.patch.yml"
            txt = p.read_text(encoding="utf-8").replace(
                "            config:\n              blockedAfterConsecutiveRounds: 50\n",
                "",
                1,
            )
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        def mut_8_preset_order_collision(root: Path) -> None:
            p = root / "home" / "profiles" / "desktop" / "cordis.patch.yml"
            txt = p.read_text(encoding="utf-8").replace("        order: 6\n", "        order: 5\n", 1)
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(txt)

        def mut_9_script_bom_crlf(root: Path) -> None:
            p = root / ".dsh-data" / "skills" / "super-agent-pm" / "scripts" / "ledger_check.py"
            p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes().replace(b"\n", b"\r\n"))

        mutations: list[tuple[str, str, tuple[str, ...], Any, dict[str, Any] | None]] = [
            ("M1_skill_utf8_bom", "red", ("SKILL_UTF8_BOM",), mut_1_bom, None),
            ("M2_skill_forbidden_camel_key", "red", ("SKILL_FORBIDDEN_CAMEL_KEY",), mut_2_camel_key, None),
            ("M3_preset_double_persona", "red", ("PERSONA_COUNT_INVALID",), mut_3_two_personas, None),
            ("M4a_cordis_include_in_patch", "red", ("CORDIS_INCLUDE_FORBIDDEN",), mut_4a_cordis_include, None),
            ("M4b_bare_id_without_name", "red", ("BARE_ID_WITHOUT_NAME",), mut_4b_bare_id_no_name, None),
            ("M5_missing_agent_preset_bridge", "red", ("MISSING_DE_SESSION_PRESET_BRIDGE",), mut_5_remove_bridge, None),
            ("M6a_procedure_non_contiguous_step", "red", ("PROCEDURE_STEPS_NON_CONTIGUOUS",), mut_6a_broken_step_seq, None),
            ("M6b_adapter_plaintext_sk_secret", "red", ("SECRET_DETECTED_IN_SKILL",), mut_6b_fake_sk_secret, None),
            ("M6c_cases_bom_and_crlf", "red", ("SFFUNCTION_ENCODING_INVALID",), mut_6c_cases_bom_or_crlf, None),
            ("M7_tool_goal_missing_threshold", "warn", ("TOOL_GOAL_BLOCKED_THRESHOLD_LOW",), mut_7_tool_goal_missing_threshold, None),
            ("M8_preset_order_collision", "warn", ("PRESET_ORDER_COLLISION",), mut_8_preset_order_collision, None),
            ("M9_script_bom_and_crlf", "red", ("SCRIPT_ENCODING_INVALID",), mut_9_script_bom_crlf, None),
            (
                "M10a_env_ps51_and_electron_node",
                "warn",
                ("PS51_UTF8_AND_REDIR_PITFALL", "ELECTRON_RUN_AS_NODE_SET"),
                None,
                {
                    "powershell_version": "5.1.26100.1",
                    "electron_run_as_node": "1",
                    "lark_cli_path": None,
                    "lark_cli_dir_writable": None,
                },
            ),
            (
                "M10b_env_lark_readonly",
                "warn",
                ("LARK_CLI_READONLY_DIR",),
                None,
                {
                    "powershell_version": "7.4.0",
                    "electron_run_as_node": None,
                    "lark_cli_path": r"C:\Program Files\lark-cli\lark-cli.exe",
                    "lark_cli_dir_writable": False,
                },
            ),
        ]

        for m_name, expected_level, expected_codes, fn, p8_mock in mutations:
            rep = _exec_case(m_name, fn, p8_env_override=p8_mock)
            if expected_level == "red":
                bucket = rep["red_rule_codes"]
                hit = rep["counts"]["red"] > 0 and all(ec in bucket for ec in expected_codes)
            else:
                bucket = rep["warn_rule_codes"]
                hit = rep["counts"]["warn"] > 0 and all(ec in bucket for ec in expected_codes)
            exp_label = "+".join(expected_codes)
            results.append(
                {
                    "case": m_name,
                    "expected_level": expected_level,
                    "expected_rule_code": exp_label,
                    "actual_red": rep["counts"]["red"],
                    "actual_warn": rep["counts"]["warn"],
                    "codes": bucket,
                    "passed": hit,
                }
            )
            if not hit:
                failures.append(
                    f"变异 {m_name} 未命中期望规则 {expected_level}:{exp_label}: "
                    f"red={rep['red_rule_codes']}, warn={rep['warn_rule_codes']}"
                )

    passed_mutations = sum(1 for r in results[1:] if r["passed"])
    total_mutations = len(results) - 1
    all_ok = len(failures) == 0

    payload = {
        "selftest": "dsh_pm_probe",
        "ok": all_ok,
        "source_tree": str(real_src),
        "runtime_version_detected": detected_ver,
        "control_passed": 1 if results[0]["passed"] else 0,
        "control_total": 1,
        "mutations_passed": passed_mutations,
        "mutations_total": total_mutations,
        "cases": results,
        "failures": failures,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        status_word = "PASS" if all_ok else "FAIL"
        print(
            f"[dsh_pm_probe --selftest] {status_word} | "
            f"源码树: {real_src.name} | "
            f"对照组: {payload['control_passed']}/{payload['control_total']} 绿 | "
            f"单点变异组: {passed_mutations}/{total_mutations} 精准命中"
        )
        for row in results:
            mark = "OK" if row["passed"] else "ERR"
            exp = row.get("expected_rule_code") or row.get("expected")
            lvl = f"({row['expected_level']})" if row.get("expected_level") else ""
            print(f"  [{mark}] {row['case']}: expected={exp}{lvl} -> actual_codes={row['codes']}")
        if failures:
            for f_msg in failures:
                print(f"  FAILURE: {f_msg}", file=sys.stderr)
    return 0 if all_ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dsh_pm_probe.py",
        description="DSH 0.3.0 满血加速卡专属底盘与 Super Agent PM 实况探针",
    )
    parser.add_argument("--dsh-home", default=None, help="DSH 根目录（缺省自动解析 DSH_HOME 或 ~/.dsh Junction）")
    parser.add_argument("--preset-id", default="super-agent-pm", help="目标 Agent 预设 ID（缺省 super-agent-pm）")
    parser.add_argument("--skill-id", default="super-agent-pm", help="目标技能 ID（缺省 super-agent-pm）")
    parser.add_argument("--human", action="store_true", help="输出高可读人话诊断报告")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON 报告")
    parser.add_argument("--selftest", action="store_true", help="在沙箱临时目录运行对照组 + 14 组单点变异自证")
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

    report = run_probe(
        dsh_home=args.dsh_home,
        preset_id=args.preset_id,
        skill_id=args.skill_id,
    )
    if args.human and args.as_json:
        print(format_human_report(report), file=sys.stderr)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.human:
        print(format_human_report(report))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
