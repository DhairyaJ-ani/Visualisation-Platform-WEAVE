"""Preflight static & command safety analysis with explicit approval gates.

Prevents silent execution of dangerous operations (network calls, shell escapes,
untrusted package installs, host-path reads, privilege escalation).
"""

import ast
import ipaddress
import re
import shlex
import socket
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.experiments.schemas import DatasetRef, EnvConfig

BLOCKED_EXECUTABLES = {"sudo", "su", "doas", "pkexec", "chroot", "mount", "umount", "insmod", "rmmod", "mkfs", "dd"}
APPROVAL_EXECUTABLES = {"sh", "bash", "zsh", "dash", "curl", "wget", "nc", "ncat", "ssh", "scp", "git", "rm", "chmod", "chown"}
ALLOWED_EXECUTABLES = {"python", "python3", "pytest"}

NETWORK_MODULES = {"urllib", "urllib3", "requests", "httpx", "aiohttp", "socket", "ftplib", "smtplib", "poplib", "imaplib"}
DANGEROUS_CALLS = {
    ("os", "system"),
    ("os", "popen"),
    ("os", "execv"),
    ("os", "execl"),
    ("os", "execve"),
    ("subprocess", "run"),
    ("subprocess", "Popen"),
    ("subprocess", "call"),
    ("subprocess", "check_call"),
    ("subprocess", "check_output"),
    ("shutil", "rmtree"),
}
SENSITIVE_PATH_PATTERNS = (
    re.compile(r"/etc/shadow\b"),
    re.compile(r"/etc/passwd\b"),
    re.compile(r"(?:^|[/\\'\"])\.ssh(?:$|[/\\'\"])"),
    re.compile(r"(?:^|[/\\'\"])research\.db(?:$|[/\\'\"])"),
    re.compile(r"/proc/self/environ\b"),
    re.compile(r"(?:^|[/\\'\"])\.env(?:\.[a-zA-Z0-9_-]+)?(?:$|[/\\'\"])"),
)


@dataclass
class SafetyReport:
    blocked: bool = False
    block_reasons: list[str] = field(default_factory=list)
    requires_approval: bool = False
    approval_reasons: list[str] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "blocked": self.blocked,
            "block_reasons": list(self.block_reasons),
            "requires_approval": self.requires_approval,
            "approval_reasons": list(self.approval_reasons),
            "findings": list(self.findings),
        }


def is_private_or_loopback_host(hostname: str) -> bool:
    """Block SSRF against loopback, link-local, or private network addresses."""
    host = (hostname or "").strip().lower()
    if not host or host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        for info in infos:
            addr = info[4][0]
            ip = ipaddress.ip_address(addr.split("%")[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return True
    except socket.gaierror:
        # Unresolvable host will fail cleanly during fetch; not an internal SSRF IP.
        return False
    return False


def _scan_python_ast(path: str, code: str, allow_network: bool, report: SafetyReport) -> None:
    for pat in SENSITIVE_PATH_PATTERNS:
        m = pat.search(code)
        if m:
            report.blocked = True
            msg = f"{path}: references restricted host path pattern {m.group(0)!r}"
            report.block_reasons.append(msg)
            report.findings.append({"severity": "block", "file": path, "reason": msg})

    try:
        tree = ast.parse(code, filename=path)
    except SyntaxError:
        # Let the runtime runner & error classifier report syntax errors naturally.
        return

    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                aliases[alias.asname or root] = root
                if not allow_network and root in NETWORK_MODULES:
                    msg = f"{path}:{node.lineno}: imports network module '{alias.name}' while network is disabled"
                    report.requires_approval = True
                    report.approval_reasons.append(msg)
                    report.findings.append({"severity": "approval", "file": path, "line": node.lineno, "reason": msg})
                if root == "ctypes":
                    msg = f"{path}:{node.lineno}: imports 'ctypes'"
                    report.requires_approval = True
                    report.approval_reasons.append(msg)
                    report.findings.append({"severity": "approval", "file": path, "line": node.lineno, "reason": msg})
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{root}.{alias.name}"
            if not allow_network and root in NETWORK_MODULES:
                msg = f"{path}:{node.lineno}: imports from network module '{node.module}' while network is disabled"
                report.requires_approval = True
                report.approval_reasons.append(msg)
                report.findings.append({"severity": "approval", "file": path, "line": node.lineno, "reason": msg})
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                mod = aliases.get(node.func.value.id, node.func.value.id)
                if (mod, node.func.attr) in DANGEROUS_CALLS:
                    msg = f"{path}:{node.lineno}: calls {mod}.{node.func.attr}()"
                    report.requires_approval = True
                    report.approval_reasons.append(msg)
                    report.findings.append({"severity": "approval", "file": path, "line": node.lineno, "reason": msg})
            elif isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "__import__"}:
                msg = f"{path}:{node.lineno}: uses dynamic execution '{node.func.id}()'"
                report.requires_approval = True
                report.approval_reasons.append(msg)
                report.findings.append({"severity": "approval", "file": path, "line": node.lineno, "reason": msg})


def inspect_experiment_safety(
    *,
    entry_command: str,
    files: dict[str, str],
    dependencies: list[str],
    dataset_refs: list[DatasetRef],
    env_config: EnvConfig,
    repo_url: str | None = None,
    deps_already_cached: bool = False,
) -> SafetyReport:
    """Analyze command, code, dependencies, and dataset URLs before launching a run."""
    report = SafetyReport()

    for bad in ("&&", "||", ";", "|", "`", "$(", ">", "<", "\n", "\r"):
        if bad in entry_command:
            report.blocked = True
            msg = f"entry_command contains disallowed shell operator {bad!r}"
            report.block_reasons.append(msg)
            report.findings.append({"severity": "block", "reason": msg})
            break

    try:
        tokens = shlex.split(entry_command)
    except ValueError as exc:
        report.blocked = True
        msg = f"entry_command cannot be parsed cleanly: {exc}"
        report.block_reasons.append(msg)
        report.findings.append({"severity": "block", "reason": msg})
        tokens = []

    if not tokens:
        report.blocked = True
        report.block_reasons.append("entry_command cannot be empty")
    else:
        exe = tokens[0].rsplit("/", 1)[-1].lower()
        if exe in BLOCKED_EXECUTABLES:
            report.blocked = True
            msg = f"Executable {exe!r} is forbidden in experiment runs"
            report.block_reasons.append(msg)
            report.findings.append({"severity": "block", "reason": msg})
        elif exe in APPROVAL_EXECUTABLES or exe not in ALLOWED_EXECUTABLES:
            report.requires_approval = True
            msg = f"Executable {exe!r} requires explicit researcher approval"
            report.approval_reasons.append(msg)
            report.findings.append({"severity": "approval", "reason": msg})

        for tok in tokens[1:]:
            if ".." in tok.split("/"):
                report.blocked = True
                msg = f"Command argument contains parent directory traversal: {tok!r}"
                report.block_reasons.append(msg)
                report.findings.append({"severity": "block", "reason": msg})

    if env_config.allow_network:
        report.requires_approval = True
        msg = "Outbound network access is requested (allow_network=true)"
        report.approval_reasons.append(msg)
        report.findings.append({"severity": "approval", "reason": msg})

    if dependencies and not deps_already_cached:
        report.requires_approval = True
        msg = f"Installing {len(dependencies)} Python package(s) requires approval ({', '.join(dependencies[:5])})"
        report.approval_reasons.append(msg)
        report.findings.append({"severity": "approval", "reason": msg})

    if repo_url:
        parsed = urlparse(repo_url)
        if is_private_or_loopback_host(parsed.hostname or ""):
            report.blocked = True
            msg = f"repo_url targets a private or loopback host: {parsed.hostname!r}"
            report.block_reasons.append(msg)
            report.findings.append({"severity": "block", "reason": msg})
        else:
            report.requires_approval = True
            msg = f"Cloning external repository ({repo_url}) requires approval"
            report.approval_reasons.append(msg)
            report.findings.append({"severity": "approval", "reason": msg})

    for ds in dataset_refs:
        if ds.url:
            parsed = urlparse(ds.url)
            if is_private_or_loopback_host(parsed.hostname or ""):
                report.blocked = True
                msg = f"Dataset {ds.name!r} URL targets a private or loopback host"
                report.block_reasons.append(msg)
                report.findings.append({"severity": "block", "reason": msg})
            else:
                report.requires_approval = True
                msg = f"Downloading remote dataset {ds.name!r} ({ds.url}) requires approval"
                report.approval_reasons.append(msg)
                report.findings.append({"severity": "approval", "reason": msg})

    for rel_path, content in files.items():
        if rel_path.endswith(".py"):
            _scan_python_ast(rel_path, content, env_config.allow_network, report)

    return report
