import json
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.config import Settings


class ProviderError(Exception):
    """Safe failure category only. Provider response text may contain user data."""


class FunctionCall(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(max_length=80)
    arguments: str = Field(max_length=4096)


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,128}$")
    type: Literal["function"]
    function: FunctionCall


class AssistantMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: Literal["assistant"] = "assistant"
    content: str | None = Field(default=None, max_length=12000)
    tool_calls: list[ToolCall] | None = Field(default=None, max_length=6)


class ModelProvider:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def complete(
        self, messages: list[dict], tools: list[dict]
    ) -> tuple[AssistantMessage, int | None]:
        config = self.settings
        if not config.llm_available:
            raise ProviderError("model_not_configured")
        payload = dict(model=config.llm_model, messages=messages, temperature=0, max_tokens=1800)
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        if urlsplit(config.llm_base_url).hostname == "api.deepseek.com":
            payload["thinking"] = {"type": "disabled"}
        headers = {"Content-Type": "application/json"}
        if config.llm_api_key:
            headers["Authorization"] = "Bearer " + config.llm_api_key.get_secret_value()
        try:
            async with httpx.AsyncClient(
                timeout=config.llm_timeout_seconds, follow_redirects=False, trust_env=False
            ) as client:
                async with client.stream(
                    "POST", config.llm_base_url + "/chat/completions", headers=headers, json=payload
                ) as response:
                    if response.status_code == 429:
                        raise ProviderError("provider_rate_limited")
                    if response.status_code != 200:
                        raise ProviderError("provider_rejected")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 256 * 1024:
                            raise ProviderError("provider_response_limit")
            if config.llm_api_key and config.llm_api_key.get_secret_value().encode() in body:
                raise ProviderError("invalid_model_response")
            data = json.loads(body)
            if not isinstance(data, dict) or not isinstance(data.get("usage") or {}, dict):
                raise ProviderError("invalid_model_response")
            message = AssistantMessage.model_validate(data["choices"][0]["message"])
            usage = (data.get("usage") or {}).get("total_tokens")
            return message, usage if type(usage) is int and usage >= 0 else None
        except httpx.TimeoutException:
            raise ProviderError("model_timeout") from None
        except httpx.HTTPError:
            raise ProviderError("model_unavailable") from None
        except (ValueError, KeyError, IndexError, TypeError, RecursionError):
            raise ProviderError("invalid_model_response") from None
