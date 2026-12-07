# LangFix — Project Guide

This is the chapter map for the repository. Start with the README for installation and usage; use this guide to move from the user-facing workflow into the implementation.

## Part I — Using LangFix

1. **Run a scan:** `langfix.py` is the CLI entry point.
2. **Understand a finding:** terminal, JSON and SARIF outputs share the same analysis result model.
3. **Review a repair:** `fixer.py` provides preview-first repair behaviour; writes require explicit opt-in.

## Part II — Core chapters

| Chapter | Source | Responsibility |
|---|---|---|
| Language catalogue | `lang_registry.py` | Registered languages, extensions and tool capabilities |
| Detection | `detector.py` | Identify likely source language |
| Repair and validation | `fixer.py` | Validate input and propose conservative changes |
| CLI and reporting | `langfix.py` | Scan orchestration, caching and report presentation |
| Behaviour checks | `test_langfix.py`, `test_demo.py` | Regression coverage |

## Part III — Operating rules

- A language registration does not imply a built-in parser.
- Missing validators must remain visibly skipped, not reported as passing.
- Invalid or unverifiable source must remain unchanged.
- Repair writes require explicit opt-in.
- Scores are heuristic prioritisation signals, not calibrated security or quality measurements.

## Part IV — Further reading

- [README and CLI guide](../README.md)
- [File inventory](../FILE_INDEX.md)
- [Model audit and routing notes](../MODEL_AUDIT_ROUTER.md)
