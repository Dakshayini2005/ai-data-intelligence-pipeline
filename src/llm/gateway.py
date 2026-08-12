import asyncio
import random
import time

class ProviderError(Exception):
    def __init__(self, status_code, message=""):
        self.status_code = status_code
        super().__init__(message)

RETRYABLE_ERRORS = {429, 500, 502, 503, 504}
PROVIDER_ORDER = ["gemini", "groq", "deepseek"]

# provider -> unix timestamp after which it's eligible to be tried again
_provider_cooldowns = {}
COOLDOWN_SECONDS = 120  # how long to skip a provider after it gets rate-limited

def is_provider_dead(provider):
    until = _provider_cooldowns.get(provider)
    return until is not None and time.time() < until

def mark_provider_dead(provider, cooldown=COOLDOWN_SECONDS):
    _provider_cooldowns[provider] = time.time() + cooldown

async def call_with_backoff(provider, prompt, max_retries=4):
    """Retries a single provider, raises the last error if all attempts fail."""
    for attempt in range(max_retries):
        try:
            return await call_provider(provider, prompt)
        except ProviderError as e:
            if e.status_code == 429:
                if attempt == max_retries - 1:
                    raise
                delay = min(30, 1 * (2 ** attempt)) + random.uniform(0, 0.5)
                await asyncio.sleep(delay)
                continue
            elif e.status_code in RETRYABLE_ERRORS:  # 500/502/503/504
                if attempt == max_retries - 1:
                    raise
                delay = min(15, 1 * (2 ** attempt)) + random.uniform(0, 0.5)
                await asyncio.sleep(delay)
                continue
            else:
                # 400, 401, etc. — don't retry, don't fall back
                raise

async def generate_with_fallback(prompt):
    last_error = None
    for provider in PROVIDER_ORDER:
        if is_provider_dead(provider):
            continue
        try:
            result = await call_with_backoff(provider, prompt)
            return result
        except ProviderError as e:
            last_error = e
            if e.status_code == 429:
                # exhausted retries on this provider — circuit-break it
                mark_provider_dead(provider)
                continue
            elif e.status_code in RETRYABLE_ERRORS:
                mark_provider_dead(provider, cooldown=30)
                continue
            else:
                raise  # non-retryable (400/401) — surface immediately

    raise RuntimeError(f"All LLM providers failed. Last error: {last_error}")