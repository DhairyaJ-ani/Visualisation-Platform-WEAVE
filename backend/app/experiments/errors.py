"""Deterministic error classification, human explanations, and safe fix proposals."""

import difflib
import json
import re
from dataclasses import dataclass, field
from typing import Any

IMPORT_TO_PIP = {
    "sklearn": "scikit-learn",
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "yaml": "PyYAML",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
}

_TRACE_FILE_RE = re.compile(r'File "([^"]+)", line (\d+)(?:, in ([^\n]+))?')
_EXC_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Warning|Exit)):\s*(.*)$")
_MISSING_MOD_RE = re.compile(r"(?:ModuleNotFoundError|ImportError): No module named ['\"]([^'\"]+)['\"]")
_FILE_NOT_FOUND_RE = re.compile(r"FileNotFoundError: \[Errno 2\] No such file or directory: ['\"]([^'\"]+)['\"]")
_CANT_OPEN_RE = re.compile(r"can't open file ['\"]([^'\"]+)['\"]: \[Errno 2\] No such file or directory")
_ARGPARSE_UNREC_RE = re.compile(r"unrecognized arguments:\s*(.+)")
_ARGPARSE_REQ_RE = re.compile(r"the following arguments are required:\s*(.+)")


@dataclass
class FixProposal:
    error_category: str
    explanation: str
    proposed_patch: dict[str, Any] = field(default_factory=dict)
    safe_to_auto_apply: bool = False
    requires_approval: bool = True


def _extract_traceback_info(stderr_text: str) -> dict[str, Any]:
    lines = stderr_text.splitlines()
    file_matches = list(_TRACE_FILE_RE.finditer(stderr_text))
    last_frame = file_matches[-1] if file_matches else None
    exc_type = None
    exc_msg = None
    for line in reversed(lines):
        m = _EXC_RE.match(line.strip())
        if m:
            exc_type, exc_msg = m.group(1), m.group(2).strip()
            break
    return {
        "failing_file": last_frame.group(1) if last_frame else None,
        "line_number": int(last_frame.group(2)) if last_frame else None,
        "function": last_frame.group(3).strip() if last_frame and last_frame.group(3) else None,
        "exception_type": exc_type,
        "exception_message": exc_msg,
        "traceback_tail": "\n".join(lines[-25:]),
    }


def diagnose_failure(
    *,
    stderr_text: str,
    stdout_text: str,
    exit_code: int | None,
    timed_out: bool,
    setup_error: str | None = None,
    files: dict[str, str] | None = None,
    dataset_refs: list[dict] | None = None,
    dependencies: list[str] | None = None,
    params: dict[str, Any] | None = None,
    entry_command: str = "",
) -> tuple[dict[str, Any], list[FixProposal]]:
    """Analyze a failed run and produce a structured error report + candidate fixes."""
    combined = f"{setup_error or ''}\n{stderr_text}".strip()
    tb = _extract_traceback_info(combined)
    files = files or {}
    dataset_refs = dataset_refs or []
    dependencies = list(dependencies or [])
    params = dict(params or {})
    fixes: list[FixProposal] = []

    if timed_out or exit_code == 124:
        report = {
            "category": "timeout",
            "summary": "Experiment exceeded its wall-clock or CPU time limit.",
            "explanation": "The process was terminated because it ran longer than the configured timeout.",
            "exit_code": exit_code,
            **tb,
        }
        fixes.append(
            FixProposal(
                error_category="timeout",
                explanation="Increase timeout_s / cpu_seconds or reduce dataset/iteration count in params.",
                proposed_patch={"env_config": {"timeout_s": 120.0, "cpu_seconds": 120}},
                safe_to_auto_apply=False,
                requires_approval=True,
            )
        )
        return report, fixes

    if exit_code in {-9, 137} or tb["exception_type"] == "MemoryError":
        report = {
            "category": "resource_limit",
            "summary": "Process was killed due to memory or CPU resource limits.",
            "explanation": "The sandbox terminated the run (SIGKILL / MemoryError) after hitting resource limits.",
            "exit_code": exit_code,
            **tb,
        }
        fixes.append(
            FixProposal(
                error_category="resource_limit",
                explanation="Raise memory_mb limit to 2048 MB or reduce batch/sample size.",
                proposed_patch={"env_config": {"memory_mb": 2048}},
                safe_to_auto_apply=False,
                requires_approval=True,
            )
        )
        return report, fixes

    if setup_error:
        report = {
            "category": "setup_failed",
            "summary": setup_error[:240],
            "explanation": f"Experiment environment preparation failed before execution: {setup_error}",
            "exit_code": exit_code,
            **tb,
        }
        return report, fixes

    mod_match = _MISSING_MOD_RE.search(combined)
    if mod_match:
        mod_name = mod_match.group(1).split(".")[0]
        pkg_name = IMPORT_TO_PIP.get(mod_name, mod_name)
        report = {
            "category": "missing_dependency",
            "summary": f"Missing Python module '{mod_name}'.",
            "explanation": f"Code attempted to import '{mod_name}', which is not installed in the experiment environment.",
            "missing_package": pkg_name,
            "exit_code": exit_code,
            **tb,
        }
        next_deps = dependencies if pkg_name in dependencies else [*dependencies, pkg_name]
        fixes.append(
            FixProposal(
                error_category="missing_dependency",
                explanation=f"Add '{pkg_name}' to experiment dependencies and install it in an isolated environment (requires approval).",
                proposed_patch={"dependencies": next_deps},
                safe_to_auto_apply=False,
                requires_approval=True,
            )
        )
        return report, fixes

    cant_open = _CANT_OPEN_RE.search(combined)
    if cant_open:
        raw_missing = cant_open.group(1)
        missing_script = raw_missing.removeprefix("/work/").rsplit("/", 1)[-1]
        py_files = [k for k in files if k.endswith(".py")]
        candidates = difflib.get_close_matches(missing_script, list(files.keys()), n=1, cutoff=0.4)
        if not candidates and "main.py" in files:
            candidates = ["main.py"]
        elif not candidates and len(py_files) == 1:
            candidates = [py_files[0]]
        report = {
            "category": "incorrect_configuration",
            "summary": f"Entry script '{missing_script}' does not exist in the experiment workspace.",
            "explanation": f"entry_command ({entry_command!r}) tried to run '{missing_script}', which was not staged.",
            "missing_file": missing_script,
            "exit_code": exit_code,
            **tb,
        }
        if candidates:
            fixes.append(
                FixProposal(
                    error_category="incorrect_configuration",
                    explanation=f"Update entry_command to run existing staged file '{candidates[0]}'.",
                    proposed_patch={"entry_command": f"python {candidates[0]}"},
                    safe_to_auto_apply=True,
                    requires_approval=False,
                )
            )
        return report, fixes

    fnf_match = _FILE_NOT_FOUND_RE.search(combined)
    if fnf_match:
        missing_path = fnf_match.group(1)
        staged_names = [ds.get("target_path") or f"data/{ds.get('name', '')}" for ds in dataset_refs] + list(files.keys())
        base = missing_path.rsplit("/", 1)[-1]
        matched = [p for p in staged_names if p.rsplit("/", 1)[-1] == base]
        if not matched:
            matched = difflib.get_close_matches(missing_path, staged_names, n=1, cutoff=0.5)
        report = {
            "category": "missing_input_file",
            "summary": f"Missing input file '{missing_path}'.",
            "explanation": "The experiment tried to open a file that is not present in its isolated /work directory.",
            "missing_file": missing_path,
            "exit_code": exit_code,
            **tb,
        }
        if matched:
            fixes.append(
                FixProposal(
                    error_category="missing_input_file",
                    explanation=f"Point dataset_path parameter to staged file '{matched[0]}'.",
                    proposed_patch={"params": {**params, "dataset_path": matched[0]}},
                    safe_to_auto_apply=True,
                    requires_approval=False,
                )
            )
        return report, fixes

    if tb["exception_type"] in {"SyntaxError", "IndentationError", "TabError"}:
        report = {
            "category": "syntax_error",
            "summary": f"{tb['exception_type']} at line {tb['line_number'] or '?'}: {tb['exception_message'] or 'invalid syntax'}",
            "explanation": "Python failed to parse the experiment script before running.",
            "exit_code": exit_code,
            **tb,
        }
        return report, fixes

    arg_unrec = _ARGPARSE_UNREC_RE.search(combined)
    arg_req = _ARGPARSE_REQ_RE.search(combined)
    uses_weave_params = any("WEAVE_PARAMS_PATH" in src or ".weave_params.json" in src for src in files.values())
    if arg_unrec or arg_req or (
        tb["exception_type"] in {"KeyError", "ValueError"}
        and (".weave_params.json" in combined or "param" in combined.lower() or (tb["exception_type"] == "KeyError" and uses_weave_params))
    ):
        detail = (
            f"Unrecognized CLI argument: {arg_unrec.group(1)}"
            if arg_unrec
            else f"Missing required CLI argument: {arg_req.group(1)}"
            if arg_req
            else f"{tb['exception_type']}: {tb['exception_message']}"
        )
        report = {
            "category": "invalid_parameters",
            "summary": detail[:240],
            "explanation": "Execution failed due to invalid or missing experiment parameters/configuration.",
            "exit_code": exit_code,
            **tb,
        }
        if tb["exception_type"] == "KeyError" and tb["exception_message"]:
            missing_key = tb["exception_message"].strip("'\"")
            if missing_key and missing_key not in params:
                fixes.append(
                    FixProposal(
                        error_category="invalid_parameters",
                        explanation=f"Provide a value for missing parameter '{missing_key}' in params.",
                        proposed_patch={"params": {**params, missing_key: ""}},
                        safe_to_auto_apply=False,
                        requires_approval=True,
                    )
                )
        return report, fixes

    if tb["exception_type"]:
        report = {
            "category": "runtime_exception",
            "summary": f"{tb['exception_type']}: {tb['exception_message'] or 'execution error'}",
            "explanation": f"Unhandled {tb['exception_type']} in {tb['failing_file'] or 'script'} at line {tb['line_number'] or '?'}.",
            "exit_code": exit_code,
            **tb,
        }
        return report, fixes

    tail = "\n".join((stderr_text or stdout_text).splitlines()[-10:])
    report = {
        "category": "runtime_exception",
        "summary": f"Process exited with non-zero status {exit_code}.",
        "explanation": tail or "Process exited with a non-zero exit code without a Python traceback.",
        "exit_code": exit_code,
        **tb,
    }
    return report, fixes
