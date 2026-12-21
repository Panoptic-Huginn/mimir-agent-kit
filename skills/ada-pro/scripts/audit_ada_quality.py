#!/usr/bin/env python3
"""Audit ISO Ada 2022 GPR hygiene, SAFETY escape hatches, stack usage, and C ABI layouts.

Inspects an Ada 2022 / Alire workspace across four automated quality gates:
1. GPR and configuration pragma hygiene (forbidding ``-gnatI``, unapproved ``-gnatX`` /
   ``-gnatX0``, ``Builder'Global_Configuration_Pragmas``, hardcoded home paths, and
   missing Ada 2022 mode configuration).
2. ``--  SAFETY:`` justification comments above unchecked conversions, deallocations,
   subpool deallocations, address overlays, unrestricted/unchecked access attributes,
   and warning/check suppressions.
3. GNAT ``*.su`` stack-usage bounds (``16384`` B cold host default vs ``4096`` B
   static-only ``--hot-path`` real-time gate).
4. GNAT ``-gnatR2jms`` JSON representation and ``Convention => C`` / ``CPP`` ABI checks
   for explicit record sizes and unintended bit-level padding holes.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final


if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import TypeGuard


_IGNORED_SCAN_DIRS: Final[frozenset[str]] = frozenset({
    ".git",
    ".pixi",
    ".venv",
    "__pycache__",
    "alire",
    "bin",
    "config",
    "lib",
    "obj",
})
_IGNORED_OBJ_DIRS: Final[frozenset[str]] = frozenset({
    ".git",
    ".pixi",
    ".venv",
    "__pycache__",
    "alire",
})
_ADA_CODE_SUFFIXES: Final[frozenset[str]] = frozenset({".ads", ".adb"})
_PROJECT_SCAN_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".adc",
    ".adb",
    ".ads",
    ".gpr",
})

_DEFAULT_MAX_STACK_BYTES: Final[int] = 16_384
_HOT_PATH_MAX_STACK_BYTES: Final[int] = 4_096
_BITS_PER_BYTE: Final[int] = 8
_SAFETY_DIRECT_WINDOW: Final[int] = 3
_SAFETY_BLOCK_WINDOW: Final[int] = 5
_HEADER_CONT_LIMIT: Final[int] = 2
_MIN_LOC_COLON_PARTS: Final[int] = 2
_SU_FIELD_COUNT: Final[int] = 3
_MAX_SNIPPET_LEN: Final[int] = 160
_MAX_MD_SECTION_ITEMS: Final[int] = 10
_MAX_MD_LINES: Final[int] = 80

_GNAT_IGNORE_REP_RE: Final[re.Pattern[str]] = re.compile(
    r"""(?:^|["'\s,])(-gnatI)(?=["'\s,]|$)""",
)
_GNAT_EXTENSIONS_SWITCH_RE: Final[re.Pattern[str]] = re.compile(
    r"""(?:^|["'\s,])(-gnatX0?)(?=["'\s,]|$)""",
)
_GNAT_ADA2022_SWITCH_RE: Final[re.Pattern[str]] = re.compile(
    r"""(?:^|["'\s,])(-gnat2022|-gnat22)(?=["'\s,]|$)""",
    re.IGNORECASE,
)
_PRAGMA_ADA2022_RE: Final[re.Pattern[str]] = re.compile(
    r"\bpragma\s+Ada_2022\b",
    re.IGNORECASE,
)
_PRAGMA_EXTENSIONS_RE: Final[re.Pattern[str]] = re.compile(
    r"\bpragma\s+Extensions_Allowed\s*\(\s*(?:On|All_Extensions|All)\s*\)",
    re.IGNORECASE,
)
_GLOBAL_CONFIG_PRAGMAS_RE: Final[re.Pattern[str]] = re.compile(
    r"\bGlobal_Configuration_Pragmas\b",
    re.IGNORECASE,
)
_HARDCODED_HOME_PATH_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<![A-Za-z0-9_])/(?:Users|home)/[A-Za-z0-9._-]+",
)

_SAFETY_PREFIX_RE: Final[re.Pattern[str]] = re.compile(
    r"^SAFETY:\s*(?P<reason>.*)$",
)
_CONTEXT_CLAUSE_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:(?:limited|private)\s+)*(?:with|use)\b",
    re.IGNORECASE,
)
_BLOCK_BOUNDARY_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?:begin|declare|private|record|end\b|package\b(?!.*\bnew\b))",
    re.IGNORECASE,
)

_ESCAPE_HATCH_PATTERNS: Final[tuple[tuple[str, re.Pattern[str], bool], ...]] = (
    (
        "Unchecked_Conversion",
        re.compile(r"\b(?:Ada\.)?Unchecked_Conversion\b", re.IGNORECASE),
        True,
    ),
    (
        "Unchecked_Deallocation",
        re.compile(r"\b(?:Ada\.)?Unchecked_Deallocation\b", re.IGNORECASE),
        True,
    ),
    (
        "Unchecked_Deallocate_Subpool",
        re.compile(r"\b(?:Ada\.)?Unchecked_Deallocate_Subpool\b", re.IGNORECASE),
        True,
    ),
    (
        "Address_To_Access_Conversions",
        re.compile(r"\b(?:System\.)?Address_To_Access_Conversions\b", re.IGNORECASE),
        True,
    ),
    (
        "Unchecked_Access",
        re.compile(r"'Unchecked_Access\b", re.IGNORECASE),
        False,
    ),
    (
        "Unrestricted_Access",
        re.compile(r"'Unrestricted_Access\b", re.IGNORECASE),
        False,
    ),
    (
        "Address_Overlay",
        re.compile(r"\bfor\s+[A-Za-z0-9_.]+\s*'Address\s+use\b", re.IGNORECASE),
        False,
    ),
    (
        "Pragma_Suppress",
        re.compile(r"\bpragma\s+Suppress\s*\(", re.IGNORECASE),
        False,
    ),
    (
        "Pragma_Warnings_Off",
        re.compile(
            r"\bpragma\s+Warnings\s*\(\s*(?:[A-Za-z0-9_]+\s*,\s*)?Off\b",
            re.IGNORECASE,
        ),
        False,
    ),
)

_SU_LOC_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+):(?:\d+:)?(?P<symbol>[^:]+)$",
)

_CONVENTION_CPP_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bConvention\s*=>\s*CPP\b", re.IGNORECASE),
    re.compile(
        r"\bpragma\s+(?:Convention|Import|Export|CPP_Constructor|CPP_Virtual|CPP_Vtable)\s*\(\s*(?:Convention\s*=>\s*)?CPP\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bfor\s+[A-Za-z0-9_.]+\s*'Convention\s+use\s+CPP\b", re.IGNORECASE),
)

_ADA_RECORD_DECL_RE: Final[re.Pattern[str]] = re.compile(
    r"\btype\s+(?P<name>[A-Za-z][A-Za-z0-9_]*)"
    r"(?:\s*\([^)]*\))?\s+is\s+"
    r"(?:new\s+[A-Za-z0-9_.]+\s+with\s+)?"
    r"(?:(?:abstract|tagged|limited)\s+)*"
    r"(?:null\s+record\b|record\b(?P<body>.*?)end\s+record\b(?:\s+[A-Za-z][A-Za-z0-9_]*)?)"
    r"(?P<aspects>[^;]*);",
    re.IGNORECASE | re.DOTALL,
)
_ASPECT_CONVENTION_C_RE: Final[re.Pattern[str]] = re.compile(
    r"\bConvention\s*=>\s*C(?:_Pass_By_Copy)?\b",
    re.IGNORECASE,
)
_ASPECT_EXPLICIT_SIZE_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:Object_)?Size\s*=>",
    re.IGNORECASE,
)
_GNAT_JSON_MARKER_KEYS: Final[frozenset[str]] = frozenset({
    "Alignment",
    "Convention",
    "Object_Size",
    "Size",
    "Value_Size",
    "formal",
    "location",
    "mechanism",
    "record",
})


class AuditError(RuntimeError):
    """Raised when CLI inputs or project paths are invalid."""


@dataclass(slots=True, frozen=True, kw_only=True)
class AuditOptions:
    """Configuration options controlling an ``audit_ada_quality.py`` execution."""

    project_dir: Path
    obj_dir: Path | None = None
    max_stack_bytes: int = _DEFAULT_MAX_STACK_BYTES
    hot_path: bool = False
    allow_gnat_extensions: bool = False
    allow_missing_artifacts: bool = False


@dataclass(slots=True, frozen=True, kw_only=True)
class SplitSourceFile:
    """Pre-split Ada or GPR file separating active code from inline/line comments."""

    path: Path
    rel_file: str
    code_lines: list[str]
    comment_lines: list[str]
    clean_code: str


@dataclass(slots=True, frozen=True, kw_only=True)
class GprIssue:
    """Single GPRbuild or configuration pragma hygiene finding."""

    kind: str
    file: str
    line: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this GPR/pragma issue to a JSON-compatible dictionary.

        Returns:
            Dictionary matching the ``gpr_issues`` element schema.
        """
        return {
            "kind": self.kind,
            "file": self.file,
            "line": self.line,
            "message": self.message,
        }


@dataclass(slots=True, frozen=True, kw_only=True)
class EscapeHatchRecord:
    """Inventoried unchecked or suppression construct requiring ``--  SAFETY:``."""

    kind: str
    file: str
    line: int
    snippet: str
    justified: bool
    justification: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this escape-hatch entry to a JSON-compatible dictionary.

        Returns:
            Dictionary matching the ``escape_hatches`` element schema.
        """
        return {
            "kind": self.kind,
            "file": self.file,
            "line": self.line,
            "snippet": self.snippet,
            "justified": self.justified,
            "justification": self.justification,
        }


@dataclass(slots=True, frozen=True, kw_only=True)
class ParsedStackFrame:
    """Parsed stack frame row from a GNAT ``*.su`` file."""

    file: str
    line: int
    symbol: str
    bytes: int
    qualifier: str


@dataclass(slots=True, frozen=True, kw_only=True)
class StackViolation:
    """Single stack-usage violation extracted from GNAT ``*.su`` artifacts."""

    file: str
    line: int
    symbol: str
    bytes: int
    qualifier: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this stack-usage violation to a JSON-compatible dictionary.

        Returns:
            Dictionary matching the ``stack_violations`` element schema.
        """
        return {
            "file": self.file,
            "line": self.line,
            "symbol": self.symbol,
            "bytes": self.bytes,
            "qualifier": self.qualifier,
            "message": self.message,
        }


@dataclass(slots=True, frozen=True, kw_only=True)
class SourceCRecord:
    """Ada ``Convention => C`` record type discovered in ``*.ads`` or ``*.adb``."""

    name: str
    file: str
    line: int
    has_explicit_size: bool


@dataclass(slots=True, frozen=True, kw_only=True)
class AbiViolation:
    """Single C/C++ ABI representation or layout violation."""

    kind: str
    name: str
    file: str
    line: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this ABI violation to a JSON-compatible dictionary.

        Returns:
            Dictionary matching the ``abi_violations`` element schema.
        """
        return {
            "kind": self.kind,
            "name": self.name,
            "file": self.file,
            "line": self.line,
            "message": self.message,
        }


def _is_exact_int(value: object) -> TypeGuard[int]:
    """Return whether ``value`` is a genuine ``int`` and not a ``bool``.

    Args:
        value: Arbitrary parsed JSON value.

    Returns:
        ``True`` if ``value`` is an integer instance excluding ``bool``.
    """
    return not isinstance(value, bool) and isinstance(value, int)


def _split_ada_code_and_comment(line: str) -> tuple[str, str]:
    """Split an Ada or GPR source line into active code and ``--`` comment text.

    Args:
        line: Single source line without trailing newline.

    Returns:
        Tuple ``(code_without_comment, stripped_comment_text)``.
    """
    in_string = False
    idx = 0
    length = len(line)
    while idx < length:
        ch = line[idx]
        if ch == '"':
            in_string = not in_string
            idx += 1
            continue
        if not in_string and line[idx : idx + 2] == "--":
            return (line[:idx], line[idx + 2 :].strip())
        idx += 1
    return (line, "")


def _strip_toml_comment(line: str) -> str:
    """Strip trailing ``#`` comments outside quoted strings on a TOML line.

    Args:
        line: Single ``alire.toml`` line without trailing newline.

    Returns:
        Active TOML text with trailing unquoted comment removed.
    """
    in_double = False
    in_single = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double and ch == "\\":
            escaped = True
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "'" and not in_double:
            in_single = not in_single
        elif ch == "#" and not in_double and not in_single:
            return line[:idx]
    return line


def _collapse_snippet(raw_text: str) -> str:
    """Collapse multi-line source text into a compact single-line snippet.

    Args:
        raw_text: Matched Ada/GPR construct text.

    Returns:
        Whitespace-collapsed string truncated to ``_MAX_SNIPPET_LEN`` characters.
    """
    collapsed = " ".join(raw_text.strip().split())
    if len(collapsed) > _MAX_SNIPPET_LEN:
        return f"{collapsed[: _MAX_SNIPPET_LEN - 3]}..."
    return collapsed


def _rel_posix(target: Path, project_dir: Path) -> str:
    """Format ``target`` relative to ``project_dir`` when possible.

    Args:
        target: Candidate file path.
        project_dir: Resolved project root directory.

    Returns:
        POSIX relative path if inside ``project_dir``, else ``target.as_posix()``.
    """
    try:
        return target.resolve().relative_to(project_dir).as_posix()
    except ValueError:
        return target.as_posix()


def _collect_project_files(project_dir: Path) -> list[Path]:
    """Collect Ada, GPR, pragma, and ``alire.toml`` files skipping ignored caches.

    Args:
        project_dir: Resolved root directory of the Ada 2022 project.

    Returns:
        Sorted list of project source and manifest paths.
    """
    matched: list[Path] = []
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(project_dir).parts
        if any(part in _IGNORED_SCAN_DIRS for part in rel_parts[:-1]):
            continue
        lower_name = path.name.lower()
        if (
            path.suffix.lower() in _PROJECT_SCAN_SUFFIXES
            or lower_name == "alire.toml"
            or lower_name.endswith(".adc")
        ):
            matched.append(path)
    return matched


def _load_split_files(
    paths: Sequence[Path],
    project_dir: Path,
) -> tuple[list[SplitSourceFile], list[tuple[Path, str, list[str]]]]:
    """Read and pre-split Ada/GPR/ADC files and ``alire.toml`` manifests.

    Args:
        paths: Candidate project files from ``_collect_project_files``.
        project_dir: Resolved root directory of the project.

    Returns:
        Tuple ``(ada_and_gpr_files, toml_files_with_stripped_lines)``.
    """
    split_files: list[SplitSourceFile] = []
    toml_files: list[tuple[Path, str, list[str]]] = []

    for path in paths:
        try:
            raw_lines = path.read_text(encoding="utf-8").splitlines()
        except OSError, UnicodeDecodeError:
            continue
        rel_file = _rel_posix(path, project_dir)
        if path.name.lower() == "alire.toml":
            toml_files.append((
                path,
                rel_file,
                [_strip_toml_comment(line) for line in raw_lines],
            ))
            continue
        pairs = [_split_ada_code_and_comment(line) for line in raw_lines]
        code_lines = [pair[0] for pair in pairs]
        comment_lines = [pair[1] for pair in pairs]
        split_files.append(
            SplitSourceFile(
                path=path,
                rel_file=rel_file,
                code_lines=code_lines,
                comment_lines=comment_lines,
                clean_code="\n".join(code_lines),
            )
        )
    return (split_files, toml_files)


def discover_build_artifacts(
    project_dir: Path,
    obj_dir: Path | None = None,
) -> tuple[list[Path], list[Path]]:
    """Discover GNAT ``*.su`` and ``-gnatR2jms`` ``*.json`` files in object directories.

    Args:
        project_dir: Resolved root directory of the Ada 2022 project.
        obj_dir: Optional explicit object directory override.

    Returns:
        Tuple ``(su_files, json_files)`` sorted deterministically.
    """
    roots: list[Path] = (
        [obj_dir.resolve()]
        if obj_dir is not None
        else [project_dir / "obj", project_dir / "tests" / "obj"]
    )

    su_seen: set[Path] = set()
    json_seen: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("*")):
            if not candidate.is_file():
                continue
            rel_parts = candidate.relative_to(root).parts
            if any(part in _IGNORED_OBJ_DIRS for part in rel_parts[:-1]):
                continue
            suffix = candidate.suffix.lower()
            resolved = candidate.resolve()
            if suffix == ".su":
                su_seen.add(resolved)
            elif suffix == ".json":
                json_seen.add(resolved)

    return (sorted(su_seen), sorted(json_seen))


def _scan_text_line_switches(
    *,
    rel_file: str,
    lines: Sequence[str],
    is_gpr: bool,
    allow_gnat_extensions: bool,
    issues: list[GprIssue],
) -> bool:
    """Scan comment-stripped lines of a ``.gpr``, ``.adc``, Ada, or TOML file.

    Args:
        rel_file: Project-relative POSIX file path.
        lines: Comment-stripped lines for the file.
        is_gpr: Whether ``rel_file`` is a ``.gpr`` project file.
        allow_gnat_extensions: Permit ``-gnatX`` / ``-gnatX0`` / ``Extensions_Allowed``.
        issues: Mutable accumulator receiving ``GprIssue`` items.

    Returns:
        ``True`` if this file configures Ada 2022 mode.
    """
    found_ada2022 = False
    for idx, line in enumerate(lines, start=1):
        if (
            _GNAT_ADA2022_SWITCH_RE.search(line) is not None
            or _PRAGMA_ADA2022_RE.search(line) is not None
        ):
            found_ada2022 = True

        if _GNAT_IGNORE_REP_RE.search(line) is not None:
            issues.append(
                GprIssue(
                    kind="Forbidden_Switch_gnatI",
                    file=rel_file,
                    line=idx,
                    message=(
                        "Forbidden '-gnatI' switch ignores representation clauses and "
                        "breaks C ABI / MMIO layouts; use pragma Initialize_Scalars instead."
                    ),
                )
            )

        if not allow_gnat_extensions:
            ext_sw = _GNAT_EXTENSIONS_SWITCH_RE.search(line)
            if ext_sw is not None:
                issues.append(
                    GprIssue(
                        kind="Non_Standard_GNAT_Extensions",
                        file=rel_file,
                        line=idx,
                        message=(
                            f"Non-standard GNAT extension switch '{ext_sw.group(1)}' is "
                            "forbidden in portable ISO -gnat2022 mode."
                        ),
                    )
                )
            elif _PRAGMA_EXTENSIONS_RE.search(line) is not None:
                issues.append(
                    GprIssue(
                        kind="Non_Standard_GNAT_Extensions",
                        file=rel_file,
                        line=idx,
                        message=(
                            "Non-standard pragma Extensions_Allowed is forbidden in "
                            "portable ISO -gnat2022 mode."
                        ),
                    )
                )

        if is_gpr and _GLOBAL_CONFIG_PRAGMAS_RE.search(line) is not None:
            issues.append(
                GprIssue(
                    kind="Builder_Global_Configuration_Pragmas",
                    file=rel_file,
                    line=idx,
                    message=(
                        "Use Compiler'Local_Configuration_Pragmas instead of "
                        "Builder'Global_Configuration_Pragmas so library crates propagate pragmas."
                    ),
                )
            )

        home_match = _HARDCODED_HOME_PATH_RE.search(line)
        if home_match is not None:
            issues.append(
                GprIssue(
                    kind="Hardcoded_Home_Path",
                    file=rel_file,
                    line=idx,
                    message=(
                        f"Hardcoded machine home path '{home_match.group(0)}' breaks "
                        "cross-platform portability."
                    ),
                )
            )

    return found_ada2022


def audit_gpr_and_pragma_hygiene(
    split_files: Sequence[SplitSourceFile],
    toml_files: Sequence[tuple[Path, str, list[str]]],
    *,
    allow_gnat_extensions: bool,
) -> list[GprIssue]:
    """Run Check 1: GPRbuild, ``alire.toml``, and configuration pragma hygiene.

    Args:
        split_files: Pre-split ``.gpr``, ``.adc``, ``.ads``, and ``.adb`` files.
        toml_files: Pre-split ``alire.toml`` manifests.
        allow_gnat_extensions: Whether ``-gnatX`` / ``-gnatX0`` are permitted.

    Returns:
        Ordered list of ``GprIssue`` findings.
    """
    issues: list[GprIssue] = []
    has_ada2022_config = False

    for src in split_files:
        file_has_2022 = _scan_text_line_switches(
            rel_file=src.rel_file,
            lines=src.code_lines,
            is_gpr=src.path.suffix.lower() == ".gpr",
            allow_gnat_extensions=allow_gnat_extensions,
            issues=issues,
        )
        has_ada2022_config = has_ada2022_config or file_has_2022

    for _, rel_toml, toml_lines in toml_files:
        toml_has_2022 = _scan_text_line_switches(
            rel_file=rel_toml,
            lines=toml_lines,
            is_gpr=False,
            allow_gnat_extensions=allow_gnat_extensions,
            issues=issues,
        )
        has_ada2022_config = has_ada2022_config or toml_has_2022

    if not has_ada2022_config:
        anchor_file = split_files[0].rel_file if split_files else "."
        issues.append(
            GprIssue(
                kind="Missing_Ada_2022_Config",
                file=anchor_file,
                line=1,
                message=(
                    "Missing Ada 2022 configuration: specify '-gnat2022' in .gpr or "
                    "'pragma Ada_2022;' in .adc/.ads/.adb."
                ),
            )
        )

    return issues


def _extract_inline_safety(
    start_line: int,
    end_line: int,
    comment_lines: Sequence[str],
) -> str:
    """Check inline comments on ``start_line..end_line`` for a ``SAFETY:`` rationale.

    Args:
        start_line: 1-based start line of the construct.
        end_line: 1-based end line of the construct.
        comment_lines: 0-indexed stripped comments for the source file.

    Returns:
        Extracted rationale string if present and non-empty, else ``""``.
    """
    upper_bound = min(end_line, len(comment_lines))
    for line_no in range(start_line, upper_bound + 1):
        comment = comment_lines[line_no - 1]
        match = _SAFETY_PREFIX_RE.match(comment)
        if match is not None:
            reason = match.group("reason").strip()
            if reason:
                return f"SAFETY: {reason}"
    return ""


def _resolve_construct_header_line(
    start_line: int,
    code_lines: Sequence[str],
) -> int:
    """Step back across at most 2 multi-line declaration header lines without ``;``.

    Args:
        start_line: 1-based line where the matched token begins.
        code_lines: 0-indexed comment-stripped code lines.

    Returns:
        1-based line number of the enclosing declaration/statement start.
    """
    header_line = start_line
    steps = 0
    while header_line > 1 and steps < _HEADER_CONT_LIMIT:
        prev_code = code_lines[header_line - 2].strip()
        if (
            not prev_code
            or ";" in prev_code
            or _BLOCK_BOUNDARY_RE.match(prev_code) is not None
        ):
            break
        header_line -= 1
        steps += 1
    return header_line


def _find_safety_justification(
    *,
    start_line: int,
    end_line: int,
    code_lines: Sequence[str],
    comment_lines: Sequence[str],
) -> str:
    """Locate a ``--  SAFETY:`` (or ``-- SAFETY:``) rationale above a construct.

    Accepts ``--  SAFETY: <rationale>`` inline, within the 3 preceding non-blank
    comment block lines, or as the header of a contiguous multi-line ``--`` comment
    block starting within 5 lines above the construct header.

    Args:
        start_line: 1-based start line of the matched construct.
        end_line: 1-based end line of the matched construct.
        code_lines: 0-indexed comment-stripped code lines.
        comment_lines: 0-indexed stripped comment strings.

    Returns:
        Combined ``"SAFETY: ..."`` justification string, or ``""`` if undocumented.
    """
    inline_reason = _extract_inline_safety(start_line, end_line, comment_lines)
    if inline_reason:
        return inline_reason

    anchor_line = _resolve_construct_header_line(start_line, code_lines)
    # Check inline comments on stepped-back declaration header lines as well.
    if anchor_line < start_line:
        header_inline = _extract_inline_safety(
            anchor_line, start_line - 1, comment_lines
        )
        if header_inline:
            return header_inline

    # Collect contiguous comment-only lines up to _SAFETY_BLOCK_WINDOW lines above anchor_line.
    block_comments: list[tuple[int, str]] = []
    min_idx = max(0, anchor_line - 1 - _SAFETY_BLOCK_WINDOW)
    idx = anchor_line - 2
    while idx >= min_idx:
        code_piece = code_lines[idx].strip()
        comment_piece = comment_lines[idx]
        if not code_piece and comment_piece:
            distance = (anchor_line - 1) - idx
            block_comments.append((distance, comment_piece))
            idx -= 1
            continue
        break

    if not block_comments:
        return ""

    block_comments.reverse()
    for pos, (distance, text) in enumerate(block_comments):
        match = _SAFETY_PREFIX_RE.match(text)
        if match is None:
            continue
        if distance > _SAFETY_DIRECT_WINDOW and pos != 0:
            continue
        tail_parts = [match.group("reason").strip()]
        tail_parts.extend(
            later_text.strip()
            for _, later_text in block_comments[pos + 1 :]
            if later_text.strip()
        )
        combined_reason = " ".join(part for part in tail_parts if part)
        if combined_reason:
            return f"SAFETY: {combined_reason}"

    return ""


def _scan_file_escape_hatches(src: SplitSourceFile) -> list[EscapeHatchRecord]:
    """Scan a single ``.ads`` or ``.adb`` file for unchecked escape-hatch constructs.

    Args:
        src: Pre-split Ada source file.

    Returns:
        Sorted list of ``EscapeHatchRecord`` items in ``src``.
    """
    records: list[EscapeHatchRecord] = []
    for kind, pattern, can_appear_in_with in _ESCAPE_HATCH_PATTERNS:
        matches = list(pattern.finditer(src.clean_code))
        if not matches:
            continue

        for match in matches:
            start_line = src.clean_code.count("\n", 0, match.start()) + 1
            end_line = src.clean_code.count("\n", 0, match.end()) + 1
            line_code = src.code_lines[start_line - 1]
            if can_appear_in_with and _CONTEXT_CLAUSE_RE.match(line_code) is not None:
                continue

            justification = _find_safety_justification(
                start_line=start_line,
                end_line=end_line,
                code_lines=src.code_lines,
                comment_lines=src.comment_lines,
            )
            snippet_src = " ".join(
                src.code_lines[line_idx].strip()
                for line_idx in range(
                    start_line - 1, min(end_line, len(src.code_lines))
                )
            )
            records.append(
                EscapeHatchRecord(
                    kind=kind,
                    file=src.rel_file,
                    line=start_line,
                    snippet=_collapse_snippet(snippet_src or match.group(0)),
                    justified=bool(justification),
                    justification=justification,
                )
            )

    records.sort(key=lambda item: (item.line, item.kind))
    return records


def audit_escape_hatches(
    split_files: Sequence[SplitSourceFile],
) -> list[EscapeHatchRecord]:
    """Run Check 2: scan ``*.ads`` / ``*.adb`` for ``--  SAFETY:`` on escape hatches.

    Args:
        split_files: Pre-split project source files.

    Returns:
        Ordered list of ``EscapeHatchRecord`` items across all Ada units.
    """
    results: list[EscapeHatchRecord] = []
    for src in split_files:
        if src.path.suffix.lower() not in _ADA_CODE_SUFFIXES:
            continue
        results.extend(_scan_file_escape_hatches(src))
    return results


def _parse_su_location(
    raw_loc: str,
    project_dir: Path,
    fallback_file: str,
) -> tuple[str, int, str]:
    """Parse the ``<file>:<line>:<col>:<symbol>`` column of a GNAT ``.su`` entry.

    Args:
        raw_loc: First column of a ``.su`` line.
        project_dir: Resolved project root directory.
        fallback_file: Relative path of the ``.su`` file if location lacks ``:``.

    Returns:
        Tuple ``(relative_file, line_number, symbol_name)``.
    """
    loc_match = _SU_LOC_RE.match(raw_loc.strip())
    if loc_match is not None:
        raw_file = loc_match.group("file").strip()
        rel_file = (
            raw_file
            if raw_file.startswith("<")
            else _rel_posix(Path(raw_file), project_dir)
        )
        return (
            rel_file,
            int(loc_match.group("line")),
            loc_match.group("symbol").strip(),
        )

    if ":" in raw_loc:
        prefix, symbol = raw_loc.rsplit(":", 1)
        clean_prefix = prefix.strip()
        rel_prefix = (
            clean_prefix
            if clean_prefix.startswith("<")
            else _rel_posix(Path(clean_prefix), project_dir)
        )
        return (rel_prefix, 0, symbol.strip())
    return (fallback_file, 0, raw_loc.strip())


def _parse_su_line(
    raw_line: str,
    *,
    project_dir: Path,
    fallback_rel: str,
) -> ParsedStackFrame | None:
    """Parse one non-empty GNAT ``.su`` row into a ``ParsedStackFrame``.

    Args:
        raw_line: Raw line from a ``*.su`` stack-usage artifact.
        project_dir: Resolved project root directory.
        fallback_rel: Fallback relative path of the ``.su`` file.

    Returns:
        ``ParsedStackFrame`` when valid, else ``None``.
    """
    stripped = raw_line.strip()
    if not stripped:
        return None
    parts = (
        [part.strip() for part in stripped.split("\t")]
        if "\t" in stripped
        else stripped.rsplit(None, 2)
    )
    if len(parts) != _SU_FIELD_COUNT:
        return None
    try:
        frame_bytes = int(parts[1])
    except ValueError:
        return None

    rel_file, line_no, symbol = _parse_su_location(
        parts[0],
        project_dir,
        fallback_rel,
    )
    return ParsedStackFrame(
        file=rel_file,
        line=line_no,
        symbol=symbol,
        bytes=frame_bytes,
        qualifier=parts[2].lower(),
    )


def _evaluate_stack_frame(
    frame: ParsedStackFrame,
    *,
    effective_max_bytes: int,
    hot_path: bool,
) -> StackViolation | None:
    """Validate one parsed ``.su`` stack frame against active stack and qualifier rules.

    Args:
        frame: Parsed ``.su`` stack frame metadata.
        effective_max_bytes: Active byte ceiling.
        hot_path: Whether ``--hot-path`` static-only enforcement is enabled.

    Returns:
        ``StackViolation`` when the frame violates policy, else ``None``.
    """
    qual_tokens = {tok.strip() for tok in frame.qualifier.split(",") if tok.strip()}
    reasons: list[str] = []
    if "unbounded" in qual_tokens:
        reasons.append(f"unbounded stack qualifier '{frame.qualifier}'")
    elif hot_path and frame.qualifier != "static":
        reasons.append(
            f"non-static stack qualifier '{frame.qualifier}' forbidden under --hot-path"
        )

    if frame.bytes > effective_max_bytes:
        reasons.append(
            f"frame size {frame.bytes} B exceeds limit {effective_max_bytes} B"
        )

    if not reasons:
        return None
    return StackViolation(
        file=frame.file,
        line=frame.line,
        symbol=frame.symbol,
        bytes=frame.bytes,
        qualifier=frame.qualifier,
        message="; ".join(reasons),
    )


def audit_stack_usage(
    su_files: Sequence[Path],
    *,
    project_dir: Path,
    effective_max_bytes: int,
    hot_path: bool,
) -> tuple[int, list[StackViolation]]:
    """Run Check 3: parse GNAT ``*.su`` files and enforce stack byte/qualifier bounds.

    Args:
        su_files: Discovered ``*.su`` artifact paths.
        project_dir: Resolved project root directory.
        effective_max_bytes: Active byte ceiling (`16384` default or `4096` hot-path).
        hot_path: Reject any non-``static`` frame qualifier when ``True``.

    Returns:
        Tuple ``(stack_frames_checked, stack_violations)``.
    """
    seen_frames: set[ParsedStackFrame] = set()
    violations: list[StackViolation] = []

    for su_path in su_files:
        try:
            raw_lines = su_path.read_text(encoding="utf-8").splitlines()
        except OSError, UnicodeDecodeError:
            continue
        fallback_rel = _rel_posix(su_path, project_dir)
        for raw_line in raw_lines:
            frame = _parse_su_line(
                raw_line,
                project_dir=project_dir,
                fallback_rel=fallback_rel,
            )
            if frame is None or frame in seen_frames:
                continue
            seen_frames.add(frame)

            violation = _evaluate_stack_frame(
                frame,
                effective_max_bytes=effective_max_bytes,
                hot_path=hot_path,
            )
            if violation is not None:
                violations.append(violation)

    return (len(seen_frames), violations)


def _scan_cpp_convention_violations(
    split_files: Sequence[SplitSourceFile],
) -> list[AbiViolation]:
    """Flag ``Convention => CPP`` occurrences lacking a ``--  SAFETY:`` rationale.

    Args:
        split_files: Pre-split project source files.

    Returns:
        List of ``AbiViolation`` items for unjustified ``Convention => CPP`` usage.
    """
    violations: list[AbiViolation] = []
    seen_lines: set[tuple[str, int]] = set()

    for src in split_files:
        if src.path.suffix.lower() not in _ADA_CODE_SUFFIXES:
            continue
        for pattern in _CONVENTION_CPP_PATTERNS:
            for match in pattern.finditer(src.clean_code):
                start_line = src.clean_code.count("\n", 0, match.start()) + 1
                end_line = src.clean_code.count("\n", 0, match.end()) + 1
                loc_key = (src.rel_file, start_line)
                if loc_key in seen_lines:
                    continue
                seen_lines.add(loc_key)

                justification = _find_safety_justification(
                    start_line=start_line,
                    end_line=end_line,
                    code_lines=src.code_lines,
                    comment_lines=src.comment_lines,
                )
                if not justification:
                    violations.append(
                        AbiViolation(
                            kind="Unjustified_Convention_CPP",
                            name="Convention => CPP",
                            file=src.rel_file,
                            line=start_line,
                            message=(
                                "Convention => CPP binds fragile C++ vtable/ABI layouts; "
                                "prefer Convention => C or add a '--  SAFETY:' legacy justification."
                            ),
                        )
                    )

    return violations


def _has_type_clause(clean_code: str, type_name: str, attr_pattern: str) -> bool:
    """Check whether ``clean_code`` contains a pragma or ``for Type'Attr use`` clause.

    Args:
        clean_code: Comment-stripped Ada source text.
        type_name: Simple Ada record identifier.
        attr_pattern: Regex pattern constructed for ``type_name``.

    Returns:
        ``True`` when ``attr_pattern`` matches in ``clean_code``.
    """
    del type_name
    return re.search(attr_pattern, clean_code, flags=re.IGNORECASE) is not None


def _collect_source_c_records(
    split_files: Sequence[SplitSourceFile],
) -> list[SourceCRecord]:
    """Discover ``Convention => C`` record declarations across ``*.ads`` and ``*.adb``.

    Args:
        split_files: Pre-split project source files.

    Returns:
        Ordered list of ``SourceCRecord`` metadata entries.
    """
    ada_files = [
        src for src in split_files if src.path.suffix.lower() in _ADA_CODE_SUFFIXES
    ]
    by_stem: dict[str, str] = {}
    for src in ada_files:
        stem_key = src.path.with_suffix("").as_posix()
        prev = by_stem.get(stem_key, "")
        by_stem[stem_key] = f"{prev}\n{src.clean_code}" if prev else src.clean_code

    records: list[SourceCRecord] = []
    for src in ada_files:
        unit_code = by_stem.get(src.path.with_suffix("").as_posix(), src.clean_code)
        for match in _ADA_RECORD_DECL_RE.finditer(src.clean_code):
            rec_name = match.group("name")
            aspects = match.group("aspects") or ""
            escaped = re.escape(rec_name)
            conv_pragma_pat = (
                r"\bpragma\s+Convention\s*\(\s*(?:Convention\s*=>\s*)?"
                rf"C(?:_Pass_By_Copy)?\s*,\s*(?:Entity\s*=>\s*)?{escaped}\s*\)"
            )
            conv_clause_pat = (
                rf"\bfor\s+{escaped}\s*'Convention\s+use\s+C(?:_Pass_By_Copy)?\b"
            )
            is_c_record = (
                _ASPECT_CONVENTION_C_RE.search(aspects) is not None
                or _has_type_clause(unit_code, rec_name, conv_pragma_pat)
                or _has_type_clause(unit_code, rec_name, conv_clause_pat)
            )
            if not is_c_record:
                continue

            size_clause_pat = rf"\bfor\s+{escaped}\s*'(?:Object_)?Size\s+use\b"
            has_explicit_size = _ASPECT_EXPLICIT_SIZE_RE.search(
                aspects
            ) is not None or _has_type_clause(unit_code, rec_name, size_clause_pat)
            line_no = src.clean_code.count("\n", 0, match.start()) + 1
            records.append(
                SourceCRecord(
                    name=rec_name,
                    file=src.rel_file,
                    line=line_no,
                    has_explicit_size=has_explicit_size,
                )
            )

    return records


def _decode_gnat_rep_json(raw_text: str) -> list[dict[str, Any]]:
    """Decode top-level JSON lists, concatenated JSON values, or NDJSON from ``-gnatR2jms``.

    Args:
        raw_text: Raw UTF-8 text of a ``*.json`` file.

    Returns:
        List of ``-gnatR2jms`` representation entity dictionaries.
    """
    decoder = json.JSONDecoder()
    entries: list[dict[str, Any]] = []
    idx = 0
    length = len(raw_text)

    while idx < length:
        while idx < length and raw_text[idx].isspace():
            idx += 1
        if idx >= length:
            break
        try:
            parsed, next_idx = decoder.raw_decode(raw_text, idx)
        except json.JSONDecodeError:
            break
        idx = next_idx

        candidates = parsed if isinstance(parsed, list) else [parsed]
        entries.extend(
            item
            for item in candidates
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and any(key in item for key in _GNAT_JSON_MARKER_KEYS)
        )

    return entries


def _parse_json_location(raw_loc: object, fallback_file: str) -> tuple[str, int]:
    """Extract ``(file, line)`` from a ``-gnatR2jms`` ``location`` string.

    Args:
        raw_loc: Value of ``entry.get("location")`` (e.g. ``"pkg.ads:12:9"``).
        fallback_file: Fallback JSON file path when ``location`` is absent.

    Returns:
        Tuple ``(file_label, line_number)``.
    """
    if not isinstance(raw_loc, str) or not raw_loc.strip():
        return (fallback_file, 0)
    parts = raw_loc.strip().split(":")
    if len(parts) >= _MIN_LOC_COLON_PARTS and parts[1].isdigit():
        return (parts[0], int(parts[1]))
    return (raw_loc.strip(), 0)


def _extract_json_record_bit_size(entry: dict[str, Any]) -> int | None:
    """Extract the integer bit size of a ``-gnatR2jms`` record entry if known.

    Args:
        entry: Parsed ``-gnatR2jms`` dictionary for a record type.

    Returns:
        Non-negative integer bit size, or ``None`` if missing or dynamic (``"??"``).
    """
    for key in ("Object_Size", "Size", "Value_Size"):
        val = entry.get(key)
        if _is_exact_int(val) and val >= 0:
            return val
    return None


def _match_source_c_record(
    simple_lower: str,
    loc_file: str,
    source_records: Sequence[SourceCRecord],
) -> SourceCRecord | None:
    """Match a ``-gnatR2jms`` record entry back to its Ada ``SourceCRecord``.

    Args:
        simple_lower: Lowercased unqualified record identifier.
        loc_file: File string from JSON ``location``.
        source_records: Discovered ``Convention => C`` records from Ada sources.

    Returns:
        Matching ``SourceCRecord`` if found, else ``None``.
    """
    candidates = [rec for rec in source_records if rec.name.lower() == simple_lower]
    if not candidates:
        return None
    loc_basename = Path(loc_file).name.lower()
    for rec in candidates:
        if Path(rec.file).name.lower() == loc_basename:
            return rec
    return candidates[0]


def _check_record_field_gaps(
    *,
    rec_name: str,
    file_label: str,
    line_no: int,
    raw_fields: list[Any],
    rec_bit_size: int | None,
) -> list[AbiViolation]:
    """Check ``-gnatR2jms`` record component intervals for unintended bit padding holes.

    Args:
        rec_name: Qualified or simple record type name.
        file_label: Source file path for diagnostic reporting.
        line_no: Source line number for diagnostic reporting.
        raw_fields: ``entry["record"]`` component list from ``-gnatR2jms``.
        rec_bit_size: Total record bit size from ``Object_Size`` / ``Size``.

    Returns:
        List of ``AbiViolation`` entries for non-static fields or bit-level padding gaps.
    """
    violations: list[AbiViolation] = []
    intervals: list[tuple[int, int, str]] = []

    for comp in raw_fields:
        if not isinstance(comp, dict):
            continue
        field_name = str(comp.get("name", "<field>"))
        pos = comp.get("Position")
        first_bit = comp.get("First_Bit")
        fsize = comp.get("Size")
        if not (
            _is_exact_int(pos)
            and _is_exact_int(first_bit)
            and _is_exact_int(fsize)
            and fsize >= 0
        ):
            violations.append(
                AbiViolation(
                    kind="Non_Static_C_Field_Layout",
                    name=rec_name,
                    file=file_label,
                    line=line_no,
                    message=(
                        f"Field '{field_name}' in Convention => C record '{rec_name}' "
                        "has non-static position or size."
                    ),
                )
            )
            continue
        start_bit = pos * _BITS_PER_BYTE + first_bit
        intervals.append((start_bit, start_bit + fsize, field_name))

    if not intervals or violations:
        return violations

    intervals.sort()
    covered_end = 0
    prev_field = "<record-start>"
    for start_bit, end_bit, field_name in intervals:
        if start_bit > covered_end:
            gap_bits = start_bit - covered_end
            violations.append(
                AbiViolation(
                    kind="Unintended_Record_Padding_Gap",
                    name=rec_name,
                    file=file_label,
                    line=line_no,
                    message=(
                        f"Convention => C record '{rec_name}' has an unnamed {gap_bits}-bit "
                        f"padding hole (bits {covered_end}..{start_bit - 1}) before "
                        f"field '{field_name}' (after '{prev_field}')."
                    ),
                )
            )
        if end_bit > covered_end:
            covered_end = end_bit
            prev_field = field_name

    if rec_bit_size is not None and rec_bit_size > 0 and covered_end < rec_bit_size:
        trailing_bits = rec_bit_size - covered_end
        violations.append(
            AbiViolation(
                kind="Unintended_Record_Padding_Gap",
                name=rec_name,
                file=file_label,
                line=line_no,
                message=(
                    f"Convention => C record '{rec_name}' has an unnamed {trailing_bits}-bit "
                    f"trailing padding hole (bits {covered_end}..{rec_bit_size - 1}) "
                    f"after field '{prev_field}'."
                ),
            )
        )

    return violations


def _audit_json_record_entry(
    entry: dict[str, Any],
    *,
    fallback_file: str,
    source_c_records: Sequence[SourceCRecord],
    matched_source_keys: set[tuple[str, int]],
    seen_json_records: set[tuple[str, str, int]],
) -> tuple[bool, list[AbiViolation]]:
    """Audit one ``-gnatR2jms`` JSON entry if it represents a ``Convention => C`` record.

    Args:
        entry: Decoded ``-gnatR2jms`` JSON object.
        fallback_file: Fallback JSON file path when ``location`` is absent.
        source_c_records: ``Convention => C`` records discovered in Ada sources.
        matched_source_keys: Mutable set recording ``(file, line)`` of matched Ada records.
        seen_json_records: Mutable deduplication set across build profiles.

    Returns:
        Tuple ``(counted_as_c_record, discovered_violations)``.
    """
    raw_fields = entry.get("record")
    if not isinstance(raw_fields, list):
        return (False, [])

    rec_name = str(entry["name"]).strip()
    loc_file, loc_line = _parse_json_location(entry.get("location"), fallback_file)
    src_match = _match_source_c_record(
        rec_name.rsplit(".", 1)[-1].lower(),
        loc_file,
        source_c_records,
    )
    raw_conv = str(entry.get("Convention", entry.get("convention", ""))).strip()
    if raw_conv.upper() not in {"C", "C_PASS_BY_COPY"} and src_match is None:
        return (False, [])

    report_file = src_match.file if src_match is not None else loc_file
    report_line = src_match.line if src_match is not None else loc_line
    dedup_rec_key = (rec_name.lower(), report_file, report_line)
    if dedup_rec_key in seen_json_records:
        return (False, [])
    seen_json_records.add(dedup_rec_key)

    entry_violations: list[AbiViolation] = []
    rec_bit_size = _extract_json_record_bit_size(entry)
    if src_match is not None:
        matched_source_keys.add((src_match.file, src_match.line))
        if not src_match.has_explicit_size or rec_bit_size is None:
            entry_violations.append(
                AbiViolation(
                    kind="Missing_Explicit_C_Record_Size",
                    name=rec_name,
                    file=report_file,
                    line=report_line,
                    message=(
                        f"Convention => C record '{rec_name}' must declare an "
                        "explicit Size or Object_Size aspect/clause."
                    ),
                )
            )
    elif rec_bit_size is None or (bool(raw_fields) and rec_bit_size <= 0):
        entry_violations.append(
            AbiViolation(
                kind="Missing_Explicit_C_Record_Size",
                name=rec_name,
                file=report_file,
                line=report_line,
                message=(
                    f"Convention => C record '{rec_name}' lacks an explicit "
                    "positive integer Size / Object_Size in -gnatR2jms JSON."
                ),
            )
        )

    entry_violations.extend(
        _check_record_field_gaps(
            rec_name=rec_name,
            file_label=report_file,
            line_no=report_line,
            raw_fields=raw_fields,
            rec_bit_size=rec_bit_size,
        )
    )
    return (True, entry_violations)


def audit_abi_representations(
    split_files: Sequence[SplitSourceFile],
    json_files: Sequence[Path],
    *,
    project_dir: Path,
) -> tuple[int, list[AbiViolation]]:
    """Run Check 4: ``Convention => CPP`` guard and ``-gnatR2jms`` ``Convention => C`` ABI audit.

    Args:
        split_files: Pre-split project source files.
        json_files: Discovered ``*.json`` representation files under object directories.
        project_dir: Resolved project root directory.

    Returns:
        Tuple ``(abi_records_checked, abi_violations)``.
    """
    violations = _scan_cpp_convention_violations(split_files)
    source_c_records = _collect_source_c_records(split_files)
    matched_source_keys: set[tuple[str, int]] = set()
    seen_json_records: set[tuple[str, str, int]] = set()
    abi_records_checked = 0

    for json_path in json_files:
        try:
            raw_text = json_path.read_text(encoding="utf-8")
        except OSError, UnicodeDecodeError:
            continue
        fallback_file = _rel_posix(json_path, project_dir)
        for entry in _decode_gnat_rep_json(raw_text):
            counted, entry_violations = _audit_json_record_entry(
                entry,
                fallback_file=fallback_file,
                source_c_records=source_c_records,
                matched_source_keys=matched_source_keys,
                seen_json_records=seen_json_records,
            )
            if counted:
                abi_records_checked += 1
            violations.extend(entry_violations)

    for src_rec in source_c_records:
        if (src_rec.file, src_rec.line) in matched_source_keys:
            continue
        abi_records_checked += 1
        if not src_rec.has_explicit_size:
            violations.append(
                AbiViolation(
                    kind="Missing_Explicit_C_Record_Size",
                    name=src_rec.name,
                    file=src_rec.file,
                    line=src_rec.line,
                    message=(
                        f"Convention => C record '{src_rec.name}' must declare an "
                        "explicit Size or Object_Size aspect/clause."
                    ),
                )
            )

    return (abi_records_checked, violations)


def _append_capped_section(
    lines: list[str],
    heading: str,
    bullets: Sequence[str],
) -> None:
    """Append a Markdown section capped so the digest stays ``<= 80`` lines.

    Args:
        lines: Mutable Markdown output line list.
        heading: Level-2 section title without ``##``.
        bullets: Formatted bullet lines to include.
    """
    if not bullets:
        return
    remaining_budget = _MAX_MD_LINES - len(lines) - 3
    if remaining_budget <= 0:
        return
    limit = min(_MAX_MD_SECTION_ITEMS, remaining_budget)
    lines.extend(("", f"## {heading}"))
    lines.extend(bullets[:limit])
    omitted = len(bullets) - limit
    if omitted > 0:
        lines.append(f"- ... ({omitted} additional finding(s) omitted)")


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render the audit report dictionary as a compact (``<= 80``-line) Markdown digest.

    Args:
        report: Canonical audit report dictionary from ``audit_project``.

    Returns:
        Formatted Markdown report string ending with a trailing newline.
    """
    badge = "PASS" if report["passed"] else "FAIL"
    mode_label = "hot-path (static-only)" if report["hot_path"] else "host/cold"
    lines: list[str] = [
        f"# Ada 2022 Quality, Stack & ABI Audit [{badge}]",
        "",
        f"- **Project**: `{report['project_dir']}`",
        f"- **Artifacts Found**: `{report['artifacts_found']}` | "
        f"**Stack Cap**: `{report['max_stack_bytes']} B` (`{mode_label}`)",
        f"- **GPR/Pragma Issues**: `{len(report['gpr_issues'])}` | "
        f"**Escape Hatches**: `{len(report['escape_hatches'])}` "
        f"(`{report['undocumented_escape_hatches_count']}` undocumented)",
        f"- **Stack Frames Checked**: `{report['stack_frames_checked']}` "
        f"(`{len(report['stack_violations'])}` violation(s)) | "
        f"**ABI Records Checked**: `{report['abi_records_checked']}` "
        f"(`{len(report['abi_violations'])}` violation(s))",
    ]

    gpr_bullets = [
        f"- `{item['file']}:{item['line']}` [{item['kind']}]: {item['message']}"
        for item in report["gpr_issues"]
    ]
    _append_capped_section(lines, "GPR & Pragma Hygiene Issues", gpr_bullets)

    hatch_bullets = [
        f"- `{item['file']}:{item['line']}` [{item['kind']}] "
        f"**{'JUSTIFIED' if item['justified'] else 'UNDOCUMENTED'}**"
        f"{' - ' + item['justification'] if item['justification'] else ''}"
        for item in report["escape_hatches"]
    ]
    _append_capped_section(lines, "Escape-Hatch SAFETY Inventory", hatch_bullets)

    stack_bullets = [
        f"- `{item['file']}:{item['line']}` `{item['symbol']}` "
        f"(`{item['bytes']} B`, `{item['qualifier']}`): {item['message']}"
        for item in report["stack_violations"]
    ]
    _append_capped_section(lines, "Stack Usage Violations", stack_bullets)

    abi_bullets = [
        f"- `{item['file']}:{item['line']}` `{item['name']}` "
        f"[{item['kind']}]: {item['message']}"
        for item in report["abi_violations"]
    ]
    _append_capped_section(lines, "ABI & Representation Violations", abi_bullets)

    return "\n".join(lines[:_MAX_MD_LINES]) + "\n"


def audit_project(options: AuditOptions) -> dict[str, Any]:
    """Execute all four Ada 2022 quality gates on ``options.project_dir``.

    Args:
        options: Configured ``AuditOptions`` instance.

    Returns:
        Deterministic dictionary matching the JSON report contract.

    Raises:
        AuditError: If ``project_dir`` does not exist or ``max_stack_bytes <= 0``.
    """
    resolved_project = options.project_dir.resolve()
    if not resolved_project.is_dir():
        raise AuditError(f"Project directory does not exist: {resolved_project}")
    if options.max_stack_bytes <= 0:
        raise AuditError(
            f"--max-stack-bytes must be positive, got {options.max_stack_bytes}"
        )

    effective_max_stack = (
        min(options.max_stack_bytes, _HOT_PATH_MAX_STACK_BYTES)
        if options.hot_path
        else options.max_stack_bytes
    )

    split_files, toml_files = _load_split_files(
        _collect_project_files(resolved_project),
        resolved_project,
    )
    su_files, json_files = discover_build_artifacts(
        resolved_project,
        options.obj_dir,
    )

    gpr_issues = audit_gpr_and_pragma_hygiene(
        split_files,
        toml_files,
        allow_gnat_extensions=options.allow_gnat_extensions,
    )
    escape_hatches = audit_escape_hatches(split_files)
    undocumented_count = sum(1 for item in escape_hatches if not item.justified)
    stack_frames_checked, stack_violations = audit_stack_usage(
        su_files,
        project_dir=resolved_project,
        effective_max_bytes=effective_max_stack,
        hot_path=options.hot_path,
    )
    abi_records_checked, abi_violations = audit_abi_representations(
        split_files,
        json_files,
        project_dir=resolved_project,
    )

    passed = (
        (bool(su_files) or options.allow_missing_artifacts)
        and not gpr_issues
        and undocumented_count == 0
        and not stack_violations
        and not abi_violations
    )

    return {
        "project_dir": str(resolved_project),
        "artifacts_found": bool(su_files or json_files),
        "max_stack_bytes": effective_max_stack,
        "hot_path": options.hot_path,
        "gpr_issues": [item.to_dict() for item in gpr_issues],
        "escape_hatches": [item.to_dict() for item in escape_hatches],
        "undocumented_escape_hatches_count": undocumented_count,
        "stack_frames_checked": stack_frames_checked,
        "stack_violations": [item.to_dict() for item in stack_violations],
        "abi_records_checked": abi_records_checked,
        "abi_violations": [item.to_dict() for item in abi_violations],
        "passed": passed,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for ``audit_ada_quality.py``.

    Returns:
        Configured ``argparse.ArgumentParser`` instance.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Audit ISO Ada 2022 GPR hygiene, '--  SAFETY:' escape-hatch comments, "
            "GNAT .su stack frames, and -gnatR2jms Convention => C ABI layouts."
        ),
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path(),
        help="Root directory of the Ada 2022 / Alire crate (default: current directory).",
    )
    parser.add_argument(
        "--obj-dir",
        type=Path,
        default=None,
        help="Optional object directory override for .su and -gnatR2jms .json artifacts.",
    )
    parser.add_argument(
        "--max-stack-bytes",
        type=int,
        default=_DEFAULT_MAX_STACK_BYTES,
        help=f"Maximum per-subprogram stack frame bytes (default: {_DEFAULT_MAX_STACK_BYTES}).",
    )
    parser.add_argument(
        "--hot-path",
        action="store_true",
        help=(
            f"Enforce {_HOT_PATH_MAX_STACK_BYTES} B max stack (unless a smaller "
            "--max-stack-bytes was passed) and reject non-static .su frames."
        ),
    )
    parser.add_argument(
        "--allow-gnat-extensions",
        action="store_true",
        help="Permit non-standard GNAT -gnatX / -gnatX0 extensions when explicitly requested.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        dest="output_format",
        help="Output report format (default: markdown).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 if any quality gate fails or .su artifacts are missing.",
    )
    parser.add_argument(
        "--allow-missing-artifacts",
        action="store_true",
        help="Allow missing GNAT .su artifacts under --strict (source-only audit).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for ``audit_ada_quality.py``.

    Args:
        argv: Optional command-line argument sequence (defaults to ``sys.argv[1:]``).

    Returns:
        Exit code (``0`` on success, ``1`` on ``--strict`` failure, ``2`` on CLI error).
    """
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    options = AuditOptions(
        project_dir=args.project_dir,
        obj_dir=args.obj_dir,
        max_stack_bytes=args.max_stack_bytes,
        hot_path=args.hot_path,
        allow_gnat_extensions=args.allow_gnat_extensions,
        allow_missing_artifacts=args.allow_missing_artifacts,
    )
    try:
        report = audit_project(options)
    except AuditError as exc:
        sys.stderr.write(f"[ERROR] {exc}\n")
        return 2

    if args.output_format == "json":
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(render_markdown_report(report))

    if args.strict and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
