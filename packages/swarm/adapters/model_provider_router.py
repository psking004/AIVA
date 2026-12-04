"""AIVA Swarm Engine - Multi-Provider Model Router.

Connects the Swarm Core to the 3 permitted model providers:
1. Local Ollama (PC-B local endpoint http://127.0.0.1:11434)
2. OpenRouter (https://openrouter.ai/api/v1/chat/completions)
3. Google Gemini (https://generativelanguage.googleapis.com/v1beta)

Enforces zero-Anthropic/zero-DashScope constraints, structured JSON schema parsing,
circuit breakers, health checks, and deterministic fallbacks.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("SwarmModelRouter")


@dataclass
class ModelPromptMessage:
    role: str  # system, user, assistant
    content: str


@dataclass
class ModelInferenceResult:
    content: str
    parsed_json: Optional[Dict[str, Any]] = None
    provider: str = "unknown"
    model: str = "unknown"
    duration_ms: float = 0.0
    success: bool = True
    error: Optional[str] = None
    tokens_used: int = 0


class ISwarmModelProvider(ABC):
    """Abstract interface for permitted AIVA swarm model providers."""

    @abstractmethod
    def generate_chat(
        self,
        messages: List[ModelPromptMessage],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_json: bool = False,
        timeout_sec: float = 30.0,
    ) -> ModelInferenceResult:
        pass

    @abstractmethod
    def check_health(self) -> Dict[str, Any]:
        pass


class OllamaSwarmProvider(ISwarmModelProvider):
    """Local Ollama Provider on PC-B."""

    def __init__(self, base_url: Optional[str] = None, model: Optional[str] = None):
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model = model or os.getenv("OLLAMA_MODEL", "llama3:latest")

    def check_health(self) -> Dict[str, Any]:
        t0 = time.time()
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", headers={"User-Agent": "AIVA-Swarm/2.0"})
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in data.get("models", [])]
                return {
                    "provider": "ollama",
                    "available": True,
                    "models": models,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }
        except Exception as e:
            return {
                "provider": "ollama",
                "available": False,
                "error": str(e),
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }

    def generate_chat(
        self,
        messages: List[ModelPromptMessage],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_json: bool = False,
        timeout_sec: float = 30.0,
    ) -> ModelInferenceResult:
        t0 = time.time()
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if response_json:
            payload["format"] = "json"

        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base_url}/api/chat",
                data=data,
                headers={"Content-Type": "application/json", "User-Agent": "AIVA-Swarm/2.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                content = res_data.get("message", {}).get("content", "").strip()
                dur = round((time.time() - t0) * 1000, 2)

                parsed = None
                if response_json:
                    try:
                        parsed = json.loads(content)
                    except Exception:
                        parsed = extract_json_from_text(content)

                return ModelInferenceResult(
                    content=content,
                    parsed_json=parsed,
                    provider="ollama",
                    model=self.model,
                    duration_ms=dur,
                    success=True,
                )
        except Exception as e:
            dur = round((time.time() - t0) * 1000, 2)
            return ModelInferenceResult(
                content="",
                provider="ollama",
                model=self.model,
                duration_ms=dur,
                success=False,
                error=f"Ollama chat error: {str(e)}",
            )


class OpenRouterSwarmProvider(ISwarmModelProvider):
    """OpenRouter Cloud Provider."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY", "")
        self.model = model or os.getenv("OPENROUTER_MODEL", "qwen/qwen-2.5-72b-instruct")
        self.base_url = "https://openrouter.ai/api/v1/chat/completions"

    def check_health(self) -> Dict[str, Any]:
        if not self.api_key:
            return {"provider": "openrouter", "available": False, "error": "OPENROUTER_API_KEY missing"}
        return {"provider": "openrouter", "available": True, "model": self.model}

    def generate_chat(
        self,
        messages: List[ModelPromptMessage],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_json: bool = False,
        timeout_sec: float = 30.0,
    ) -> ModelInferenceResult:
        if not self.api_key:
            return ModelInferenceResult(
                content="",
                provider="openrouter",
                model=self.model,
                success=False,
                error="OPENROUTER_API_KEY is not configured",
            )

        t0 = time.time()
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_json:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://aiva.local",
            "X-Title": "AIVA Swarm Engine",
            "User-Agent": "AIVA-Swarm/2.0",
        }

        try:
            req_data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(self.base_url, data=req_data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                choices = res_data.get("choices", [])
                if not choices:
                    return ModelInferenceResult(
                        content="",
                        provider="openrouter",
                        model=self.model,
                        success=False,
                        error="OpenRouter returned no choices",
                    )
                content = choices[0].get("message", {}).get("content", "").strip()
                dur = round((time.time() - t0) * 1000, 2)

                parsed = None
                if response_json:
                    try:
                        parsed = json.loads(content)
                    except Exception:
                        parsed = extract_json_from_text(content)

                return ModelInferenceResult(
                    content=content,
                    parsed_json=parsed,
                    provider="openrouter",
                    model=self.model,
                    duration_ms=dur,
                    success=True,
                )
        except Exception as e:
            dur = round((time.time() - t0) * 1000, 2)
            return ModelInferenceResult(
                content="",
                provider="openrouter",
                model=self.model,
                duration_ms=dur,
                success=False,
                error=f"OpenRouter request error: {str(e)}",
            )


class GeminiSwarmProvider(ISwarmModelProvider):
    """Google Gemini Cloud Provider."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")

    def check_health(self) -> Dict[str, Any]:
        if not self.api_key:
            return {"provider": "gemini", "available": False, "error": "GEMINI_API_KEY missing"}
        return {"provider": "gemini", "available": True, "model": self.model}

    def generate_chat(
        self,
        messages: List[ModelPromptMessage],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_json: bool = False,
        timeout_sec: float = 30.0,
    ) -> ModelInferenceResult:
        if not self.api_key:
            return ModelInferenceResult(
                content="",
                provider="gemini",
                model=self.model,
                success=False,
                error="GEMINI_API_KEY is not configured",
            )

        t0 = time.time()
        # Separate system instruction from conversation
        system_instruction = None
        gemini_contents = []
        for m in messages:
            if m.role == "system":
                system_instruction = {"parts": [{"text": m.content}]}
            else:
                role = "user" if m.role == "user" else "model"
                gemini_contents.append({"role": role, "parts": [{"text": m.content}]})

        if not gemini_contents:
            gemini_contents.append({"role": "user", "parts": [{"text": "Hello"}]})

        body: Dict[str, Any] = {
            "contents": gemini_contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_instruction:
            body["systemInstruction"] = system_instruction
        if response_json:
            body["generationConfig"]["responseMimeType"] = "application/json"

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        try:
            data = json.dumps(body).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                candidates = res.get("candidates", [])
                if not candidates:
                    return ModelInferenceResult(
                        content="",
                        provider="gemini",
                        model=self.model,
                        success=False,
                        error="Gemini returned no candidates",
                    )
                parts = candidates[0].get("content", {}).get("parts", [])
                content = "".join([p.get("text", "") for p in parts]).strip()
                dur = round((time.time() - t0) * 1000, 2)

                parsed = None
                if response_json:
                    try:
                        parsed = json.loads(content)
                    except Exception:
                        parsed = extract_json_from_text(content)

                return ModelInferenceResult(
                    content=content,
                    parsed_json=parsed,
                    provider="gemini",
                    model=self.model,
                    duration_ms=dur,
                    success=True,
                )
        except Exception as e:
            dur = round((time.time() - t0) * 1000, 2)
            return ModelInferenceResult(
                content="",
                provider="gemini",
                model=self.model,
                duration_ms=dur,
                success=False,
                error=f"Gemini error: {str(e)}",
            )


def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """Robustly extracts first JSON object from Markdown code fence or text."""
    if not text:
        return None
    # 1. Try direct parse
    try:
        return json.loads(text.strip())
    except Exception:
        pass

    # 2. Extract from ```json ... ``` fence
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except Exception:
            pass

    # 3. Find outermost braces { ... }
    brace_match = re.search(r"(\{.*\})", text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(1))
        except Exception:
            pass

    return None


class SwarmModelProviderRouter:
    """Unified router across the 3 permitted providers with failover and circuit breaking."""

    def __init__(
        self,
        ollama_provider: Optional[ISwarmModelProvider] = None,
        openrouter_provider: Optional[ISwarmModelProvider] = None,
        gemini_provider: Optional[ISwarmModelProvider] = None,
        preferred_provider: str = "ollama",
    ):
        self.ollama = ollama_provider or OllamaSwarmProvider()
        self.openrouter = openrouter_provider or OpenRouterSwarmProvider()
        self.gemini = gemini_provider or GeminiSwarmProvider()
        self.preferred_provider = preferred_provider
        self._circuit_breakers: Dict[str, float] = {}

    def is_provider_available(self, name: str) -> bool:
        until = self._circuit_breakers.get(name, 0.0)
        return time.time() > until

    def trip_circuit_breaker(self, name: str, cooldown_sec: float = 60.0) -> None:
        self._circuit_breakers[name] = time.time() + cooldown_sec
        logger.warning(f"Tripped circuit breaker for provider '{name}' for {cooldown_sec}s")

    def query(
        self,
        messages: List[ModelPromptMessage],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_json: bool = True,
        timeout_sec: float = 25.0,
    ) -> ModelInferenceResult:
        """Attempts generation in ordered priority: preferred -> local ollama -> openrouter -> gemini."""
        providers_order = []
        if self.preferred_provider == "ollama":
            providers_order = [("ollama", self.ollama), ("openrouter", self.openrouter), ("gemini", self.gemini)]
        elif self.preferred_provider == "openrouter":
            providers_order = [("openrouter", self.openrouter), ("gemini", self.gemini), ("ollama", self.ollama)]
        elif self.preferred_provider == "gemini":
            providers_order = [("gemini", self.gemini), ("openrouter", self.openrouter), ("ollama", self.ollama)]
        else:
            providers_order = [("ollama", self.ollama), ("openrouter", self.openrouter), ("gemini", self.gemini)]

        errors = []
        for name, provider in providers_order:
            if not self.is_provider_available(name):
                continue
            res = provider.generate_chat(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_json=response_json,
                timeout_sec=timeout_sec,
            )
            if res.success:
                return res
            else:
                self.trip_circuit_breaker(name, cooldown_sec=30.0)
                errors.append(f"{name}: {res.error}")

        return ModelInferenceResult(
            content="",
            provider="none",
            success=False,
            error=f"All permitted providers failed: {'; '.join(errors)}",
        )
