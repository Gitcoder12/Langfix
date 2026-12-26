"""Run a deterministic, messy-code demonstration of LangFix repairs."""

from __future__ import annotations

import difflib
import random
from dataclasses import dataclass
from typing import Any

from fixer import fix_code


@dataclass(frozen=True)
class DemoCase:
    """Single deterministic input case for the messy-code demonstration."""

    name: str
    language: str
    source: str
    expect_repair: bool


def build_cases(seed: int = 2026) -> list[DemoCase]:
    """Create repeatable messy examples plus deliberately invalid inputs."""
    rng = random.Random(seed)
    cases = []
    for index in range(1, 5):
        padding = " " * rng.randint(1, 5)
        source = f"def calculate_{index}(value):{padding}\n"
        source += f"    doubled = value * 2{padding}\n"
        source += "    return doubled"
        cases.append(DemoCase(f"python-valid-{index}", "python", source, True))
    json_source = '{"project": "LangFix", "active": true, "version": 1}     '
    cases.append(DemoCase("json-valid", "json", json_source, True))
    broken_python = "def broken(value)\n    return value + 1   "
    cases.append(DemoCase("python-invalid", "python", broken_python, False))
    cases.append(
        DemoCase("json-invalid", "json", '{"project": , "active": true}   ', False)
    )
    rng.shuffle(cases)
    return cases


def _evaluate_case(case: DemoCase) -> tuple[dict[str, Any], str]:
    """Evaluate one demo case and return its structured record and fixed output."""
    result = fix_code(case.source, case.language)
    if case.expect_repair:
        passed = bool(result["changed"]) and result["validation_after"]["valid"] is True
    else:
        passed = (
            result["fixed"] == case.source
            and result["validation_before"]["valid"] is False
        )
    record: dict[str, Any] = {
        "name": case.name,
        "language": case.language,
        "expected_repair": case.expect_repair,
        "changed": result["changed"],
        "valid_before": result["validation_before"]["valid"],
        "valid_after": result["validation_after"]["valid"],
        "passed": passed,
        "diff": result["diff"],
    }
    return record, result["fixed"]


def _format_display_diff(original: str, fixed: str) -> str:
    """Render a line-separated unified diff safe for terminal display."""
    lines = list(
        difflib.unified_diff(
            original.splitlines(),
            fixed.splitlines(),
            fromfile="original",
            tofile="fixed",
            lineterm="",
        )
    )
    if original and not original.endswith("\n") and fixed.endswith("\n"):
        lines.append("\\ Added missing final newline")
    return "\n".join(lines)


def _print_case(
    case: DemoCase, record: dict[str, Any], original: str, fixed: str
) -> None:
    """Print one demo case summary and readable diff."""
    status = "PASS" if record["passed"] else "FAIL"
    print(f"[{status}] {case.name} ({case.language})")
    print(f"  validation: {record['valid_before']} -> {record['valid_after']}")
    print(f"  changed: {record['changed']}")
    if record["diff"]:
        print(_format_display_diff(original, fixed))
    elif not case.expect_repair:
        print("  Original preserved: no unsafe repair attempted.")
    print()


def run_demo(*, show: bool = True, seed: int = 2026) -> list[dict[str, Any]]:
    """Run examples and return results; never write source files."""
    results: list[dict[str, Any]] = []
    if show:
        print("\n=== LANGFIX MESSY-CODE DEMO ===")
        print("Preview only: no files are created or overwritten.\n")
    for case in build_cases(seed):
        record, fixed = _evaluate_case(case)
        results.append(record)
        if show:
            _print_case(case, record, case.source, fixed)
    if show:
        passed_count = sum(bool(item["passed"]) for item in results)
        print(f"RESULT: {passed_count}/{len(results)} cases passed")
    if not all(item["passed"] for item in results):
        raise AssertionError("LangFix demo failed; inspect the case output above.")
    return results


if __name__ == "__main__":
    run_demo()
