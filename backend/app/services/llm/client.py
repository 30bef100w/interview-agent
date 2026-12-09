import json
import re
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterator, Optional, Protocol

from openai import OpenAI

from app.config import settings
from app.observability.metrics import metrics_registry
from app.services.llm.manager import estimate_cost
from app.services.llm_alert import maybe_alert_llm_failure

_client: OpenAI | None = None

UsageCallback = Callable[[str, str, int, int, float], None]  # provider, model, in, out, cost_yuan


class LlmPort(Protocol):
    def chat_json(self, system: str, user: str) -> dict: ...
    def chat_json_many(self, calls: list[tuple[str, str]]) -> list[dict]: ...
    def chat_text(self, system: str, user: str) -> str: ...
    def chat_stream(self, system: str, user: str) -> Iterator[str]: ...


def get_openai_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            timeout=60,
        )
    return _client


def _new_client(base_url: str, api_key: str) -> OpenAI:
    # SDK 要求非空凭据；无鉴权兼容服务使用无敏感信息的占位值。
    return OpenAI(api_key=api_key or "local-no-auth", base_url=base_url, timeout=90)


class OpenAiLlm:
    """多 provider 适配器：chat_json/chat_json_many/chat_text/chat_stream + usage 记录。

    provider 参数决定 base_url/model/api_key；on_usage 回调用于用量统计。
    """

    def __init__(
        self,
        client: OpenAI | None = None,
        *,
        provider: str = "deepseek",
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        input_price_per_m: float = 1.0,
        output_price_per_m: float = 2.0,
        on_usage: UsageCallback | None = None,
        used_platform_key: bool = False,
    ) -> None:
        self.provider = provider
        self.model = model or settings.deepseek_model
        self._input_price = input_price_per_m
        self._output_price = output_price_per_m
        self.on_usage = on_usage
        if client is not None:
            self._client = client
        elif base_url is not None and api_key is not None:
            self._client = _new_client(base_url, api_key)
        else:
            self._client = get_openai_client()
        # 未显式传入自定义 Key 时走系统默认客户端，视为平台 Key
        self._used_platform_key = used_platform_key if (base_url is not None and api_key is not None) else True

    def _record(self, usage) -> None:
        if not usage or not self.on_usage:
            return
        inp = getattr(usage, "prompt_tokens", 0) or 0
        out = getattr(usage, "completion_tokens", 0) or 0
        cost = estimate_cost(inp, out, self._input_price, self._output_price)
        self.on_usage(self.provider, self.model, inp, out, cost)

    def _record_llm_metric(self, duration_ms: float, *, error: bool = False) -> None:
        metrics_registry.record_llm(
            error=error, duration_ms=duration_ms, model=self.model
        )

    def _on_llm_error(self, exc: Exception) -> None:
        try:
            maybe_alert_llm_failure(
                exc,
                provider=self.provider,
                model=self.model,
                used_platform_key=self._used_platform_key,
            )
        except Exception:
            pass

    def chat_json(self, system: str, user: str, *, max_retries: int = 2) -> dict:
        last_err: Exception | None = None
        for _ in range(max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    response_format={"type": "json_object"},
                    # 规划/追问需一定多样性；过高易破坏 JSON 稳定
                    temperature=0.5,
                )
                self._record(resp.usage)
                parsed = _parse_json(resp.choices[0].message.content or "")
                self._record_llm_metric((time.perf_counter() - t0) * 1000)
                return parsed
            except Exception as e:  # noqa: BLE001
                self._record_llm_metric((time.perf_counter() - t0) * 1000, error=True)
                self._on_llm_error(e)
                last_err = e
        raise last_err  # type: ignore[misc]

    def chat_json_many(self, calls: list[tuple[str, str]]) -> list[dict]:
        if not calls:
            return []
        with ThreadPoolExecutor(max_workers=min(len(calls), 4)) as pool:
            futures = [pool.submit(self.chat_json, s, u) for s, u in calls]
            return [f.result() for f in futures]

    def chat_text(self, system: str, user: str) -> str:
        t0 = time.perf_counter()
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.7,
            )
            self._record(resp.usage)
            self._record_llm_metric((time.perf_counter() - t0) * 1000)
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:
            self._record_llm_metric((time.perf_counter() - t0) * 1000, error=True)
            self._on_llm_error(e)
            raise

    def chat_stream(self, system: str, user: str) -> Iterator[str]:
        t0 = time.perf_counter()
        err = False
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.7,
                stream=True,
                stream_options={"include_usage": True},
            )
            for chunk in resp:
                if chunk.usage:
                    self._record(chunk.usage)
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta
        except Exception as e:
            err = True
            self._on_llm_error(e)
            raise
        finally:
            self._record_llm_metric((time.perf_counter() - t0) * 1000, error=err)


class StreamingLlm:
    """装饰 LlmPort：chat_text 逐 token 转发给 on_token（SSE 用），其余方法原样透传。

    引擎逻辑不变，只换 llm 实现即可把面试官消息流式推给客户端。
    """

    def __init__(self, inner: LlmPort, on_token: Callable[[str], None],
                 on_question_ready: Callable[[str, bool], None] | None = None) -> None:
        self._inner = inner
        self._on_token = on_token
        self._on_question_ready = on_question_ready

    def chat_json(self, system: str, user: str, **kwargs) -> dict:
        return self._inner.chat_json(system, user, **kwargs)

    def chat_json_many(self, calls: list[tuple[str, str]]) -> list[dict]:
        return self._inner.chat_json_many(calls)

    def chat_text(self, system: str, user: str) -> str:
        parts: list[str] = []
        for token in self._inner.chat_stream(system, user):
            parts.append(token)
            self._on_token(token)
        return "".join(parts).strip()

    def chat_stream(self, system: str, user: str) -> Iterator[str]:
        yield from self._inner.chat_stream(system, user)

    def emit_tokens(self, text: str) -> None:
        """将已生成的面试官话术分片推给客户端（八股/追问等非 chat_text 路径）。"""
        if not text:
            return
        step = 2
        for i in range(0, len(text), step):
            self._on_token(text[i : i + step])

    def question_ready(self, text: str, *, buffered: bool = False) -> None:
        if not text:
            return
        if self._on_question_ready is not None:
            self._on_question_ready(text, buffered)
        elif buffered:
            self.emit_tokens(text)


def _extract_json_object(content: str) -> str | None:
    start = content.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    escape = False
    for i, ch in enumerate(content[start:], start):
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return content[start : i + 1]
    return None


def _loads_json_object(blob: str) -> dict:
    try:
        out = json.loads(blob)
        if isinstance(out, dict):
            return out
    except json.JSONDecodeError:
        pass
    relaxed = re.sub(r",(\s*[}\]])", r"\1", blob)
    out = json.loads(relaxed)
    if not isinstance(out, dict):
        raise ValueError("LLM JSON 根节点不是对象")
    return out


def _parse_json(content: str) -> dict:
    content = content.strip()
    try:
        out = json.loads(content)
        if isinstance(out, dict):
            return out
    except json.JSONDecodeError:
        pass
    blob = _extract_json_object(content)
    if blob:
        try:
            return _loads_json_object(blob)
        except (json.JSONDecodeError, ValueError):
            pass
    m = re.search(r"\{.*\}", content, re.DOTALL)
    if m:
        return _loads_json_object(m.group(0))
    raise ValueError(f"LLM 输出不是有效 JSON: {content[:200]}")


class UsageSink:
    """用法：UsageSink(session_id, user_id, db) → 构造 OpenAiLlm 时传 on_usage=sink.record"""

    def __init__(
        self,
        user_id: int,
        session_id: int | None,
        db,
        *,
        used_platform_key: bool = False,
    ) -> None:
        self._user_id = user_id
        self._session_id = session_id
        self._db = db
        self._used_platform_key = 1 if used_platform_key else 0
        self._lock = threading.Lock()

    def record(self, provider: str, model: str, inp: int, out: int, cost: float) -> None:
        with self._lock:
            self._add_usage(provider, model, inp, out, cost)

    def _add_usage(self, provider, model, inp, out, cost):
        from app.models.llm_usage import LLMUsage

        self._db.add(
            LLMUsage(
                user_id=self._user_id,
                session_id=self._session_id,
                provider=provider,
                model=model,
                input_tokens=inp,
                output_tokens=out,
                cost_yuan=cost,
                used_platform_key=self._used_platform_key,
            )
        )
