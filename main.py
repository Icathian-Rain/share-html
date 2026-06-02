import os

import uvicorn


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    uvicorn.run(
        "app.main:app",
        host=os.getenv("HTML_SHARE_HOST", "127.0.0.1"),
        port=int(os.getenv("HTML_SHARE_PORT", "8000")),
        reload=env_bool("HTML_SHARE_RELOAD", True),
    )


if __name__ == "__main__":
    main()
