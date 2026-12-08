"""Connection settings for model calls through the local Bifrost gateway."""

import os


def bifrost_enabled() -> bool:
    """Check whether model calls should use the local gateway."""

    return os.getenv("BIFROST_ENABLED", "false").strip().lower() == "true"


def bifrost_client_options(path: str = "/langchain") -> dict[str, str]:
    """Return Bifrost settings, or direct provider settings when disabled."""

    if not bifrost_enabled():
        return {}

    virtual_key = os.getenv("BIFROST_VIRTUAL_KEY", "").strip()
    if not virtual_key:
        raise ValueError("BIFROST_VIRTUAL_KEY is required when BIFROST_ENABLED=true")

    return {
        "base_url": f"http://bifrost:8080{path}",
        "api_key": virtual_key,
    }
