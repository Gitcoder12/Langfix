import os
import sys
import ast
import re
import subprocess
import argparse
import json
import hashlib
import tempfile
from typing import List, Tuple, Dict, Any
from concurrent.futures import ThreadPoolExecutor
from rich.console import Console
from rich.panel import Panel
from radon.complexity import cc_visit
from lang_registry import LANGUAGE_RULES, language_for_extension
from fixer import fix_file, validate_code

console = Console()
CACHE_VERSION = 2

def load_cache(cache_file: str) -> Dict[str, Any]:
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as cache_stream:
                payload = json.load(cache_stream)
            if payload.get("version") == CACHE_VERSION and isinstance(payload.get("files"), dict):
                return payload["files"]
        except (OSError, ValueError, AttributeError):
            pass
    return {}

def save_cache(cache_file: str, cache: Dict[str, Any]):
    try:
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        temporary_file = cache_file + ".tmp"
        with open(temporary_file, "w", encoding="utf-8") as cache_stream:
            json.dump({"version": CACHE_VERSION, "files": cache}, cache_stream, indent=2)
        os.replace(temporary_file, cache_file)
    except OSError:
        pass

def get_file_hash(file_path: str) -> str:
    hasher = hashlib.md5()
    try:
        with open(file_path, "rb") as f:
            hasher.update(f.read())
        return hasher.hexdigest()
    except Exception:
        return "error"

def security_scan(code_content: str, ext: str) -> List[str]:
    issues = []
    if re.search(r'(?i)(password|api_key|secret|token|passwd)\s*=\s*["\'][a-zA-Z0-9_\-]+["\']', code_content):
        issues.append("Hardcoded secret/password")
    if re.search(r'(?i)(execute|query)\s*\(\s*["\'](SELECT|INSERT|UPDATE|DELETE)', code_content):
        issues.append("Potential SQL Injection")
    if ext in ['.py', '.php', '.js', '.ts']:
        if re.search(r'\b(eval|exec)\s*\(', code_content):
            issues.append("Dangerous eval()/exec()")
    if ext in ['.js', '.ts']:
        if re.search(r'child_process', code_content):
            issues.append("Node.js child_process execution")
    if ext == '.php':
        if re.search(r'(shell_exec|system|passthru)\s*\(', code_content):
            issues.append("PHP shell execution risk")
    return issues

def check_syntax(file_path: str, ext: str) -> str:
    language = language_for_extension(ext)
    if not language:
        return "SKIPPED (Unsupported language)"
    try:
        with open(file_path, "r", encoding="utf-8") as source:
            result = validate_code(source.read(), language)
        if result["status"] == "passed":
            return "OK"
        if result["status"] == "failed":
            return result["message"]
        return f"SKIPPED ({result['message']})"
    except Exception as exc:
        return f"Error: {exc}"

def check_complexity(code_content: str, ext: str) -> List[str]:
    notes = []
    if ext == '.py':
        try:
            for block in cc_visit(code_content):
                if block.complexity > 10:
                    notes.append(f"'{block.name}' too complex ({block.complexity})")
        except Exception:
            pass
    return notes

def check_documentation(code_content: str, ext: str) -> Tuple[int, List[str]]:
    doc_score = 100
    notes = []
    if ext == '.py':
        try:
            tree = ast.parse(code_content)
            missing_docs, total_defs = 0, 0
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                    total_defs += 1
                    if not ast.get_docstring(node):
                        missing_docs += 1
            if total_defs > 0 and missing_docs > 0:
                doc_score = max(0, 100 - int((missing_docs / total_defs) * 100))
                notes.append(f"{missing_docs}/{total_defs} missing docstrings")
        except Exception:
            pass
    return doc_score, notes

def auto_fix(file_path: str, ext: str) -> str:
    language = language_for_extension(ext)
    if not language:
        return "No fixer for this language"
    try:
        result = fix_file(file_path, use_formatter=True, apply=True)
        return result["diff"] if result["changed"] else (result["formatter_note"] or "No changes needed")
    except Exception as exc:
        return f"Auto-fix skipped: {exc}"

def analyze_file(file_path: str) -> Dict[str, Any]:
    ext = os.path.splitext(file_path)[1]
    supported = {ext for rules in LANGUAGE_RULES.values() for ext in rules['extensions']}
    
    if ext not in supported:
        return {"file": file_path, "score": 100, "vibe": "IGNORED", "note": "Unsupported"}

    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            code_content = f.read()
    except Exception:
        return {"file": file_path, "score": 0, "vibe": "ERROR", "note": "Could not read"}

    syntax_status = check_syntax(file_path, ext)
    if syntax_status != "OK" and "SKIPPED" not in syntax_status:
        return {"file": file_path, "score": 0, "vibe": "FAIL", "note": f"Syntax Error: {syntax_status}"}

    sec_issues = security_scan(code_content, ext)
    if sec_issues:
        return {"file": file_path, "score": 10, "vibe": "FAIL", "note": f"Security Risk: {', '.join(sec_issues)}"}

    comp_issues = check_complexity(code_content, ext)
    if comp_issues:
        return {"file": file_path, "score": 30, "vibe": "FAIL", "note": f"Performance Risk: {', '.join(comp_issues)}"}

    doc_score, doc_notes = check_documentation(code_content, ext)
    
    format_score = 100
    if ext == '.py':
        try:
            res = subprocess.run(["black", "--check", file_path], capture_output=True, text=True)
            if res.returncode != 0:
                format_score = 50
                doc_notes.append("Needs formatting")
        except FileNotFoundError:
            pass

    final_score = int((format_score + doc_score) / 2)
    vibe = "AWESOME" if final_score == 100 else "GOOD" if final_score >= 70 else "POOR" if final_score >= 40 else "FAIL"
    note = "Perfect code." if final_score == 100 else f"Issues: {', '.join(doc_notes)}"

    return {"file": file_path, "score": final_score, "vibe": vibe, "note": note}

def generate_sarif(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    sarif_results = []
    for res in results:
        if res["score"] < 50:
            sarif_results.append({
                "ruleId": "LANGFIX-ISSUE",
                "level": "error",
                "message": {"text": f"LangFix Score: {res['score']}/100. {res['note']}"},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": res["file"].replace("\\", "/")}}}]
            })
            
    return {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [{
            "tool": {"driver": {"name": "LangFix", "version": "1.3.0", "informationUri": "https://github.com/Gitcoder12/Langfix"}},
            "results": sarif_results
        }]
    }

def process_single_file(filepath: str, fix: bool) -> Dict[str, Any]:
    fix_report = None
    if fix:
        try:
            fix_report = fix_file(filepath, use_formatter=True, apply=True)
        except Exception as exc:
            fix_report = {"changed": False, "diff": "", "error": str(exc)}
    result = analyze_file(filepath)
    if fix_report is not None:
        result["fix"] = {
            "changed": fix_report.get("changed", False),
            "diff": fix_report.get("diff", ""),
            "error": fix_report.get("error"),
            "validation_before": fix_report.get("validation_before"),
            "validation_after": fix_report.get("validation_after"),
            "formatter_note": fix_report.get("formatter_note"),
        }
    return result

def main():
    parser = argparse.ArgumentParser(description="LangFix - Polyglot Static Analysis Engine")
    parser.add_argument("directory", help="Directory to analyze")
    parser.add_argument("--fix", action="store_true", help="Auto-fix formatting issues")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    parser.add_argument("--sarif", action="store_true", help="Output SARIF for GitHub Security")
    parser.add_argument("--workers", type=int, default=4, help="Number of concurrent threads")
    parser.add_argument("--cache-file", help="Optional cache path (defaults to an isolated temporary cache per target directory)")
    args = parser.parse_args()

    target_dir = args.directory
    if not os.path.isdir(target_dir):
        console.print(f"[bold red]Error:[/bold red] '{target_dir}' is not a directory.")
        sys.exit(1)

    if not args.json and not args.sarif:
        console.print(f"\n[bold cyan]🔍 LangFix v1.3.0 | Analyzing {target_dir} (Threads: {args.workers})...[/bold cyan]\n")

    target_identity = os.path.realpath(target_dir).encode("utf-8", errors="replace")
    target_key = hashlib.sha256(target_identity).hexdigest()
    cache_file = args.cache_file or os.path.join(tempfile.gettempdir(), "langfix-cache", f"{target_key}.json")
    cache = load_cache(cache_file) if not args.fix else {}
    new_cache = {}
    files_to_scan = []
    results = []
    
    supported_extensions = {ext for rules in LANGUAGE_RULES.values() for ext in rules['extensions']}
    ignore_dirs = [".git", "venv", "__pycache__", "node_modules", ".github"]
    ignore_files = ["langfix.py", "test_langfix.py"]

    for root, dirs, files in os.walk(target_dir):
        dirs[:] = [d for d in dirs if d not in ignore_dirs]
        for file in files:
            if file in ignore_files: continue
            filepath = os.path.join(root, file)
            ext = os.path.splitext(file)[1]
            
            if ext in supported_extensions:
                file_hash = get_file_hash(filepath)
                cached_entry = cache.get(filepath)
                if (not args.fix and isinstance(cached_entry, dict)
                        and cached_entry.get("hash") == file_hash
                        and isinstance(cached_entry.get("result"), dict)):
                    cached_result = dict(cached_entry["result"])
                    cached_result["cached"] = True
                    results.append(cached_result)
                    new_cache[filepath] = cached_entry
                    if not args.json and not args.sarif:
                        console.print(f"[dim]⏩ Restored {filepath} (cached result)[/dim]")
                    continue
                files_to_scan.append(filepath)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = [(filepath, executor.submit(process_single_file, filepath, args.fix)) for filepath in files_to_scan]
        for filepath, future in futures:
            result = future.result()
            results.append(result)
            if not args.fix:
                new_cache[filepath] = {"hash": get_file_hash(filepath), "result": result}

    total_score = sum(r["score"] for r in results)
    file_count = len(results)
    avg_score = (total_score // file_count) if file_count > 0 else None
    project_vibe = ("SKIPPED" if file_count == 0 else
                    "FAIL" if avg_score < 40 else "POOR" if avg_score < 70 else
                    "GOOD" if avg_score < 100 else "AWESOME")

    if args.sarif:
        sarif_data = generate_sarif(results)
        with open("langfix.sarif", "w") as f:
            json.dump(sarif_data, f, indent=2)
        if not args.json:
            console.print("[bold green]✅ SARIF report saved to langfix.sarif[/bold green]")
            
    elif args.json:
        print(json.dumps({"status": "skipped" if file_count == 0 else "completed", "average_score": avg_score, "vibe": project_vibe, "files_scanned": file_count, "files": results}, indent=2))
        
    elif file_count == 0:
        console.print("[yellow]LangFix skipped: no supported source files were found.[/yellow]")
    else:
        for result in results:
            color = "green" if result["vibe"] == "AWESOME" else "red" if result["vibe"] == "FAIL" else "blue" if result["vibe"] == "GOOD" else "yellow"
            console.print(f"[bold]{result['file']}[/bold]")
            console.print(f"  - Score: [{color}]{result['score']}/100 ({result['vibe']})[/{color}]")
            console.print(f"  - Note: {result['note']}\n")
            if result.get("fix", {}).get("changed"):
                console.print("[bold cyan]Unified fix diff:[/bold cyan]")
                console.print(result["fix"]["diff"])

        project_color = "red" if avg_score < 40 else "yellow" if avg_score < 70 else "blue" if avg_score < 100 else "green"
        panel = Panel(f"Project Average: [{project_color}]{avg_score}/100 ({project_vibe})[/{project_color}]", title="🏁 Final Vibe Check", expand=False)
        console.print(panel)

    if not args.fix:
        save_cache(cache_file, new_cache)

if __name__ == "__main__":
    main()
