"""Local Ollama inference provider implementing the ModelProvider contract."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from app.config import validate_localhost_url
from app.models.base import (
    ChatMessage,
    ChatStreamEvent,
    ModelInfo,
    ModelNotFoundError,
    ModelProvider,
    ProviderError,
    ProviderStatus,
    ProviderUnavailableError,
    PullProgressEvent,
    RunningModelInfo,
)


def detect_ollama_executable() -> str | None:
    """Locate the Ollama CLI binary on PATH or standard Windows install locations."""
    found = shutil.which("ollama")
    if found:
        return found

    candidates: list[Path] = []
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe")
    candidates.append(Path(r"C:\Program Files\Ollama\ollama.exe"))

    for path in candidates:
        if path.is_file():
            return str(path)
    return None


class OllamaProvider(ModelProvider):
    """Talks exclusively to the local Ollama HTTP API over localhost."""

    provider_id = "ollama"
    display_name = "Ollama (Local)"

    def __init__(self, base_url: str = "http://127.0.0.1:11434") -> None:
        self.base_url = validate_localhost_url(base_url)

    def _client(self, timeout_s: float = 10.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(connect=3.0, read=timeout_s, write=10.0, pool=5.0),
            trust_env=False,  # Never route localhost Ollama traffic through system HTTP proxies.
        )

    async def get_status(self) -> ProviderStatus:
        exe = detect_ollama_executable()
        installed = exe is not None

        try:
            async with self._client(timeout_s=3.0) as client:
                resp = await client.get("/api/version")
            if resp.status_code == 200:
                version = resp.json().get("version")
                return ProviderStatus(
                    provider=self.provider_id,
                    display_name=self.display_name,
                    base_url=self.base_url,
                    installed=True,  # Running service confirms Ollama is installed.
                    running=True,
                    version=str(version) if version else None,
                    executable_path=exe,
                )
            return ProviderStatus(
                provider=self.provider_id,
                display_name=self.display_name,
                base_url=self.base_url,
                installed=installed,
                running=False,
                executable_path=exe,
                error=f"Ollama returned HTTP {resp.status_code} at {self.base_url}.",
            )
        except httpx.RequestError as exc:
            reason = (
                "Ollama is installed, but the local service is not running. Start it with 'ollama serve'."
                if installed
                else "Ollama is not installed or no local service is listening on localhost:11434."
            )
            return ProviderStatus(
                provider=self.provider_id,
                display_name=self.display_name,
                base_url=self.base_url,
                installed=installed,
                running=False,
                executable_path=exe,
                error=f"{reason} ({exc.__class__.__name__})",
            )

    async def list_running_models(self) -> list[RunningModelInfo]:
        try:
            async with self._client(timeout_s=4.0) as client:
                resp = await client.get("/api/ps")
            resp.raise_for_status()
            raw_models = resp.json().get("models") or []
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(
                f"Cannot reach Ollama at {self.base_url}: {exc}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderError(
                f"Ollama /api/ps failed with HTTP {exc.response.status_code}."
            ) from exc

        results: list[RunningModelInfo] = []
        for item in raw_models:
            details = item.get("details") or {}
            results.append(
                RunningModelInfo(
                    name=str(item.get("name", "")),
                    provider=self.provider_id,
                    size_bytes=int(item.get("size") or 0),
                    size_vram_bytes=int(item.get("size_vram") or 0),
                    expires_at=item.get("expires_at"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                )
            )
        return results

    async def list_models(self) -> list[ModelInfo]:
        try:
            async with self._client(timeout_s=5.0) as client:
                resp = await client.get("/api/tags")
            resp.raise_for_status()
            raw_models = resp.json().get("models") or []
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(
                f"Cannot connect to local Ollama service at {self.base_url}: {exc}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderError(
                f"Ollama /api/tags failed with HTTP {exc.response.status_code}."
            ) from exc

        loaded_names: set[str] = set()
        try:
            for rm in await self.list_running_models():
                loaded_names.add(rm.name)
        except ProviderError:
            pass

        models: list[ModelInfo] = []
        for item in raw_models:
            details = item.get("details") or {}
            name = str(item.get("name", ""))
            if not name:
                continue
            models.append(
                ModelInfo(
                    name=name,
                    provider=self.provider_id,
                    size_bytes=int(item.get("size") or 0),
                    modified_at=item.get("modified_at"),
                    digest=item.get("digest"),
                    family=details.get("family"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                    format=details.get("format"),
                    available=True,
                    loaded=name in loaded_names,
                )
            )

        models.sort(key=lambda m: m.name.lower())
        return models

    async def pull_model(self, name: str) -> AsyncIterator[PullProgressEvent]:
        clean_name = name.strip()
        if not clean_name:
            yield PullProgressEvent(status="error", done=True, error="Model name cannot be empty.")
            return

        try:
            async with self._client(timeout_s=None) as client:
                async with client.stream(
                    "POST",
                    "/api/pull",
                    json={"name": clean_name, "stream": True},
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        yield PullProgressEvent(
                            status="error",
                            done=True,
                            error=f"Ollama returned HTTP {resp.status_code}: {body.strip() or 'Pull failed.'}",
                        )
                        return

                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if "error" in data:
                            yield PullProgressEvent(
                                status="error",
                                done=True,
                                error=str(data["error"]),
                            )
                            return

                        completed = data.get("completed")
                        total = data.get("total")
                        percent: float | None = None
                        if isinstance(completed, (int, float)) and isinstance(total, (int, float)) and total > 0:
                            percent = round((completed / total) * 100.0, 1)

                        status_text = str(data.get("status") or "downloading")
                        is_done = status_text.lower() == "success"
                        yield PullProgressEvent(
                            status=status_text,
                            digest=data.get("digest"),
                            completed=int(completed) if isinstance(completed, (int, float)) else None,
                            total=int(total) if isinstance(total, (int, float)) else None,
                            percent=100.0 if is_done else percent,
                            done=is_done,
                        )
        except httpx.RequestError as exc:
            yield PullProgressEvent(
                status="error",
                done=True,
                error=f"Connection to Ollama at {self.base_url} failed during download: {exc}",
            )

    async def delete_model(self, name: str) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Model name cannot be empty.")

        try:
            async with self._client(timeout_s=15.0) as client:
                resp = await client.request("DELETE", "/api/delete", json={"name": clean_name})
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(
                f"Cannot connect to local Ollama service at {self.base_url}: {exc}"
            ) from exc

        if resp.status_code == 404:
            raise ModelNotFoundError(f"Model '{clean_name}' was not found in Ollama.")
        if resp.status_code >= 400:
            detail = resp.text.strip()
            try:
                err_json = resp.json()
                if "error" in err_json:
                    detail = str(err_json["error"])
            except Exception:
                pass
            raise ProviderError(
                f"Failed to remove model '{clean_name}': {detail or f'HTTP {resp.status_code}'}"
            )

    async def chat_stream(
        self,
        model: str,
        messages: list[ChatMessage],
        temperature: float | None = None,
    ) -> AsyncIterator[ChatStreamEvent]:
        payload: dict[str, object] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
        }
        if temperature is not None:
            payload["options"] = {"temperature": temperature}

        yield ChatStreamEvent(type="status", state="loading", model=model)

        emitted_generating = False
        try:
            async with self._client(timeout_s=300.0) as client:
                async with client.stream("POST", "/api/chat", json=payload) as resp:
                    if resp.status_code == 404:
                        yield ChatStreamEvent(
                            type="error",
                            model=model,
                            error=f"Model '{model}' is not installed in Ollama. Download it from Model Management first.",
                        )
                        return
                    if resp.status_code >= 400:
                        raw_err = (await resp.aread()).decode("utf-8", errors="replace")
                        msg = raw_err.strip()
                        try:
                            parsed = json.loads(raw_err)
                            if "error" in parsed:
                                msg = str(parsed["error"])
                        except json.JSONDecodeError:
                            pass
                        yield ChatStreamEvent(
                            type="error",
                            model=model,
                            error=msg or f"Ollama returned HTTP {resp.status_code}.",
                        )
                        return

                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if "error" in data:
                            yield ChatStreamEvent(
                                type="error",
                                model=model,
                                error=str(data["error"]),
                            )
                            return

                        message_obj = data.get("message") or {}
                        chunk = message_obj.get("content")
                        if chunk:
                            if not emitted_generating:
                                emitted_generating = True
                                yield ChatStreamEvent(
                                    type="status",
                                    state="generating",
                                    model=model,
                                )
                            yield ChatStreamEvent(
                                type="delta",
                                model=model,
                                content=str(chunk),
                            )

                        if data.get("done"):
                            eval_count = data.get("eval_count")
                            eval_dur_ns = data.get("eval_duration")
                            load_dur_ns = data.get("load_duration")
                            eval_dur_ms = (
                                round(eval_dur_ns / 1_000_000, 1)
                                if isinstance(eval_dur_ns, (int, float))
                                else None
                            )
                            load_dur_ms = (
                                round(load_dur_ns / 1_000_000, 1)
                                if isinstance(load_dur_ns, (int, float))
                                else None
                            )
                            tps = (
                                round(eval_count / (eval_dur_ns / 1_000_000_000), 1)
                                if isinstance(eval_count, (int, float))
                                and isinstance(eval_dur_ns, (int, float))
                                and eval_dur_ns > 0
                                else None
                            )
                            yield ChatStreamEvent(
                                type="done",
                                model=model,
                                eval_count=int(eval_count) if isinstance(eval_count, (int, float)) else None,
                                eval_duration_ms=eval_dur_ms,
                                load_duration_ms=load_dur_ms,
                                tokens_per_sec=tps,
                            )
                            return
        except httpx.RequestError as exc:
            yield ChatStreamEvent(
                type="error",
                model=model,
                error=f"Cannot connect to local Ollama service at {self.base_url}: {exc}",
            )
