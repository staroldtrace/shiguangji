"""
Unified AI Gateway Service
Provides text generation, image generation, and multi-turn chat
via OpenAI-compatible APIs (DeepSeek, MiniMax, OpenRouter).
"""

import httpx
import urllib.parse
import os
from pathlib import Path
import database as db


class AIGateway:
    """Unified interface for multiple AI providers."""

    PROVIDER_DEFAULTS = {
        "deepseek": {
            "base_url": "https://api.deepseek.com/chat/completions",
            "model": "deepseek-chat",
        },
        "minimax": {
            "base_url": "https://api.minimax.io/v1/text/chatcompletion_v2",
            "model": "MiniMax-Text-01",
        },
        "openrouter_minimax": {
            "base_url": "https://openrouter.ai/api/v1/chat/completions",
            "model": "minimax/minimax-m2.5",
        },
    }

    COST_PER_MILLION = {
        "deepseek": {"prompt": 0.27, "completion": 1.10},
        "minimax": {"prompt": 0.10, "completion": 0.10},
        "openrouter_minimax": {"prompt": 0.0, "completion": 0.0},
    }

    def __init__(self, logger):
        self.logger = logger
        self.config = {}

    async def load_config(self):
        """Read AI settings from the database (async)."""
        try:
            settings = await db.get_settings()
            self.config = {
                "ai_provider": settings.get("ai_provider", "deepseek"),
                "deepseek_api_key": settings.get("deepseek_api_key", ""),
                "minimax_api_key": settings.get("minimax_api_key", ""),
                "openrouter_api_key": settings.get("openrouter_api_key", ""),
                "ai_base_url": settings.get("ai_base_url", ""),
                "ai_model": settings.get("ai_model", ""),
                "ai_use_developer_key": settings.get("ai_use_developer_key", "true"),
            }
        except Exception as e:
            self.logger.error(f"Failed to load AI config: {e}")
            self.config = {}

    def _get_provider_config(self):
        """Resolve the active provider, base URL, model, and API key."""
        provider = self.config.get("ai_provider", "deepseek")
        defaults = self.PROVIDER_DEFAULTS.get(provider, self.PROVIDER_DEFAULTS["deepseek"])

        base_url = self.config.get("ai_base_url") or defaults["base_url"]
        model = self.config.get("ai_model") or defaults["model"]

        if provider == "deepseek":
            api_key = self.config.get("deepseek_api_key", "")
        elif provider == "minimax":
            api_key = self.config.get("minimax_api_key", "")
        elif provider == "openrouter_minimax":
            api_key = self.config.get("openrouter_api_key", "")
        else:
            api_key = self.config.get("deepseek_api_key", "")

        return provider, base_url, model, api_key

    async def generate_text(self, prompt, system_prompt="", model=None, max_tokens=1200, module="reader"):
        """
        Generate text from a single prompt using the configured provider.

        Args:
            module: Module name for usage logging (reader/creation/publish).

        Returns:
            dict: {"text": str, "prompt_tokens": int, "completion_tokens": int, "model": str}
        """
        provider, base_url, default_model, api_key = self._get_provider_config()
        model = model or default_model

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        return await self._call_chat_api(
            provider=provider,
            base_url=base_url,
            model=model,
            api_key=api_key,
            messages=messages,
            max_tokens=max_tokens,
            module=module,
            action="generate_text",
        )

    async def chat(self, messages, model=None, module="reader"):
        """
        Multi-turn chat completion.

        Args:
            messages: List of message dicts with 'role' and 'content'.
            model: Optional model override.
            module: Module name for usage logging (reader/creation/publish).

        Returns:
            dict: {"text": str, "prompt_tokens": int, "completion_tokens": int, "model": str}
        """
        provider, base_url, default_model, api_key = self._get_provider_config()
        model = model or default_model

        return await self._call_chat_api(
            provider=provider,
            base_url=base_url,
            model=model,
            api_key=api_key,
            messages=messages,
            max_tokens=1200,
            module=module,
            action="chat",
        )

    async def _call_chat_api(self, provider, base_url, model, api_key, messages, max_tokens, module="reader", action="generate_text"):
        """Internal: call an OpenAI-compatible chat completions endpoint."""
        headers = {
            "Content-Type": "application/json",
        }

        if provider == "openrouter_minimax":
            headers["Authorization"] = f"Bearer {api_key}"
            headers["HTTP-Referer"] = "https://shiguangji.app"
            headers["X-Title"] = "ShiGuangJi"
        else:
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
        }

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(base_url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()

            choice = data.get("choices", [{}])[0]
            text = choice.get("message", {}).get("content", "")
            usage = data.get("usage", {})
            prompt_tokens = usage.get("prompt_tokens", 0)
            completion_tokens = usage.get("completion_tokens", 0)

            # Log usage
            cost = self._estimate_cost(provider, model, prompt_tokens, completion_tokens)
            key_source = "developer" if self.config.get("ai_use_developer_key", "true") == "true" else "user"
            await self._log_usage(
                module=module,
                action=action,
                provider=provider,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=cost,
                key_source=key_source,
            )

            return {
                "text": text,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "model": model,
            }

        except httpx.TimeoutException:
            self.logger.error("AI API request timed out")
            return {"text": "[Error: Request timed out]", "prompt_tokens": 0, "completion_tokens": 0, "model": model}
        except httpx.HTTPStatusError as e:
            self.logger.error(f"AI API HTTP error: {e.response.status_code} - {e.response.text[:500]}")
            return {"text": f"[Error: HTTP {e.response.status_code}]", "prompt_tokens": 0, "completion_tokens": 0, "model": model}
        except Exception as e:
            self.logger.error(f"AI API error: {e}")
            return {"text": f"[Error: {str(e)}]", "prompt_tokens": 0, "completion_tokens": 0, "model": model}

    async def generate_image(self, prompt, provider="minimax"):
        """
        Generate an image from a text prompt.

        Args:
            prompt: Image description.
            provider: 'minimax' or 'pollinations'.

        Returns:
            dict: {"image_url": str, "path": str}
        """
        if provider == "minimax":
            return await self._generate_image_minimax(prompt)
        else:
            return await self._generate_image_pollinations(prompt)

    async def _generate_image_minimax(self, prompt):
        """Generate image via MiniMax T2I-01 API."""
        api_key = self.config.get("minimax_api_key", "")
        if not api_key:
            self.logger.warning("MiniMax API key not set, falling back to Pollinations")
            return await self._generate_image_pollinations(prompt)

        url = "https://api.minimax.io/v1/image_generation"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        payload = {
            "model": "T2I-01",
            "prompt": prompt,
        }

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()

            image_url = data.get("data", {}).get("url", "")
            if not image_url:
                # Try alternate response format
                image_url = data.get("data", [{}])[0].get("url", "") if isinstance(data.get("data"), list) else ""

            if not image_url:
                self.logger.warning("MiniMax returned no image URL, falling back to Pollinations")
                return await self._generate_image_pollinations(prompt)

            # Download image to local storage
            local_path = await self._download_image(image_url, prompt)

            return {"image_url": image_url, "path": local_path}

        except Exception as e:
            self.logger.error(f"MiniMax image generation error: {e}")
            return await self._generate_image_pollinations(prompt)

    async def _generate_image_pollinations(self, prompt):
        """Generate image via Pollinations.ai (free fallback)."""
        encoded_prompt = urllib.parse.quote(prompt, safe="")
        image_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"

        try:
            local_path = await self._download_image(image_url, prompt)
            return {"image_url": image_url, "path": local_path}
        except Exception as e:
            self.logger.error(f"Pollinations image download error: {e}")
            return {"image_url": image_url, "path": ""}

    async def _download_image(self, url, prompt="image"):
        """Download an image to the EPUB images directory."""
        epub_dir = Path(self.config.get("epub_dir", "data/epubs"))
        images_dir = epub_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        import time
        import hashlib

        name_hash = hashlib.md5(prompt.encode()).hexdigest()[:8]
        timestamp = int(time.time())
        filename = f"ai_{timestamp}_{name_hash}.jpg"
        local_path = images_dir / filename

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            with open(local_path, "wb") as f:
                f.write(response.content)

        return str(local_path)

    async def _log_usage(self, module, action, provider, model, prompt_tokens, completion_tokens, cost_usd, key_source):
        """Log AI usage to the database."""
        try:
            await db.log_ai_usage(
                module=module,
                action=action,
                provider=provider,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=cost_usd,
                key_source=key_source,
            )
        except Exception as e:
            self.logger.error(f"Failed to log AI usage: {e}")

    def _estimate_cost(self, provider, model, prompt_tokens, completion_tokens):
        """Estimate cost in USD based on token usage."""
        rates = self.COST_PER_MILLION.get(provider, {"prompt": 0.0, "completion": 0.0})
        prompt_cost = (prompt_tokens / 1_000_000) * rates["prompt"]
        completion_cost = (completion_tokens / 1_000_000) * rates["completion"]
        return round(prompt_cost + completion_cost, 6)
