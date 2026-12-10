from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time

from app.models import RVerifyResponse, RWorkerStatus

DEFAULT_IMAGE = os.getenv("QUANTR_R_WORKER_IMAGE", "quantr-r-worker:latest")
DEFAULT_TIMEOUT = int(os.getenv("QUANTR_R_TIMEOUT_SEC", "30"))
MAX_TIMEOUT = 90
MAX_OUTPUT_CHARS = 16000


def _sanitize_filename(name: str) -> str:
    base = os.path.basename(name or "dataset.csv")
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    return cleaned or "dataset.csv"


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


def _extract_error_summary(stderr: str, exit_code: int) -> str:
    if exit_code == 0:
        return ""
    for line in stderr.splitlines():
        stripped = line.strip()
        if stripped.startswith(("SYNTAX_ERROR:", "RUNTIME_ERROR:", "ERROR:")):
            return stripped
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    return lines[-1] if lines else f"R worker exited with code {exit_code}"


def check_r_worker_status(image: str = DEFAULT_IMAGE) -> RWorkerStatus:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return RWorkerStatus(
            docker_available=False,
            image_ready=False,
            image_name=image,
            message="Docker CLI is not installed on the backend host.",
        )

    try:
        info = subprocess.run(
            [docker_bin, "info"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if info.returncode != 0:
            return RWorkerStatus(
                docker_available=False,
                image_ready=False,
                image_name=image,
                message="Docker daemon is not running or not accessible by this user.",
            )
    except Exception as exc:
        return RWorkerStatus(
            docker_available=False,
            image_ready=False,
            image_name=image,
            message=f"Unable to reach Docker daemon: {exc}",
        )

    inspect = subprocess.run(
        [docker_bin, "image", "inspect", image],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if inspect.returncode != 0:
        return RWorkerStatus(
            docker_available=True,
            image_ready=False,
            image_name=image,
            message=f"Image '{image}' not built yet. Run: docker build -t {image} ./r-worker",
        )

    return RWorkerStatus(
        docker_available=True,
        image_ready=True,
        image_name=image,
        message=f"Sandboxed R worker '{image}' is ready.",
    )


def verify_r_script_in_docker(
    script: str,
    mode: str = "syntax",
    dataset_bytes: bytes | None = None,
    dataset_filename: str | None = None,
    timeout_sec: int = DEFAULT_TIMEOUT,
    image: str = DEFAULT_IMAGE,
) -> RVerifyResponse:
    mode_clean = "execute" if mode == "execute" else "syntax"
    clamped_timeout = max(5, min(int(timeout_sec or DEFAULT_TIMEOUT), MAX_TIMEOUT))

    status = check_r_worker_status(image=image)
    if not status.docker_available or not status.image_ready:
        return RVerifyResponse(
            status="worker_unavailable",
            ok=False,
            mode=mode_clean,
            exit_code=-1,
            duration_ms=0,
            stdout="",
            stderr=status.message,
            error_summary=status.message,
            docker_image=image,
        )

    docker_bin = shutil.which("docker") or "docker"
    start = time.monotonic()

    with tempfile.TemporaryDirectory(prefix="quantr_verify_") as tmpdir:
        os.chmod(tmpdir, 0o755)
        script_path = os.path.join(tmpdir, "analysis.R")
        with open(script_path, "w", encoding="utf-8") as fh:
            fh.write(script)
        os.chmod(script_path, 0o644)

        if dataset_bytes and dataset_filename:
            safe_name = _sanitize_filename(dataset_filename)
            data_path = os.path.join(tmpdir, safe_name)
            with open(data_path, "wb") as fh:
                fh.write(dataset_bytes)
            os.chmod(data_path, 0o644)

        cmd = [
            docker_bin,
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=128m",
            "--memory=512m",
            "--cpus=1",
            "--pids-limit=64",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "-v",
            f"{tmpdir}:/work:ro",
            image,
            "/work/analysis.R",
            mode_clean,
        ]

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=clamped_timeout,
            )
            elapsed_ms = int((time.monotonic() - start) * 1000)
            stdout = _truncate(proc.stdout or "")
            stderr = _truncate(proc.stderr or "")
            ok = proc.returncode == 0
            return RVerifyResponse(
                status="passed" if ok else "failed",
                ok=ok,
                mode=mode_clean,
                exit_code=proc.returncode,
                duration_ms=elapsed_ms,
                stdout=stdout,
                stderr=stderr,
                error_summary=_extract_error_summary(stderr, proc.returncode),
                docker_image=image,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return RVerifyResponse(
                status="timeout",
                ok=False,
                mode=mode_clean,
                exit_code=124,
                duration_ms=elapsed_ms,
                stdout=_truncate((exc.stdout or "") if isinstance(exc.stdout, str) else ""),
                stderr=_truncate((exc.stderr or "") if isinstance(exc.stderr, str) else ""),
                error_summary=f"R verification timed out after {clamped_timeout}s.",
                docker_image=image,
            )
