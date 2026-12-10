"""Load config.yaml and .env once. Thresholds and model names come only from here."""
import functools
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=True)  # .env wins over stray shell variables


@functools.lru_cache(maxsize=1)
def cfg() -> dict:
    with open(ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


def env(name: str, required: bool = True) -> str | None:
    value = os.environ.get(name)
    if required and not value:
        raise RuntimeError(f"{name} is not set; add it to .env")
    return value


def data_root() -> Path:
    return Path(env("DATA_ROOT"))


def path(key: str) -> Path:
    return ROOT / cfg()["paths"][key]
