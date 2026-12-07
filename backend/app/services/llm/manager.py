"""LLM 多 provider 管理：配置加载、key 加密、用量换算、按用户配置构造 client。

配置源：backend/data/llm_providers.json（修改后无需重启，每次请求重新读取）
"""
import base64
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.config import settings

_DATA_DIR = Path(__file__).resolve().parents[3] / "data"
_PROVIDERS_PATH = _DATA_DIR / "llm_providers.json"
CUSTOM_PROVIDER_ID = "custom"


def load_providers() -> dict:
    """每次从磁盘读取，便于热更新 llm_providers.json。"""
    with open(_PROVIDERS_PATH, encoding="utf-8") as f:
        return json.load(f)


def catalog_version() -> int:
    return int(load_providers().get("version") or 0)


# 旧版 catalog 中的 model id → 新版（用户库里可能仍存旧 id）
_MODEL_ALIASES: dict[str, str] = {
    "deepseek-chat": "deepseek-v4-flash",
    "deepseek-reasoner": "deepseek-v4-pro",
    "glm-4-flash": "glm-4.7-flash",
    "glm-4-air": "glm-5.3-flash",
    "glm-4-plus": "glm-5.3",
    "glm-4.7": "glm-5.3",
    "glm-5": "glm-5.3",
    "kimi-k2-turbo-preview": "kimi-k3",
    "moonshot-v1-32k": "kimi-k3",
    "moonshot-v1-8k": "kimi-k3",
    "qwen-max": "qwen3.8-max",
    "qwen3-max": "qwen3.8-max",
    "doubao-pro-32k": "doubao-seed-1-6-250615",
    "deepseek-ai/DeepSeek-V3": "deepseek-ai/DeepSeek-V4-Flash",
    "zai-org/GLM-4.7": "zai-org/GLM-5.2",
    "zai-org/GLM-5": "zai-org/GLM-5.2",
}


def normalize_model_id(provider_id: str, model_id: str) -> str:
    """将历史 model id 映射到当前 catalog；无效则返回该 provider 的推荐模型。"""
    mid = _MODEL_ALIASES.get(model_id, model_id)
    if find_model(provider_id, mid):
        return mid
    p = find_provider(provider_id)
    if not p:
        return mid
    for m in p.get("models") or []:
        if m.get("recommended"):
            return str(m["id"])
    return str(p["models"][0]["id"]) if p.get("models") else mid


def list_providers() -> list[dict]:
    """预置 provider 列表（不含 key）。"""
    providers = [
        {
            "id": p["id"],
            "name": p["name"],
            "base_url": p["base_url"],
            "doc_url": p.get("doc_url", ""),
            "key_hint": p.get("key_hint", ""),
            "key_prefix": p.get("key_prefix", ""),
            "note": p.get("note", ""),
            "models": p["models"],
        }
        for p in load_providers()["providers"]
    ]
    providers.append({
        "id": CUSTOM_PROVIDER_ID,
        "name": "自定义 OpenAI 兼容接口",
        "base_url": "",
        "doc_url": "",
        "key_hint": "填写接口 Base URL（例如 https://api.example.com/v1）和模型名；系统会请求 /chat/completions",
        "key_prefix": "",
        "note": "仅支持 OpenAI Chat Completions 兼容协议",
        "models": [],
    })
    return providers


def find_provider(provider_id: str) -> dict | None:
    if provider_id == CUSTOM_PROVIDER_ID:
        return {"id": CUSTOM_PROVIDER_ID, "name": "自定义 OpenAI 兼容接口", "base_url": "", "models": []}
    return next(
        (p for p in load_providers()["providers"] if p["id"] == provider_id), None
    )


def find_model(provider_id: str, model_id: str) -> dict | None:
    if provider_id == CUSTOM_PROVIDER_ID:
        return None
    p = find_provider(provider_id)
    if not p:
        return None
    return next((m for m in p["models"] if m["id"] == model_id), None)


def normalize_custom_base_url(raw: str) -> str:
    """规范化 OpenAI 兼容 Base URL，避免 SDK 拼出重复的 chat/completions。"""
    value = str(raw or "").strip()
    if not value:
        raise HTTPException(status_code=400, detail="请填写自定义接口 Base URL")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Base URL 必须是 http:// 或 https:// 地址")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Base URL 不要包含账号或密码")
    path = parsed.path.rstrip("/")
    for suffix in ("/chat/completions", "/v1/chat/completions"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, "")).rstrip("/")


def _fernet() -> Fernet:
    # 用 jwt_secret 派生密钥（够用；生产可换独立 SECRET）
    import hashlib

    key = hashlib.sha256(settings.jwt_secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_key(plain: str) -> str:
    if not plain:
        return ""
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_key(encrypted: str) -> str:
    if not encrypted:
        return ""
    try:
        return _fernet().decrypt(encrypted.encode()).decode()
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise HTTPException(status_code=409, detail="已保存的 API Key 无法解密，请在模型设置中重新填写") from exc


def resolve_llm_config(
    user_provider: str, user_model: str, user_key_encrypted: str, use_default: bool,
    custom_base_url: str = "", custom_model: str = "",
) -> dict:
    """解析用户的 LLM 配置 → (base_url, api_key, model, provider, input_price, output_price)。

    用户未配 key（use_default）→ 系统默认 DeepSeek key 兜底。
    """
    if user_provider == CUSTOM_PROVIDER_ID and not use_default:
        model_id = str(custom_model or user_model or "").strip()
        if not model_id:
            raise HTTPException(status_code=409, detail="请填写自定义接口模型名")
        return {
            "provider": CUSTOM_PROVIDER_ID,
            "model": model_id[:128],
            "base_url": normalize_custom_base_url(custom_base_url),
            "api_key": decrypt_key(user_key_encrypted) if user_key_encrypted else "",
            "input_price_per_m": 0.0,
            "output_price_per_m": 0.0,
        }
    p = find_provider("deepseek" if use_default else (user_provider or "deepseek"))
    if not p:
        p = find_provider("deepseek")
    model = find_model(p["id"], user_model) or p["models"][0]
    if use_default:
        api_key = settings.deepseek_api_key
        base_url = settings.deepseek_base_url
        model_id = settings.deepseek_model
        m = find_model("deepseek", model_id) or {"input_price_per_m": 1.0, "output_price_per_m": 2.0}
    else:
        if not user_key_encrypted:
            raise HTTPException(status_code=409, detail="请填写自己的 API Key，或明确切换至平台配置")
        api_key = decrypt_key(user_key_encrypted)
        base_url = p["base_url"]
        model_id = model["id"]
        m = model
    return {
        "provider": p["id"],
        "model": model_id,
        "base_url": base_url,
        "api_key": api_key,
        "input_price_per_m": m["input_price_per_m"],
        "output_price_per_m": m["output_price_per_m"],
    }


def estimate_cost(input_tokens: int, output_tokens: int, input_price_per_m: float, output_price_per_m: float) -> float:
    """token → 金额（元）。"""
    return round(
        input_tokens / 1_000_000 * input_price_per_m
        + output_tokens / 1_000_000 * output_price_per_m,
        6,
    )
