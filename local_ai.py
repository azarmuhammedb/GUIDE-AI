"""Local vision-language backend for GuideAI.

Downloads the pinned Qwen3-VL GGUF model on first launch and talks only to a
loopback llama.cpp server. Place llama-server.exe in runtime/cpu or runtime/cuda
when building the Windows distribution. A CPU-only llama-server.exe may also
be available on PATH for development.
"""
from __future__ import annotations

import base64
import errno
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

import requests

MODEL_REPO = "Qwen/Qwen3-VL-4B-Instruct-GGUF"
MODEL_REVISION = "bdc46888d3da9c4578c765ca9eb9f5a385a64e6c"
MODEL_FILE = "Qwen3VL-4B-Instruct-Q4_K_M.gguf"
MMPROJ_FILE = "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf"
MODEL_BYTES = 2_497_281_664
MMPROJ_BYTES = 453_974_304
BASE_URL = "http://127.0.0.1:9931"


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / "GuideAI" / "models" / "qwen3-vl-4b"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        if exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) == 112:
            raise RuntimeError("There is not enough free disk space for GuideAI's model. Free space and choose Retry.") from exc
        raise RuntimeError(f"GuideAI could not create its model folder. Check disk space and permissions. ({exc})") from exc
    return path


def _download_error(exc: requests.RequestException) -> RuntimeError:
    if isinstance(exc, requests.Timeout):
        return RuntimeError("The model download timed out. Check your internet connection and choose Retry.")
    if isinstance(exc, requests.ConnectionError):
        return RuntimeError(
            "GuideAI could not reach the model download site. Connect to the internet and choose Retry."
        )
    if isinstance(exc, requests.HTTPError):
        status = exc.response.status_code if exc.response is not None else "unknown"
        return RuntimeError(
            f"The model download site returned an error ({status}). Check your internet connection and choose Retry."
        )
    return RuntimeError(f"The model could not be downloaded. Check your internet connection and choose Retry. ({exc})")


def _download_file(filename: str, expected_size: int, progress: Callable[[str, int, int], None] | None = None) -> Path:
    target = app_data_dir() / filename
    if target.exists() and target.stat().st_size == expected_size:
        if progress:
            progress(filename, expected_size, expected_size)
        return target

    url = f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{filename}"
    part = target.with_suffix(target.suffix + ".part")
    headers = {}
    existing = part.stat().st_size if part.exists() else 0
    free_bytes = shutil.disk_usage(target.parent).free
    needed_bytes = max(0, expected_size - min(existing, expected_size)) + 512 * 1024 * 1024
    if free_bytes < needed_bytes:
        raise RuntimeError(
            f"There is not enough free disk space to download {filename}. "
            f"Free at least {needed_bytes / (1024**3):.1f} GB and choose Retry."
        )
    if existing:
        headers["Range"] = f"bytes={existing}-"

    try:
        with requests.get(url, stream=True, headers=headers, timeout=(30, 120), allow_redirects=True) as response:
            if response.status_code == 416:
                part.unlink(missing_ok=True)
                return _download_file(filename, expected_size, progress)
            response.raise_for_status()
            if existing and response.status_code != 206:
                existing = 0
                part.unlink(missing_ok=True)
            mode = "ab" if existing else "wb"
            total = expected_size
            downloaded = existing
            with open(part, mode) as out:
                for chunk in response.iter_content(chunk_size=4 * 1024 * 1024):
                    if not chunk:
                        continue
                    out.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        progress(filename, downloaded, total)
    except requests.RequestException as exc:
        logging.exception("Model download failed for %s", filename)
        raise _download_error(exc) from exc
    except OSError as exc:
        logging.exception("Could not write model file %s", filename)
        if exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) == 112:
            raise RuntimeError(
                f"The disk ran out of space while downloading {filename}. "
                "Free up disk space and choose Retry. The partial download can resume."
            ) from exc
        raise RuntimeError(f"GuideAI could not save {filename}. Check the disk and file permissions. ({exc})") from exc
    if part.stat().st_size != expected_size:
        raise RuntimeError(f"The download of {filename} is incomplete. Please retry.")
    part.replace(target)
    return target


def ensure_model(progress: Callable[[str, int, int], None] | None = None) -> tuple[Path, Path]:
    """Download the model and vision projector, resuming partial downloads."""
    model = _download_file(MODEL_FILE, MODEL_BYTES, progress)
    mmproj = _download_file(MMPROJ_FILE, MMPROJ_BYTES, progress)
    return model, mmproj


def _has_nvidia_gpu() -> bool:
    return shutil.which("nvidia-smi") is not None


def _runtime_candidates(app_dir: Path) -> list[tuple[Path, bool]]:
    candidates: list[tuple[Path, bool]] = []
    if _has_nvidia_gpu():
        candidates.append((app_dir / "runtime" / "cuda" / "llama-server.exe", True))
    candidates.append((app_dir / "runtime" / "cpu" / "llama-server.exe", False))
    # Useful for developer testing; packaged builds should carry their own runtime.
    on_path = shutil.which("llama-server.exe") or shutil.which("llama-server")
    if on_path:
        candidates.append((Path(on_path), False))
    return [(p, gpu) for p, gpu in candidates if p.is_file()]


class LocalAI:
    def __init__(self, app_dir: str | Path):
        self.app_dir = Path(app_dir).resolve()
        self.process: subprocess.Popen | None = None
        self.backend = "not started"
        self._lock = threading.Lock()
        app_data = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or Path.home())
        self.log_path = app_data / "GuideAI" / "logs" / "guideai.log"
        self._log_handle = None

    def _check_port(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", 9931))
            except OSError as exc:
                raise RuntimeError(
                    "Local port 9931 is already in use. Close the other app using it and choose Retry."
                ) from exc

    def check_runtime(self) -> None:
        """Check required files and the local port before starting a large download."""
        if not _runtime_candidates(self.app_dir):
            raise RuntimeError(
                "The local AI runtime is missing. Add the official Windows CPU runtime "
                "to runtime\\cpu and choose Retry."
            )
        self._check_port()

    def _log_tail(self, lines: int = 12) -> str:
        try:
            return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
        except OSError:
            return ""

    def start(self, model: Path, mmproj: Path) -> str:
        """Start llama.cpp on loopback. Fall back to CPU if CUDA startup fails."""
        self.check_runtime()
        candidates = _runtime_candidates(self.app_dir)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        errors = []
        for executable, use_gpu in candidates:
            args = [
                str(executable), "-m", str(model), "--mmproj", str(mmproj),
                "--host", "127.0.0.1", "--port", "9931", "--ctx-size", "8192",
                "--n-predict", "512",
            ]
            if use_gpu:
                args += ["--n-gpu-layers", "99"]
            try:
                self._log_handle = self.log_path.open("a", encoding="utf-8", errors="replace")
                self._log_handle.write(f"\n--- Starting {executable} ({'CUDA' if use_gpu else 'CPU'}) ---\n")
                self._log_handle.flush()
                self.process = subprocess.Popen(
                    args, cwd=str(executable.parent), stdout=self._log_handle,
                    stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                deadline = time.time() + 240
                while time.time() < deadline:
                    if self.process.poll() is not None:
                        tail = self._log_tail()
                        details = f"\n\nEngine log: {self.log_path}"
                        if tail:
                            details += "\n" + tail
                        raise RuntimeError(f"The local engine exited with code {self.process.returncode}.{details}")
                    try:
                        r = requests.get(BASE_URL + "/health", timeout=2)
                        if r.ok:
                            self.backend = "NVIDIA GPU" if use_gpu else "CPU"
                            return self.backend
                    except requests.RequestException:
                        pass
                    time.sleep(1)
                raise RuntimeError("Timed out while loading the local model")
            except Exception as exc:
                tail = self._log_tail()
                log_details = f"\nEngine log: {self.log_path}"
                if tail:
                    log_details += "\n" + tail
                errors.append(f"{executable.name}: {exc}{log_details}")
                logging.exception("Could not start llama.cpp using %s", executable)
                self.stop()
        raise RuntimeError("Could not start the local AI engine.\n\n" + "\n\n".join(errors))

    def ask(self, user_text: str, png_bytes: bytes, history_pairs: Iterable[tuple[str, str]], system_prompt: str) -> tuple[bool, str]:
        history = list(history_pairs)[-10:]
        messages = [{"role": "system", "content": system_prompt}]
        for who, text in history:
            role = "user" if who == "Person" else "assistant"
            messages.append({"role": role, "content": text})
        image_data = base64.b64encode(png_bytes).decode("ascii")
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_data}"}},
            ],
        })
        try:
            response = requests.post(
                BASE_URL + "/v1/chat/completions",
                json={"model": "local-guideai", "messages": messages, "temperature": 0.3, "max_tokens": 512},
                timeout=(30, 300),
            )
            response.raise_for_status()
            data = response.json()
            answer = data["choices"][0]["message"]["content"]
            if isinstance(answer, list):
                answer = "\n".join(x.get("text", "") for x in answer if isinstance(x, dict))
            return True, answer.strip() or "I couldn't read the screen clearly. Please try again."
        except requests.RequestException as exc:
            logging.exception("Local inference request failed")
            return False, f"GuideAI couldn't reach its local AI engine.\n\nDetails: {exc}"
        except (KeyError, IndexError, ValueError) as exc:
            return False, f"The local AI engine returned an unexpected response.\n\nDetails: {exc}"

    def stop(self) -> None:
        process = self.process
        if process and process.poll() is None:
            try:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=8)
            except OSError:
                logging.exception("Could not stop the llama.cpp engine")
                raise
        self.process = None
        if self._log_handle:
            try:
                self._log_handle.close()
            except OSError:
                logging.exception("Could not close the llama.cpp log handle")
            self._log_handle = None


__all__ = ["LocalAI", "ensure_model", "MODEL_BYTES", "MMPROJ_BYTES"]
