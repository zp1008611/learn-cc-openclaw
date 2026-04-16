import os
import threading
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(override=True)

_client: Anthropic | None = None
_init_lock = threading.Lock()


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if value is None or value == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def get_client() -> Anthropic:
    global _client
    if _client is None:
        with _init_lock:
            if _client is None:
                kwargs = {
                    "api_key": _require_env("OPENROUTER_API_KEY"),
                    "base_url": os.getenv(
                        "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
                    ),
                }
                _client = Anthropic(**kwargs)
    return _client


def get_model() -> str:
    return os.getenv("OPENROUTER_MODEL") or "moonshotai/kimi-k2.5"
