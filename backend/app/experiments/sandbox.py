"""Isolated OS-level execution backends for experiment runs.

Supports:
  1. Bubblewrap (bwrap): rootless Linux namespace + filesystem + network isolation + prlimit.
  2. Docker (docker): container isolation with memory/CPU/PID limits when configured.
  3. Restricted subprocess: explicit fallback with resource.setrlimit and env scrubbing,
     honestly labeled isolated=False when OS namespace/container isolation is unavailable.
"""

import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from app.experiments.schemas import EnvConfig


class SandboxUnavailable(RuntimeError):
    """Raised when an explicitly requested isolation backend is unavailable."""


@dataclass
class SandboxCommand:
    mode: str
    argv: list[str]
    env: dict[str, str]
    cwd: Path | None
    isolated: bool
    details: dict


def bwrap_available() -> bool:
    return os.name == "posix" and shutil.which("bwrap") is not None


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        res = subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        return res.returncode == 0
    except Exception:
        return False


def resolve_sandbox_mode(requested: str = "auto") -> str:
    env_override = os.getenv("EXPERIMENT_SANDBOX", "").strip().lower()
    choice = env_override or requested or "auto"
    if choice == "auto":
        if bwrap_available():
            return "bwrap"
        if docker_available():
            return "docker"
        return "restricted_subprocess"
    if choice == "bwrap":
        if not bwrap_available():
            raise SandboxUnavailable("Bubblewrap (bwrap) is not installed on this host")
        return "bwrap"
    if choice == "docker":
        if not docker_available():
            raise SandboxUnavailable("Docker daemon is not available on this host")
        return "docker"
    if choice == "restricted_subprocess":
        return "restricted_subprocess"
    raise SandboxUnavailable(f"Unknown sandbox backend: {choice!r}")


def _rewrite_entry_tokens(entry_command: str, venv_dir: Path | None, *, in_docker: bool = False) -> list[str]:
    tokens = shlex.split(entry_command)
    if not tokens:
        raise ValueError("Empty entry_command")
    exe = tokens[0].rsplit("/", 1)[-1]
    if exe in {"python", "python3"}:
        if in_docker:
            tokens[0] = "python3"
        elif venv_dir is not None:
            tokens[0] = str(venv_dir / "bin" / "python")
        else:
            tokens[0] = sys.executable
    elif exe == "pytest":
        if in_docker:
            tokens[0] = "pytest"
        elif venv_dir is not None:
            tokens[0] = str(venv_dir / "bin" / "pytest")
        else:
            tokens = [sys.executable, "-m", "pytest", *tokens[1:]]
    return tokens


def _scrubbed_env(
    *,
    experiment_id: str,
    run_id: str,
    work_dir_in_sandbox: str,
    venv_dir: Path | None,
    env_config: EnvConfig,
) -> dict[str, str]:
    path_parts = [str(venv_dir / "bin")] if venv_dir is not None else []
    path_parts += ["/usr/local/bin", "/usr/bin", "/bin"]
    env = {
        "PATH": ":".join(path_parts),
        "HOME": work_dir_in_sandbox,
        "TMPDIR": "/tmp",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "WEAVE_EXPERIMENT_ID": experiment_id,
        "WEAVE_RUN_ID": run_id,
        "WEAVE_PARAMS_PATH": f"{work_dir_in_sandbox}/.weave_params.json",
    }
    if venv_dir is not None:
        env["VIRTUAL_ENV"] = str(venv_dir)
    for k, v in env_config.env_vars.items():
        env[k] = v
    return env


def _wrap_prlimit(tokens: list[str], env_config: EnvConfig) -> list[str]:
    prlimit = shutil.which("prlimit")
    if not prlimit:
        return tokens
    mem_bytes = int(env_config.memory_mb) * 1024 * 1024
    fsize_bytes = int(env_config.max_file_mb) * 1024 * 1024
    return [
        prlimit,
        f"--cpu={int(env_config.cpu_seconds)}",
        f"--as={mem_bytes}",
        f"--fsize={fsize_bytes}",
        "--nproc=64",
        "--",
        *tokens,
    ]


def build_sandbox_command(
    *,
    experiment_id: str,
    run_id: str,
    work_dir: Path,
    entry_command: str,
    env_config: EnvConfig,
    venv_dir: Path | None = None,
) -> SandboxCommand:
    """Build the isolated OS command for executing an experiment run."""
    mode = resolve_sandbox_mode(env_config.sandbox)
    work_dir = work_dir.resolve()

    if mode == "bwrap":
        bwrap = shutil.which("bwrap")
        assert bwrap is not None
        inner = _rewrite_entry_tokens(entry_command, venv_dir)
        inner = _wrap_prlimit(inner, env_config)
        env = _scrubbed_env(
            experiment_id=experiment_id,
            run_id=run_id,
            work_dir_in_sandbox="/work",
            venv_dir=venv_dir,
            env_config=env_config,
        )

        argv: list[str] = [bwrap]
        # Read-only OS runtime trees
        for ro_dir in ("/usr", "/bin", "/lib", "/lib64", "/sbin"):
            if Path(ro_dir).exists():
                argv += ["--ro-bind", ro_dir, ro_dir]
        # Ensure sys.executable tree (e.g., /usr/local or pyenv/venv base) is readable if outside /usr
        py_prefix = Path(sys.executable).resolve().parent.parent
        if str(py_prefix) not in {"/usr", "/"} and not str(py_prefix).startswith("/usr/"):
            argv += ["--ro-bind", str(py_prefix), str(py_prefix)]
        if venv_dir is not None and venv_dir.exists():
            resolved_venv = venv_dir.resolve()
            argv += ["--ro-bind", str(resolved_venv), str(resolved_venv)]
        if env_config.allow_network:
            for net_path in ("/etc/resolv.conf", "/etc/ssl", "/etc/ca-certificates", "/etc/hosts"):
                if Path(net_path).exists():
                    argv += ["--ro-bind", net_path, net_path]

        argv += [
            "--proc", "/proc",
            "--dev", "/dev",
            "--tmpfs", "/tmp",
            "--bind", str(work_dir), "/work",
            "--chdir", "/work",
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-uts",
            "--die-with-parent",
            "--cap-drop", "ALL",
            "--new-session",
        ]
        if not env_config.allow_network:
            argv.append("--unshare-net")
        argv.append("--clearenv")
        for k, v in env.items():
            argv += ["--setenv", k, v]
        argv.append("--")
        argv += inner
        return SandboxCommand(
            mode="bwrap",
            argv=argv,
            env={},
            cwd=None,
            isolated=True,
            details={
                "backend": "bubblewrap",
                "network_disabled": not env_config.allow_network,
                "filesystem": "work_dir bound rw at /work; system ro; host env cleared",
                "limits": {
                    "cpu_seconds": env_config.cpu_seconds,
                    "memory_mb": env_config.memory_mb,
                    "max_file_mb": env_config.max_file_mb,
                    "timeout_s": env_config.timeout_s,
                    "nproc": 64,
                },
            },
        )

    if mode == "docker":
        docker = shutil.which("docker")
        assert docker is not None
        image = os.getenv("EXPERIMENT_DOCKER_IMAGE", "python:3.12-slim")
        inner = _rewrite_entry_tokens(entry_command, None, in_docker=True)
        env = _scrubbed_env(
            experiment_id=experiment_id,
            run_id=run_id,
            work_dir_in_sandbox="/work",
            venv_dir=None,
            env_config=env_config,
        )
        argv = [
            docker,
            "run",
            "--rm",
            "--init",
            "--read-only",
            f"--network={'bridge' if env_config.allow_network else 'none'}",
            f"--memory={env_config.memory_mb}m",
            "--cpus=1.0",
            "--pids-limit=64",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=128m",
            "-v", f"{work_dir}:/work:rw",
            "-w", "/work",
        ]
        for k, v in env.items():
            argv += ["-e", f"{k}={v}"]
        argv += [image, *inner]
        return SandboxCommand(
            mode="docker",
            argv=argv,
            env={},
            cwd=None,
            isolated=True,
            details={
                "backend": "docker",
                "image": image,
                "network_disabled": not env_config.allow_network,
                "limits": {
                    "memory_mb": env_config.memory_mb,
                    "cpus": 1.0,
                    "pids_limit": 64,
                    "timeout_s": env_config.timeout_s,
                },
            },
        )

    # Explicit fallback when OS namespaces/containers are unavailable or requested in tests
    inner = _rewrite_entry_tokens(entry_command, venv_dir)
    env = _scrubbed_env(
        experiment_id=experiment_id,
        run_id=run_id,
        work_dir_in_sandbox=str(work_dir),
        venv_dir=venv_dir,
        env_config=env_config,
    )
    return SandboxCommand(
        mode="restricted_subprocess",
        argv=inner,
        env=env,
        cwd=work_dir,
        isolated=False,
        details={
            "backend": "restricted_subprocess",
            "warning": "No namespace/container sandbox active; running with scrubbed env and resource limits only",
            "network_disabled": False,
            "limits": {
                "cpu_seconds": env_config.cpu_seconds,
                "memory_mb": env_config.memory_mb,
                "max_file_mb": env_config.max_file_mb,
                "timeout_s": env_config.timeout_s,
            },
        },
    )


def apply_posix_rlimits(env_config: EnvConfig) -> None:
    """Apply resource limits in a child subprocess (used for restricted_subprocess fallback)."""
    if os.name != "posix":
        return
    import resource

    mem_bytes = int(env_config.memory_mb) * 1024 * 1024
    fsize_bytes = int(env_config.max_file_mb) * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (int(env_config.cpu_seconds), int(env_config.cpu_seconds)))
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_bytes, fsize_bytes))
    except (ValueError, OSError):
        pass

