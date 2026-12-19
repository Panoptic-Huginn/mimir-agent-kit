#!/usr/bin/env python3
"""Audit GNATprove SARIF/text proof artifacts, SPARK waivers, and ghost symbols.

Parses ``gnatprove.sarif``, ``gnatprove.out``, and ``*.spark`` artifacts inside a
SPARK 2014 / Ada 2022 project, inventories ``SPARK_Mode => Off``, ``pragma Assume``,
``Potentially_Invalid``, and ``pragma Annotate (GNATprove, ...)`` waivers across Ada
sources, optionally checks compiled binaries via ``nm`` for residual ``___ghost_``
symbols, and emits either a compact Markdown digest or structured JSON report.
"""

import argparse
import fnmatch
import json
import re
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import] - invokes resolved nm binary with static argv
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final


if TYPE_CHECKING:
    from collections.abc import Sequence


_IGNORED_SCAN_DIRS: Final[frozenset[str]] = frozenset({
    ".git",
    ".pixi",
    ".venv",
    "__pycache__",
    "alire",
    "bin",
    "lib",
    "obj",
})
_ADA_SOURCE_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".adc",
    ".adb",
    ".ads",
    ".gpr",
})
_BINARY_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".a",
    ".dylib",
    ".elf",
    ".o",
    ".so",
})
_CANONICAL_PROVER_KEYS: Final[tuple[str, ...]] = (
    "cvc5",
    "z3",
    "altergo",
    "Trivial",
    "Flow",
)
_PRECEDING_COMMENT_WINDOW: Final[int] = 3
_HEADER_SPAN_LIMIT: Final[int] = 2
_ANNOTATE_MIN_ARGS: Final[int] = 2
_ANNOTATE_JUSTIFICATION_ARGS: Final[int] = 4
_MAX_SNIPPET_LEN: Final[int] = 160
_MAX_MD_ITEMS: Final[int] = 20

_FLOW_RULE_TOKENS: Final[tuple[str, ...]] = (
    "DEPENDS",
    "FLOW",
    "GLOBAL",
    "INITIALIZ",
    "TERMINAT",
    "ALIAS",
)
_UNPROVED_MSG_TOKENS: Final[tuple[str, ...]] = (
    "might fail",
    "might not be",
    "unproved",
    "not proved",
    "cannot prove",
    "check failed",
)

_PRAGMA_SPARK_OFF_RE: Final[re.Pattern[str]] = re.compile(
    r"\bpragma\s+SPARK_Mode\s*\(\s*Off\s*\)\s*;",
    re.IGNORECASE,
)
_ASPECT_SPARK_OFF_RE: Final[re.Pattern[str]] = re.compile(
    r"\bSPARK_Mode\s*=>\s*Off\b",
    re.IGNORECASE,
)
_PRAGMA_ASSUME_START_RE: Final[re.Pattern[str]] = re.compile(
    r"\bpragma\s+Assume\s*\(",
    re.IGNORECASE,
)
_PRAGMA_ANNOTATE_START_RE: Final[re.Pattern[str]] = re.compile(
    r"\bpragma\s+Annotate\s*\(",
    re.IGNORECASE,
)
_PRAGMA_WARNINGS_START_RE: Final[re.Pattern[str]] = re.compile(
    r"\bpragma\s+Warnings\s*\(",
    re.IGNORECASE,
)
_POTENTIALLY_INVALID_RE: Final[re.Pattern[str]] = re.compile(
    r"\bPotentially_Invalid\b",
    re.IGNORECASE,
)
_VALID_ATTR_RE: Final[re.Pattern[str]] = re.compile(
    r"'Valid(?:_Scalars)?\b",
    re.IGNORECASE,
)
_ADA_STRING_LITERAL_RE: Final[re.Pattern[str]] = re.compile(r'"((?:[^"]|"")*)"')
_PLACEHOLDER_INDEX_RE: Final[re.Pattern[str]] = re.compile(r"\{(\d+)\}")
_INLINE_CE_RE: Final[re.Pattern[str]] = re.compile(
    r"\((e\.g\.\s+when\s+[^)]+)\)",
    re.IGNORECASE,
)
_OUT_DIAG_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?P<file>[^:\n]+):(?P<line>\d+):(?:\d+:)?\s*"
    r"(?P<level>low|medium|high|error|warning):\s*(?P<msg>.+)$",
    re.IGNORECASE,
)
_OUT_INFO_PROVED_RE: Final[re.Pattern[str]] = re.compile(
    r"^[^:\n]+:\d+:(?:\d+:)?\s*info:\s*(?P<msg>.*\bproved\b.*)$",
    re.IGNORECASE,
)
_OUT_INFO_VC_COUNT_RE: Final[re.Pattern[str]] = re.compile(
    r"(?P<name>cvc5|z3|alt-?ergo|trivial):\s*(?P<count>\d+)\s*VCs?\b",
    re.IGNORECASE,
)
_OUT_SUMMARY_ROW_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?P<cat>[A-Za-z][A-Za-z -]*?)\s{2,}"
    r"(?P<total>\d+|\.)\s+"
    r"(?P<flow>\d+|\.)\s+"
    r"(?P<provers>\d+(?:\s*\([^)]*\))?|\.)\s+"
    r"(?P<justified>\d+|\.)\s+"
    r"(?P<unproved>\d+|\.)\s*$"
)
_PROVER_SHARE_RE: Final[re.Pattern[str]] = re.compile(
    r"(?P<name>[A-Za-z0-9_-]+)(?:\s+(?P<pct>\d+)%)?"
)


class AuditError(RuntimeError):
    """Raised when CLI inputs or external binary inspection prerequisites fail."""


@dataclass(slots=True, frozen=True, kw_only=True)
class UnprovedCheck:
    """Single unproved verification condition or flow error."""

    rule_id: str
    level: str
    message: str
    file: str
    line: int
    counterexample: str | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this unproved check to the canonical JSON schema dictionary.

        Returns:
            Dictionary matching the ``unproved_checks`` element schema.
        """
        return {
            "rule_id": self.rule_id,
            "level": self.level,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "counterexample": self.counterexample,
        }


@dataclass(slots=True, frozen=True, kw_only=True)
class WaiverRecord:
    """Single inventoried SPARK proof/mode/validity waiver in project sources."""

    kind: str
    file: str
    line: int
    snippet: str
    justified: bool
    justification: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this waiver to the canonical JSON schema dictionary.

        Returns:
            Dictionary matching the ``waivers`` element schema.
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
class ParsedProofData:
    """Aggregated proof results extracted from GNATprove artifacts."""

    unproved_checks: list[UnprovedCheck]
    warnings_count: int
    prover_stats: dict[str, int]


@dataclass(slots=True, frozen=True, kw_only=True)
class WarningSuppressionSpan:
    """Justified ``pragma Warnings (GNATprove, Off, ...)`` source span."""

    file_name: str
    rel_file: str
    start_line: int
    end_line: int
    pattern: str


def _normalize_prover_key(raw_name: str) -> str:
    """Map GNATprove prover labels onto canonical ``prover_stats`` keys.

    Args:
        raw_name: Raw prover label from SARIF, ``.spark``, or ``gnatprove.out``.

    Returns:
        Canonical prover key string.
    """
    lowered = raw_name.strip().lower()
    if lowered == "cvc5":
        return "cvc5"
    if lowered == "z3":
        return "z3"
    if lowered in {"altergo", "alt-ergo", "alt_ergo"}:
        return "altergo"
    if lowered == "trivial":
        return "Trivial"
    if lowered == "flow":
        return "Flow"
    return raw_name.strip()


def _empty_prover_stats() -> dict[str, int]:
    """Create an initialized ``prover_stats`` mapping with all canonical keys.

    Returns:
        Fresh dictionary mapping canonical prover keys to ``0``.
    """
    return dict.fromkeys(_CANONICAL_PROVER_KEYS, 0)


def discover_gnatprove_artifacts(
    project_dir: Path,
    obj_dir: Path | None = None,
) -> tuple[Path | None, Path | None]:
    """Locate ``gnatprove.sarif`` and ``gnatprove.out`` for a SPARK project.

    Args:
        project_dir: Root directory of the SPARK/Alire workspace.
        obj_dir: Optional object or ``gnatprove`` directory override.

    Returns:
        Tuple ``(sarif_path, out_path)`` with ``None`` for any absent artifact.
    """
    candidate_dirs: list[Path] = []
    if obj_dir is not None:
        resolved_obj = obj_dir.resolve()
        candidate_dirs.extend((resolved_obj, resolved_obj / "gnatprove"))
        if resolved_obj.is_dir():
            candidate_dirs.extend(
                sorted(p for p in resolved_obj.rglob("gnatprove") if p.is_dir())
            )
    else:
        default_gp = project_dir / "obj" / "gnatprove"
        candidate_dirs.append(default_gp)
        if project_dir.is_dir():
            for gp_dir in sorted(project_dir.rglob("gnatprove")):
                if not gp_dir.is_dir():
                    continue
                rel_parts = gp_dir.relative_to(project_dir).parts
                if any(part in {".git", ".pixi", "alire"} for part in rel_parts):
                    continue
                if gp_dir not in candidate_dirs:
                    candidate_dirs.append(gp_dir)

    for gp_dir in candidate_dirs:
        sarif_candidate = gp_dir / "gnatprove.sarif"
        out_candidate = gp_dir / "gnatprove.out"
        has_sarif = sarif_candidate.is_file()
        has_out = out_candidate.is_file()
        if has_sarif or has_out:
            return (
                sarif_candidate if has_sarif else None,
                out_candidate if has_out else None,
            )
    return (None, None)


def _format_sarif_message(msg_obj: object, *, quote_args: bool = False) -> str:
    """Expand SARIF message text and positional ``{N}`` argument placeholders.

    Args:
        msg_obj: ``result["message"]`` dictionary or string from SARIF JSON.
        quote_args: Wrap substituted positional arguments in double quotes to match
            GNATprove's ``pragma Warnings`` pattern matcher.

    Returns:
        Formatted human-readable diagnostic message string.
    """
    if isinstance(msg_obj, str):
        return msg_obj.strip()
    if not isinstance(msg_obj, dict):
        return ""
    raw_text = str(msg_obj.get("text", "")).strip()
    raw_args = msg_obj.get("arguments")
    if not isinstance(raw_args, list) or not raw_args:
        return raw_text

    def _replace(match: re.Match[str]) -> str:
        idx = int(match.group(1))
        if 0 <= idx < len(raw_args):
            val = str(raw_args[idx])
            return f'"{val}"' if quote_args else val
        return match.group(0)

    return _PLACEHOLDER_INDEX_RE.sub(_replace, raw_text)


def _extract_sarif_location(result: dict[str, Any]) -> tuple[str, int]:
    """Extract primary ``(file_uri, start_line)`` from a SARIF result entry.

    Args:
        result: SARIF result dictionary.

    Returns:
        Tuple of ``(file_string, line_number)``.
    """
    locations = result.get("locations")
    if not isinstance(locations, list) or not locations:
        return ("", 0)
    first_loc = locations[0]
    if not isinstance(first_loc, dict):
        return ("", 0)
    phys = first_loc.get("physicalLocation")
    if not isinstance(phys, dict):
        return ("", 0)
    artifact = phys.get("artifactLocation")
    region = phys.get("region")
    uri = str(artifact.get("uri", "")).strip() if isinstance(artifact, dict) else ""
    line = int(region.get("startLine", 0)) if isinstance(region, dict) else 0
    return (uri, line)


def _append_unique(target: list[str], text: str) -> None:
    """Append non-empty ``text`` to ``target`` if not already present.

    Args:
        target: Mutable accumulator list.
        text: Candidate string to append.
    """
    if text and text not in target:
        target.append(text)


def _collect_sarif_code_flow_messages(code_flows: object, target: list[str]) -> None:
    """Extract counterexample trace messages from SARIF ``codeFlows`` structures.

    Args:
        code_flows: Raw ``result.get("codeFlows")`` value.
        target: Mutable list receiving unique trace messages.
    """
    if not isinstance(code_flows, list):
        return
    thread_flows = [
        tflow
        for flow in code_flows
        if isinstance(flow, dict)
        for tflow in flow.get("threadFlows", [])
        if isinstance(tflow, dict)
    ]
    for tflow in thread_flows:
        for loc_wrap in tflow.get("locations", []):
            loc = loc_wrap.get("location") if isinstance(loc_wrap, dict) else None
            if isinstance(loc, dict):
                _append_unique(target, _format_sarif_message(loc.get("message")))


def _extract_sarif_counterexample(
    result: dict[str, Any],
    message_text: str,
) -> str | None:
    """Extract counterexample variable bindings from a SARIF result if present.

    Args:
        result: SARIF result dictionary.
        message_text: Formatted primary result message.

    Returns:
        Compact counterexample summary string, or ``None`` when unavailable.
    """
    pieces: list[str] = []
    props = result.get("properties")
    if isinstance(props, dict) and "counterexample" in props:
        ce_val = props["counterexample"]
        if isinstance(ce_val, str):
            _append_unique(pieces, ce_val.strip())
        elif isinstance(ce_val, dict) and ce_val:
            _append_unique(pieces, ", ".join(f"{k} = {v}" for k, v in ce_val.items()))
        elif isinstance(ce_val, list) and ce_val:
            _append_unique(pieces, ", ".join(str(item) for item in ce_val))

    related = result.get("relatedLocations")
    if isinstance(related, list):
        for rel in related:
            if isinstance(rel, dict):
                _append_unique(pieces, _format_sarif_message(rel.get("message")))

    _collect_sarif_code_flow_messages(result.get("codeFlows"), pieces)

    if not pieces:
        inline_match = _INLINE_CE_RE.search(message_text)
        if inline_match is not None:
            _append_unique(pieces, inline_match.group(1).strip())

    return "; ".join(pieces) if pieces else None


def _is_unproved_sarif_result(
    *,
    kind: str,
    level: str,
    rule_id: str,
    message_text: str,
) -> bool:
    """Determine whether a non-passing SARIF entry represents an unproved check.

    Args:
        kind: Lowercased SARIF ``kind`` field.
        level: Lowercased SARIF ``level`` field.
        rule_id: SARIF ``ruleId`` identifier.
        message_text: Formatted diagnostic message.

    Returns:
        ``True`` if the result is an unproved VC or flow check failure.
    """
    if kind == "fail" or level == "error":
        return True
    upper_rule = rule_id.upper()
    if upper_rule.startswith("VC_"):
        return True
    lowered_msg = message_text.lower()
    return any(token in lowered_msg for token in _UNPROVED_MSG_TOKENS)


def _record_sarif_prover_hint(
    result: dict[str, Any],
    rule_id: str,
    message_text: str,
    fallback_stats: dict[str, int],
) -> None:
    """Record prover attribution hints from a passing SARIF result.

    Args:
        result: Passing SARIF result dictionary.
        rule_id: Result rule identifier.
        message_text: Formatted result message.
        fallback_stats: Mutable prover count dictionary updated in place.
    """
    props = result.get("properties")
    if isinstance(props, dict):
        prover_prop = props.get("prover")
        if isinstance(prover_prop, str) and prover_prop.strip():
            key = _normalize_prover_key(prover_prop)
            fallback_stats[key] = fallback_stats.get(key, 0) + 1
            return
        provers_map = props.get("provers")
        if isinstance(provers_map, dict) and provers_map:
            for p_name in provers_map:
                key = _normalize_prover_key(str(p_name))
                fallback_stats[key] = fallback_stats.get(key, 0) + 1
            return

    lowered_msg = message_text.lower()
    for token, key in (
        ("cvc5", "cvc5"),
        ("z3", "z3"),
        ("alt-ergo", "altergo"),
        ("altergo", "altergo"),
    ):
        if token in lowered_msg:
            fallback_stats[key] = fallback_stats.get(key, 0) + 1
            return

    upper_rule = rule_id.upper()
    if any(tok in upper_rule for tok in _FLOW_RULE_TOKENS) or "flow" in lowered_msg:
        fallback_stats["Flow"] = fallback_stats.get("Flow", 0) + 1
    else:
        fallback_stats["Trivial"] = fallback_stats.get("Trivial", 0) + 1


def _parse_spark_unit_stats(gnatprove_dir: Path) -> dict[str, int] | None:
    """Extract exact per-prover VC and flow counts from ``*.spark`` JSON files.

    Args:
        gnatprove_dir: Directory containing ``*.spark`` per-unit JSON files.

    Returns:
        Populated ``prover_stats`` dictionary if ``*.spark`` files exist, else ``None``.
    """
    spark_files = sorted(gnatprove_dir.glob("*.spark"))
    if not spark_files:
        return None

    stats = _empty_prover_stats()
    found_any = False
    for spark_file in spark_files:
        try:
            payload = json.loads(spark_file.read_text(encoding="utf-8"))
        except OSError, UnicodeDecodeError, json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue

        for flow_entry in payload.get("flow", []):
            if isinstance(flow_entry, dict) and flow_entry.get("severity") == "info":
                stats["Flow"] += 1
                found_any = True

        for proof_entry in payload.get("proof", []):
            if not isinstance(proof_entry, dict):
                continue
            entry_stats = proof_entry.get("stats")
            if isinstance(entry_stats, dict) and entry_stats:
                for raw_prover, p_info in entry_stats.items():
                    count = (
                        int(p_info.get("count", 1)) if isinstance(p_info, dict) else 1
                    )
                    key = _normalize_prover_key(str(raw_prover))
                    stats[key] = stats.get(key, 0) + count
                    found_any = True
            elif proof_entry.get("severity") == "info":
                how = str(proof_entry.get("how_proved", "Trivial"))
                key = _normalize_prover_key(how)
                stats[key] = stats.get(key, 0) + 1
                found_any = True

    return stats if found_any else None


def _parse_provers_cell(cell_text: str, target_stats: dict[str, int]) -> None:
    """Parse a ``gnatprove.out`` ``Provers`` summary cell such as ``9 (CVC5 78%, Trivial 22%)``.

    Args:
        cell_text: Raw ``Provers`` cell text from ``gnatprove.out``.
        target_stats: Mutable prover stats mapping updated in place.
    """
    stripped = cell_text.strip()
    if stripped == "." or not stripped:
        return
    if "(" not in stripped or not stripped.endswith(")"):
        if stripped.isdigit():
            target_stats["Trivial"] += int(stripped)
        return

    count_part, inner = stripped[:-1].split("(", 1)
    total_count = int(count_part.strip()) if count_part.strip().isdigit() else 0
    if total_count <= 0:
        return

    shares: list[tuple[str, int | None]] = []
    for piece in inner.split(","):
        match = _PROVER_SHARE_RE.search(piece.strip())
        if match is not None:
            key = _normalize_prover_key(match.group("name"))
            pct_raw = match.group("pct")
            shares.append((key, int(pct_raw) if pct_raw is not None else None))

    if not shares:
        target_stats["Trivial"] += total_count
        return
    if len(shares) == 1:
        only_key = shares[0][0]
        target_stats[only_key] = target_stats.get(only_key, 0) + total_count
        return

    allocated = 0
    for idx, (key, pct) in enumerate(shares):
        if idx == len(shares) - 1:
            portion = max(0, total_count - allocated)
        elif pct is not None:
            portion = max(1, round((total_count * pct) / 100)) if pct > 0 else 0
            portion = min(portion, max(0, total_count - allocated))
        else:
            portion = total_count // len(shares)
        target_stats[key] = target_stats.get(key, 0) + portion
        allocated += portion


def _record_out_info_line(raw_line: str, info_stats: dict[str, int]) -> bool:
    """Parse a ``file:line:col: info: ... proved`` diagnostic into ``info_stats``.

    Args:
        raw_line: Trimmed line from ``gnatprove.out``.
        info_stats: Mutable prover stats dictionary updated in place.

    Returns:
        ``True`` if ``raw_line`` matched an ``info: ... proved`` diagnostic.
    """
    info_match = _OUT_INFO_PROVED_RE.match(raw_line)
    if info_match is None:
        return False
    msg = info_match.group("msg")
    vc_matches = list(_OUT_INFO_VC_COUNT_RE.finditer(msg))
    if vc_matches:
        for vc_match in vc_matches:
            key = _normalize_prover_key(vc_match.group("name"))
            info_stats[key] = info_stats.get(key, 0) + int(vc_match.group("count"))
    else:
        lowered = msg.lower()
        if any(
            tok in lowered
            for tok in ("initialization", "dependencies", "terminat", "flow", "alias")
        ):
            info_stats["Flow"] += 1
        else:
            info_stats["Trivial"] += 1
    return True


def _record_out_summary_row(
    raw_line: str,
    table_stats: dict[str, int],
) -> int:
    """Parse one ``Summary of SPARK analysis`` row and return its unproved count.

    Args:
        raw_line: Raw line from ``gnatprove.out``.
        table_stats: Mutable prover stats dictionary updated in place.

    Returns:
        Integer unproved count reported on this non-total row (or ``-N`` for a ``Total`` row).
    """
    row_match = _OUT_SUMMARY_ROW_RE.match(raw_line)
    if row_match is None:
        return 0
    category = row_match.group("cat").strip().lower()
    unproved_cell = row_match.group("unproved")
    unproved_val = int(unproved_cell) if unproved_cell.isdigit() else 0
    if category == "spark analysis results":
        return 0
    if category == "total":
        return -unproved_val
    flow_cell = row_match.group("flow")
    if flow_cell.isdigit():
        table_stats["Flow"] += int(flow_cell)
    _parse_provers_cell(row_match.group("provers"), table_stats)
    return unproved_val


def _parse_gnatprove_out(
    out_file: Path,
) -> tuple[list[UnprovedCheck], int, dict[str, int], int]:
    """Parse ``gnatprove.out`` diagnostics and summary table.

    Args:
        out_file: Path to ``gnatprove.out``.

    Returns:
        Tuple ``(unproved_checks, warnings_count, summary_prover_stats, table_unproved_total)``.
    """
    unproved: list[UnprovedCheck] = []
    warnings_count = 0
    table_stats = _empty_prover_stats()
    info_stats = _empty_prover_stats()
    table_unproved_total = 0

    try:
        lines = out_file.read_text(encoding="utf-8").splitlines()
    except OSError, UnicodeDecodeError:
        return (unproved, warnings_count, table_stats, table_unproved_total)

    for raw_line in lines:
        stripped_line = raw_line.strip()
        if _record_out_info_line(stripped_line, info_stats):
            continue
        diag_match = _OUT_DIAG_RE.match(stripped_line)
        if diag_match is not None:
            sev = diag_match.group("level").lower()
            msg = diag_match.group("msg").strip()
            if sev == "warning" and not any(
                tok in msg.lower() for tok in _UNPROVED_MSG_TOKENS
            ):
                warnings_count += 1
            else:
                ce_match = _INLINE_CE_RE.search(msg)
                unproved.append(
                    UnprovedCheck(
                        rule_id="VC_UNPROVED",
                        level=sev,
                        message=msg,
                        file=diag_match.group("file").strip(),
                        line=int(diag_match.group("line")),
                        counterexample=(
                            ce_match.group(1).strip() if ce_match is not None else None
                        ),
                    )
                )
            continue

        row_unproved = _record_out_summary_row(raw_line, table_stats)
        if row_unproved < 0:
            table_unproved_total = max(table_unproved_total, -row_unproved)
        else:
            table_unproved_total += row_unproved

    chosen_stats = table_stats if sum(table_stats.values()) > 0 else info_stats
    return (unproved, warnings_count, chosen_stats, table_unproved_total)


def _is_sarif_warning_suppressed(
    result: dict[str, Any],
    *,
    file_uri: str,
    line_no: int,
    suppressions: Sequence[WarningSuppressionSpan],
) -> bool:
    """Check whether a SARIF warning is covered by SARIF or source suppressions.

    Args:
        result: SARIF result dictionary.
        file_uri: Artifact URI from the SARIF location.
        line_no: 1-based line number of the warning.
        suppressions: Justified ``pragma Warnings (GNATprove, Off, ...)`` spans.

    Returns:
        ``True`` if the warning is suppressed with a documented justification.
    """
    raw_supps = result.get("suppressions")
    if isinstance(raw_supps, list) and raw_supps:
        rejected = any(
            isinstance(item, dict) and item.get("status") == "rejected"
            for item in raw_supps
        )
        if not rejected:
            return True

    raw_msg = result.get("message")
    msg_text = _format_sarif_message(raw_msg)
    quoted_msg_text = _format_sarif_message(raw_msg, quote_args=True)
    uri_name = Path(file_uri).name if file_uri else ""
    for span in suppressions:
        file_matches = file_uri in {span.rel_file, span.file_name} or (
            bool(uri_name) and uri_name == span.file_name
        )
        if not file_matches or not (span.start_line <= line_no <= span.end_line):
            continue
        if fnmatch.fnmatchcase(msg_text, span.pattern) or fnmatch.fnmatchcase(
            quoted_msg_text,
            span.pattern,
        ):
            return True
    return False


def _parse_gnatprove_sarif(
    sarif_file: Path,
    seen_keys: set[tuple[str, int, str]],
    suppressions: Sequence[WarningSuppressionSpan] = (),
) -> tuple[list[UnprovedCheck], int, dict[str, int]]:
    """Parse ``gnatprove.sarif`` results into unproved checks, warnings, and prover hints.

    Args:
        sarif_file: Path to ``gnatprove.sarif``.
        seen_keys: Mutable deduplication set of ``(file, line, message)`` keys.
        suppressions: Justified ``pragma Warnings (GNATprove, Off, ...)`` spans.

    Returns:
        Tuple ``(unproved_checks, warnings_count, fallback_prover_stats)``.

    Raises:
        AuditError: If the SARIF JSON file cannot be read or decoded.
    """
    try:
        sarif_payload = json.loads(sarif_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuditError(f"Failed parsing SARIF file {sarif_file}: {exc}") from exc

    unproved: list[UnprovedCheck] = []
    warnings_count = 0
    fallback_stats = _empty_prover_stats()
    runs = sarif_payload.get("runs", []) if isinstance(sarif_payload, dict) else []
    results = [
        res
        for run in runs
        if isinstance(run, dict)
        for res in run.get("results", [])
        if isinstance(res, dict)
    ]

    for res in results:
        kind = str(res.get("kind", "")).strip().lower()
        level = str(res.get("level", "")).strip().lower()
        rule_id = str(res.get("ruleId", "")).strip() or "GNATPROVE"
        raw_msg = res.get("message")
        msg_text = _format_sarif_message(raw_msg)

        is_pass = kind == "pass" or (
            level in {"none", "note"}
            and not any(tok in msg_text.lower() for tok in _UNPROVED_MSG_TOKENS)
        )
        if is_pass:
            _record_sarif_prover_hint(res, rule_id, msg_text, fallback_stats)
            continue

        file_uri, line_no = _extract_sarif_location(res)
        if _is_unproved_sarif_result(
            kind=kind,
            level=level,
            rule_id=rule_id,
            message_text=msg_text,
        ):
            dedup_key = (file_uri, line_no, msg_text)
            if dedup_key not in seen_keys:
                seen_keys.add(dedup_key)
                unproved.append(
                    UnprovedCheck(
                        rule_id=rule_id,
                        level=level or "warning",
                        message=msg_text,
                        file=file_uri,
                        line=line_no,
                        counterexample=_extract_sarif_counterexample(res, msg_text),
                    )
                )
        elif level == "warning" and not _is_sarif_warning_suppressed(
            res,
            file_uri=file_uri,
            line_no=line_no,
            suppressions=suppressions,
        ):
            warnings_count += 1

    return (unproved, warnings_count, fallback_stats)


def parse_proof_artifacts(
    sarif_file: Path | None,
    out_file: Path | None,
    suppressions: Sequence[WarningSuppressionSpan] = (),
) -> ParsedProofData:
    """Parse discovered ``gnatprove.sarif``, ``gnatprove.out``, and ``*.spark`` artifacts.

    Args:
        sarif_file: Optional path to ``gnatprove.sarif``.
        out_file: Optional path to ``gnatprove.out``.
        suppressions: Justified ``pragma Warnings (GNATprove, Off, ...)`` spans.

    Returns:
        Aggregated ``ParsedProofData`` containing unproved checks, warnings, and prover counts.
    """
    unproved: list[UnprovedCheck] = []
    seen_keys: set[tuple[str, int, str]] = set()
    warnings_count = 0
    sarif_fallback_stats = _empty_prover_stats()

    if sarif_file is not None:
        unproved, warnings_count, sarif_fallback_stats = _parse_gnatprove_sarif(
            sarif_file,
            seen_keys,
            suppressions,
        )

    out_stats = _empty_prover_stats()
    table_unproved_total = 0
    if out_file is not None:
        out_unproved, out_warnings, out_stats, table_unproved_total = (
            _parse_gnatprove_out(out_file)
        )
        for item in out_unproved:
            dedup_key = (item.file, item.line, item.message)
            if dedup_key not in seen_keys:
                seen_keys.add(dedup_key)
                unproved.append(item)
        if sarif_file is None:
            warnings_count += out_warnings

    if table_unproved_total > len(unproved):
        missing_count = table_unproved_total - len(unproved)
        out_name = out_file.name if out_file is not None else "gnatprove.out"
        unproved.extend(
            UnprovedCheck(
                rule_id="VC_SUMMARY_UNPROVED",
                level="error",
                message=f"Summary table reports unproved check #{idx + 1}",
                file=out_name,
                line=0,
                counterexample=None,
            )
            for idx in range(missing_count)
        )

    gp_dir = (
        sarif_file.parent
        if sarif_file is not None
        else (out_file.parent if out_file is not None else None)
    )
    spark_stats = _parse_spark_unit_stats(gp_dir) if gp_dir is not None else None
    if spark_stats is not None:
        prover_stats = spark_stats
    elif sum(out_stats.values()) > 0:
        prover_stats = out_stats
    else:
        prover_stats = sarif_fallback_stats

    return ParsedProofData(
        unproved_checks=unproved,
        warnings_count=warnings_count,
        prover_stats=prover_stats,
    )


def _split_ada_code_and_comment(line: str) -> tuple[str, str]:
    """Split a single Ada/GPR source line into non-comment code and inline comment text.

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


def _find_adjacent_comment(
    *,
    start_line: int,
    end_line: int,
    code_lines: Sequence[str],
    comment_lines: Sequence[str],
) -> str:
    """Locate a non-empty ``--`` comment on the waiver line(s) or within 3 preceding lines.

    Args:
        start_line: 1-based start line of the waiver construct.
        end_line: 1-based end line of the waiver construct.
        code_lines: 0-indexed list of comment-stripped code strings per line.
        comment_lines: 0-indexed list of stripped comment strings per line.

    Returns:
        Combined justification comment text, or empty string if undocumented.
    """
    inline_parts = [
        comment_lines[line_no - 1]
        for line_no in range(start_line, min(end_line, len(comment_lines)) + 1)
        if comment_lines[line_no - 1]
    ]
    if inline_parts:
        return " ".join(inline_parts)

    collected: list[str] = []
    comments_seen = 0
    idx = start_line - 2
    while idx >= 0 and comments_seen < _PRECEDING_COMMENT_WINDOW:
        code_piece = code_lines[idx].strip()
        comment_piece = comment_lines[idx]
        if not code_piece and comment_piece:
            collected.append(comment_piece)
            comments_seen += 1
            idx -= 1
            continue
        if not code_piece and not comment_piece:
            break
        if (
            ";" not in code_piece
            and not collected
            and (start_line - 1 - idx) <= _HEADER_SPAN_LIMIT
        ):
            if comment_piece:
                collected.append(comment_piece)
                comments_seen += 1
            idx -= 1
            continue
        break

    collected.reverse()
    return " ".join(collected)


def _extract_balanced_parens(text: str, open_paren_idx: int) -> tuple[str, int] | None:
    """Extract balanced parenthesized content respecting Ada double-quoted strings.

    Args:
        text: Comment-stripped source text.
        open_paren_idx: Index of the opening ``(`` character in ``text``.

    Returns:
        Tuple ``(inner_content, end_index_after_close_paren)``, or ``None`` if unbalanced.
    """
    depth = 0
    in_string = False
    idx = open_paren_idx
    length = len(text)
    while idx < length:
        ch = text[idx]
        if ch == '"':
            in_string = not in_string
        elif not in_string:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return (text[open_paren_idx + 1 : idx], idx + 1)
        idx += 1
    return None


def _split_top_level_args(arg_text: str) -> list[str]:
    """Split comma-separated pragma arguments while respecting quotes and nested parens.

    Args:
        arg_text: Inner text inside ``pragma Name (...)``.

    Returns:
        List of trimmed top-level argument strings.
    """
    args: list[str] = []
    current: list[str] = []
    depth = 0
    in_string = False
    for ch in arg_text:
        if ch == '"':
            in_string = not in_string
            current.append(ch)
        elif not in_string and ch == "(":
            depth += 1
            current.append(ch)
        elif not in_string and ch == ")":
            depth = max(0, depth - 1)
            current.append(ch)
        elif not in_string and depth == 0 and ch == ",":
            args.append("".join(current).strip())
            current.clear()
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args


def _extract_ada_string_value(expr: str) -> str:
    """Extract concatenated string content from an Ada pragma argument expression.

    Args:
        expr: Raw pragma argument (optionally prefixed with ``Reason =>``).

    Returns:
        Unquoted string value (or trimmed identifier expression if non-quoted).
    """
    cleaned = expr.strip()
    if "=>" in cleaned:
        _, cleaned = cleaned.split("=>", 1)
        cleaned = cleaned.strip()
    literals = [
        m.group(1).replace('""', '"') for m in _ADA_STRING_LITERAL_RE.finditer(cleaned)
    ]
    if literals:
        return "".join(literals).strip()
    return cleaned.strip('"').strip()


def _collapse_snippet(raw_text: str) -> str:
    """Collapse multi-line Ada source text into a compact single-line snippet.

    Args:
        raw_text: Raw matched construct text.

    Returns:
        Whitespace-collapsed snippet truncated to ``_MAX_SNIPPET_LEN`` chars.
    """
    collapsed = " ".join(raw_text.strip().split())
    if len(collapsed) > _MAX_SNIPPET_LEN:
        return f"{collapsed[: _MAX_SNIPPET_LEN - 3]}..."
    return collapsed


def _iter_ada_source_files(project_dir: Path) -> list[Path]:
    """Return sorted Ada/SPARK/GPR source files under ``project_dir``.

    Args:
        project_dir: Root directory of the SPARK workspace.

    Returns:
        Sorted list of candidate ``.ads``, ``.adb``, ``.gpr``, and ``gnat.adc`` files.
    """
    if not project_dir.is_dir():
        return []
    matched: list[Path] = []
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(project_dir).parts
        if any(part in _IGNORED_SCAN_DIRS for part in rel_parts[:-1]):
            continue
        if (
            path.suffix.lower() in _ADA_SOURCE_SUFFIXES
            or path.name.lower() == "gnat.adc"
        ):
            matched.append(path)
    return matched


def _unit_has_valid_check(source_path: Path, code_map: dict[Path, str]) -> bool:
    """Check whether a compilation unit (spec or body) uses ``'Valid`` or ``'Valid_Scalars``.

    Args:
        source_path: Path to the file declaring ``Potentially_Invalid``.
        code_map: Precomputed comment-stripped code per file path.

    Returns:
        ``True`` if ``'Valid`` or ``'Valid_Scalars`` appears in the unit's non-comment code.
    """
    own_code = code_map.get(source_path, "")
    if _VALID_ATTR_RE.search(own_code) is not None:
        return True
    suffix = source_path.suffix.lower()
    if suffix == ".ads":
        sibling = source_path.with_suffix(".adb")
    elif suffix == ".adb":
        sibling = source_path.with_suffix(".ads")
    else:
        return False
    return _VALID_ATTR_RE.search(code_map.get(sibling, "")) is not None


def _scan_single_file_waivers(
    source_path: Path,
    *,
    rel_file: str,
    code_lines: Sequence[str],
    comment_lines: Sequence[str],
    unit_validates_inputs: bool,
) -> list[WaiverRecord]:
    """Scan a single pre-split Ada/GPR file for all 4 SPARK waiver categories.

    Args:
        source_path: Path to the source file being scanned.
        rel_file: POSIX path relative to ``project_dir``.
        code_lines: Comment-stripped code lines.
        comment_lines: Extracted inline/full-line comments.
        unit_validates_inputs: Whether the enclosing unit invokes ``'Valid``/``'Valid_Scalars``.

    Returns:
        List of ``WaiverRecord`` items discovered in ``source_path``.
    """
    del source_path
    clean_code = "\n".join(code_lines)
    records: list[WaiverRecord] = []

    for pattern in (_PRAGMA_SPARK_OFF_RE, _ASPECT_SPARK_OFF_RE):
        for match in pattern.finditer(clean_code):
            start_line = clean_code.count("\n", 0, match.start()) + 1
            end_line = clean_code.count("\n", 0, match.end()) + 1
            comment = _find_adjacent_comment(
                start_line=start_line,
                end_line=end_line,
                code_lines=code_lines,
                comment_lines=comment_lines,
            )
            records.append(
                WaiverRecord(
                    kind="SPARK_Mode_Off",
                    file=rel_file,
                    line=start_line,
                    snippet=_collapse_snippet(match.group(0)),
                    justified=bool(comment),
                    justification=comment,
                )
            )

    for match in _PRAGMA_ASSUME_START_RE.finditer(clean_code):
        open_idx = match.end() - 1
        extracted = _extract_balanced_parens(clean_code, open_idx)
        end_idx = extracted[1] if extracted is not None else match.end()
        if end_idx < len(clean_code) and clean_code[end_idx] == ";":
            end_idx += 1
        start_line = clean_code.count("\n", 0, match.start()) + 1
        end_line = clean_code.count("\n", 0, end_idx) + 1
        comment = _find_adjacent_comment(
            start_line=start_line,
            end_line=end_line,
            code_lines=code_lines,
            comment_lines=comment_lines,
        )
        records.append(
            WaiverRecord(
                kind="Pragma_Assume",
                file=rel_file,
                line=start_line,
                snippet=_collapse_snippet(clean_code[match.start() : end_idx]),
                justified=bool(comment),
                justification=comment,
            )
        )

    for match in _PRAGMA_ANNOTATE_START_RE.finditer(clean_code):
        open_idx = match.end() - 1
        extracted = _extract_balanced_parens(clean_code, open_idx)
        if extracted is None:
            continue
        inner_args_text, end_idx = extracted
        if end_idx < len(clean_code) and clean_code[end_idx] == ";":
            end_idx += 1
        args = _split_top_level_args(inner_args_text)
        if len(args) < _ANNOTATE_MIN_ARGS:
            continue
        if args[0].lower() != "gnatprove" or args[1].lower() not in {
            "false_positive",
            "intentional",
        }:
            continue

        start_line = clean_code.count("\n", 0, match.start()) + 1
        end_line = clean_code.count("\n", 0, end_idx) + 1
        arg4_reason = (
            _extract_ada_string_value(args[3])
            if len(args) >= _ANNOTATE_JUSTIFICATION_ARGS
            else ""
        )
        comment = _find_adjacent_comment(
            start_line=start_line,
            end_line=end_line,
            code_lines=code_lines,
            comment_lines=comment_lines,
        )
        justification = arg4_reason or comment
        records.append(
            WaiverRecord(
                kind="Pragma_Annotate",
                file=rel_file,
                line=start_line,
                snippet=_collapse_snippet(clean_code[match.start() : end_idx]),
                justified=bool(justification),
                justification=justification,
            )
        )

    for match in _POTENTIALLY_INVALID_RE.finditer(clean_code):
        start_line = clean_code.count("\n", 0, match.start()) + 1
        raw_line = code_lines[start_line - 1]
        comment = _find_adjacent_comment(
            start_line=start_line,
            end_line=start_line,
            code_lines=code_lines,
            comment_lines=comment_lines,
        )
        justified = unit_validates_inputs or bool(comment)
        justification = comment or (
            "Validated via 'Valid / 'Valid_Scalars in unit"
            if unit_validates_inputs
            else ""
        )
        records.append(
            WaiverRecord(
                kind="Potentially_Invalid",
                file=rel_file,
                line=start_line,
                snippet=_collapse_snippet(raw_line),
                justified=justified,
                justification=justification,
            )
        )

    records.sort(key=lambda item: (item.line, item.kind))
    return records


def _scan_file_warning_suppressions(
    *,
    file_name: str,
    rel_file: str,
    code_lines: Sequence[str],
    comment_lines: Sequence[str],
) -> list[WarningSuppressionSpan]:
    """Collect justified ``pragma Warnings (GNATprove, Off, ...)`` spans in one file.

    Args:
        file_name: Basename of the Ada source file.
        rel_file: POSIX path relative to ``project_dir``.
        code_lines: Comment-stripped source lines.
        comment_lines: Extracted inline/full-line comments.

    Returns:
        List of ``WarningSuppressionSpan`` ranges active in the file.
    """
    clean_code = "\n".join(code_lines)
    total_lines = max(1, len(code_lines))
    active_offs: dict[str, int] = {}
    spans: list[WarningSuppressionSpan] = []

    for match in _PRAGMA_WARNINGS_START_RE.finditer(clean_code):
        extracted = _extract_balanced_parens(clean_code, match.end() - 1)
        if extracted is None:
            continue
        args = _split_top_level_args(extracted[0])
        if len(args) < _PRECEDING_COMMENT_WINDOW or args[0].lower() != "gnatprove":
            continue
        mode = args[1].lower()
        pattern = _extract_ada_string_value(args[2])
        if not pattern:
            continue
        start_line = clean_code.count("\n", 0, match.start()) + 1
        end_line = clean_code.count("\n", 0, extracted[1]) + 1

        if mode == "off":
            reason_arg = (
                _extract_ada_string_value(args[3])
                if len(args) >= _ANNOTATE_JUSTIFICATION_ARGS
                else ""
            )
            comment = _find_adjacent_comment(
                start_line=start_line,
                end_line=end_line,
                code_lines=code_lines,
                comment_lines=comment_lines,
            )
            if reason_arg or comment:
                active_offs.setdefault(pattern, start_line)
        elif mode == "on" and pattern in active_offs:
            spans.append(
                WarningSuppressionSpan(
                    file_name=file_name,
                    rel_file=rel_file,
                    start_line=active_offs.pop(pattern),
                    end_line=end_line,
                    pattern=pattern,
                )
            )

    spans.extend(
        WarningSuppressionSpan(
            file_name=file_name,
            rel_file=rel_file,
            start_line=off_line,
            end_line=total_lines,
            pattern=pat,
        )
        for pat, off_line in active_offs.items()
    )
    return spans


def collect_justified_warning_suppressions(
    project_dir: Path,
) -> list[WarningSuppressionSpan]:
    """Collect justified ``pragma Warnings (GNATprove, Off, ...)`` spans across sources.

    Args:
        project_dir: Root directory of the SPARK project.

    Returns:
        List of justified warning suppression spans.
    """
    spans: list[WarningSuppressionSpan] = []
    for path in _iter_ada_source_files(project_dir):
        try:
            raw_lines = path.read_text(encoding="utf-8").splitlines()
        except OSError, UnicodeDecodeError:
            continue
        pairs = [_split_ada_code_and_comment(line) for line in raw_lines]
        spans.extend(
            _scan_file_warning_suppressions(
                file_name=path.name,
                rel_file=path.relative_to(project_dir).as_posix(),
                code_lines=[p[0] for p in pairs],
                comment_lines=[p[1] for p in pairs],
            )
        )
    return spans


def scan_project_waivers(project_dir: Path) -> list[WaiverRecord]:
    """Inventory all SPARK waivers and validity boundary contracts under ``project_dir``.

    Args:
        project_dir: Root directory of the SPARK project.

    Returns:
        Ordered list of ``WaiverRecord`` entries across project source files.
    """
    source_files = _iter_ada_source_files(project_dir)
    split_cache: dict[Path, tuple[list[str], list[str]]] = {}
    code_map: dict[Path, str] = {}

    for path in source_files:
        try:
            raw_lines = path.read_text(encoding="utf-8").splitlines()
        except OSError, UnicodeDecodeError:
            continue
        pairs = [_split_ada_code_and_comment(line) for line in raw_lines]
        c_lines = [p[0] for p in pairs]
        m_lines = [p[1] for p in pairs]
        split_cache[path] = (c_lines, m_lines)
        code_map[path] = "\n".join(c_lines)

    all_waivers: list[WaiverRecord] = []
    for path in source_files:
        if path not in split_cache:
            continue
        c_lines, m_lines = split_cache[path]
        rel_file = path.relative_to(project_dir).as_posix()
        unit_valid = _unit_has_valid_check(path, code_map)
        all_waivers.extend(
            _scan_single_file_waivers(
                path,
                rel_file=rel_file,
                code_lines=c_lines,
                comment_lines=m_lines,
                unit_validates_inputs=unit_valid,
            )
        )
    return all_waivers


def _collect_binary_targets(target_path: Path) -> list[Path]:
    """Collect binary/object/archive files to inspect with ``nm``.

    Args:
        target_path: File or directory supplied to ``--check-ghost-stripping``.

    Returns:
        Sorted list of binary files.

    Raises:
        AuditError: If ``target_path`` does not exist.
    """
    if not target_path.exists():
        raise AuditError(f"Ghost-stripping target path does not exist: {target_path}")
    if target_path.is_file():
        return [target_path]

    candidates: list[Path] = []
    for item in sorted(target_path.rglob("*")):
        if not item.is_file():
            continue
        if item.suffix.lower() in _BINARY_SUFFIXES or (
            not item.suffix and "gnatprove" not in item.parts
        ):
            candidates.append(item)
    return candidates


def check_ghost_symbols(target_path: Path, project_dir: Path) -> list[str]:
    """Inspect object/archive/ELF/Mach-O symbol tables via ``nm`` for ``___ghost_``.

    Args:
        target_path: File or directory of compiled object/library/executable artifacts.
        project_dir: Project root used for clean relative path reporting.

    Returns:
        Sorted list of ``"<file>:<symbol>"`` matches containing ``___ghost_``.

    Raises:
        AuditError: If ``target_path`` is missing or ``nm`` cannot be found on ``PATH``.
    """
    binaries = _collect_binary_targets(target_path)
    if not binaries:
        return []

    nm_bin = shutil.which("nm")
    if nm_bin is None:
        raise AuditError(
            "Cannot verify ghost stripping: 'nm' utility not found on PATH"
        )

    leaked: set[str] = set()
    for bin_file in binaries:
        completed = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - resolved nm binary with fixed argv
            [nm_bin, str(bin_file)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            continue
        try:
            rel_label = bin_file.resolve().relative_to(project_dir.resolve()).as_posix()
        except ValueError:
            rel_label = bin_file.name

        for raw_line in completed.stdout.splitlines():
            if "___ghost_" not in raw_line:
                continue
            tokens = raw_line.strip().split()
            symbol = tokens[-1] if tokens else raw_line.strip()
            leaked.add(f"{rel_label}:{symbol}")

    return sorted(leaked)


def render_markdown_report(report: dict[str, Any]) -> str:
    """Format the audit report payload as a compact (<60-line) Markdown digest.

    Args:
        report: Canonical audit report dictionary.

    Returns:
        Formatted Markdown string ending with a trailing newline.
    """
    status_badge = "PASS" if report["passed"] else "FAIL"
    provers = report["prover_stats"]
    prover_summary = ", ".join(f"{k}={v}" for k, v in provers.items())
    lines: list[str] = [
        f"# SPARK Formal Proof & Waiver Audit [{status_badge}]",
        "",
        f"- **Project**: `{report['project_dir']}`",
        f"- **Artifacts Found**: `{report['artifacts_found']}` "
        f"(SARIF: `{report['sarif_path'] or 'none'}`, Out: `{report['out_path'] or 'none'}`)",
        f"- **Unproved VCs**: `{report['unproved_count']}` | "
        f"**Warnings**: `{report['warnings_count']}`",
        f"- **Prover Stats**: {prover_summary}",
        f"- **Waivers**: `{len(report['waivers'])}` total "
        f"(`{report['undocumented_waivers_count']}` undocumented) | "
        f"**Residual Ghost Symbols**: `{report['ghost_symbols_found']}`",
    ]

    unproved: list[dict[str, Any]] = report["unproved_checks"]
    if unproved:
        lines.extend(("", "## Unproved Checks"))
        for item in unproved[:_MAX_MD_ITEMS]:
            ce_suffix = (
                f" (counterexample: `{item['counterexample']}`)"
                if item["counterexample"]
                else ""
            )
            lines.append(
                f"- `{item['file']}:{item['line']}` [{item['level']}/{item['rule_id']}]: "
                f"{item['message']}{ce_suffix}"
            )

    waivers: list[dict[str, Any]] = report["waivers"]
    if waivers:
        lines.extend(("", "## Waiver & Boundary Inventory"))
        for item in waivers[:_MAX_MD_ITEMS]:
            tag = "JUSTIFIED" if item["justified"] else "UNDOCUMENTED"
            reason = f" - {item['justification']}" if item["justification"] else ""
            lines.append(
                f"- `{item['file']}:{item['line']}` [{item['kind']}] **{tag}**{reason}"
            )

    ghosts: list[str] = report["ghost_symbols"]
    if ghosts:
        lines.extend(("", "## Leaked Ghost Symbols"))
        lines.extend(f"- `{sym}`" for sym in ghosts[:_MAX_MD_ITEMS])

    return "\n".join(lines) + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for ``audit_spark_proofs.py``.

    Returns:
        Configured ``argparse.ArgumentParser`` instance.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Parse GNATprove SARIF/out artifacts, audit SPARK waivers, and "
            "optionally check compiled binaries for residual ___ghost_ symbols."
        ),
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path(),
        help="Root directory of the SPARK / Alire crate (default: current directory).",
    )
    parser.add_argument(
        "--obj-dir",
        type=Path,
        default=None,
        help="Optional object or gnatprove directory override.",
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
        help=(
            "Exit with status 1 if proof artifacts are missing (unless "
            "--allow-missing-artifacts), any VC is unproved, warnings exist, "
            "any waiver is undocumented, or ghost symbols remain."
        ),
    )
    parser.add_argument(
        "--allow-missing-artifacts",
        action="store_true",
        help="Allow missing gnatprove.sarif/gnatprove.out under --strict.",
    )
    parser.add_argument(
        "--check-ghost-stripping",
        type=Path,
        default=None,
        metavar="PATH",
        help="Optional .o/.a/binary file or directory to inspect via nm for ___ghost_.",
    )
    return parser


def audit_project(
    *,
    project_dir: Path,
    obj_dir: Path | None = None,
    allow_missing_artifacts: bool = False,
    ghost_target: Path | None = None,
) -> dict[str, Any]:
    """Run the full SPARK proof, waiver, and optional ghost-stripping audit.

    Args:
        project_dir: Root directory of the SPARK/Alire project.
        obj_dir: Optional object/gnatprove directory override.
        allow_missing_artifacts: Permit missing GNATprove artifacts when computing ``passed``.
        ghost_target: Optional binary file or directory for ``___ghost_`` inspection.

    Returns:
        Canonical report dictionary matching the JSON output schema.

    Raises:
        AuditError: If ``project_dir`` does not exist or artifact/binary parsing fails.
    """
    resolved_project = project_dir.resolve()
    if not resolved_project.is_dir():
        raise AuditError(f"Project directory does not exist: {resolved_project}")

    sarif_file, out_file = discover_gnatprove_artifacts(resolved_project, obj_dir)
    artifacts_found = sarif_file is not None or out_file is not None
    suppressions = collect_justified_warning_suppressions(resolved_project)
    proof_data = parse_proof_artifacts(sarif_file, out_file, suppressions)
    waivers = scan_project_waivers(resolved_project)
    undocumented_count = sum(1 for item in waivers if not item.justified)
    ghost_symbols = (
        check_ghost_symbols(ghost_target, resolved_project)
        if ghost_target is not None
        else []
    )

    unproved_count = len(proof_data.unproved_checks)
    ghost_count = len(ghost_symbols)
    passed = (
        (artifacts_found or allow_missing_artifacts)
        and unproved_count == 0
        and proof_data.warnings_count == 0
        and undocumented_count == 0
        and ghost_count == 0
    )

    return {
        "project_dir": str(resolved_project),
        "artifacts_found": artifacts_found,
        "sarif_path": str(sarif_file) if sarif_file is not None else None,
        "out_path": str(out_file) if out_file is not None else None,
        "unproved_checks": [item.to_dict() for item in proof_data.unproved_checks],
        "unproved_count": unproved_count,
        "warnings_count": proof_data.warnings_count,
        "prover_stats": proof_data.prover_stats,
        "waivers": [item.to_dict() for item in waivers],
        "undocumented_waivers_count": undocumented_count,
        "ghost_symbols": ghost_symbols,
        "ghost_symbols_found": ghost_count,
        "passed": passed,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for ``audit_spark_proofs.py``.

    Args:
        argv: Optional command-line argument sequence (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code (``0`` on success, ``1`` on strict failure, ``2`` on CLI error).
    """
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        report = audit_project(
            project_dir=args.project_dir,
            obj_dir=args.obj_dir,
            allow_missing_artifacts=args.allow_missing_artifacts,
            ghost_target=args.check_ghost_stripping,
        )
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
