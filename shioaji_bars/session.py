"""Shioaji session login/logout helpers.

`login()` takes each credential from the first source that has it:
1. explicit arguments
2. environment variables
3. `~/.shioaji/.env`

Accepted variable names, in the environment and in the file:
- `SHIOAJI_API_KEY`
- `SHIOAJI_SECRET` or `SHIOAJI_SECRET_KEY` (the latter matches shioaji's
  official documentation convention; `SHIOAJI_SECRET` wins if both are set)

The file is read inside `login()`, never at import time, and only when the
arguments and the environment leave a credential missing. A `.env` in the
current directory or next to the code is not read.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

import shioaji

logger = logging.getLogger(__name__)


def _credentials_in(source: Mapping[str, str | None]) -> tuple[str | None, str | None]:
    """(api_key, secret) found in an environment-style mapping."""
    return (
        source.get("SHIOAJI_API_KEY"),
        source.get("SHIOAJI_SECRET") or source.get("SHIOAJI_SECRET_KEY"),
    )


class ShioajiAuthError(Exception):
    """Credentials missing or login failed."""


def login(
    api_key: str | None = None,
    secret: str | None = None,
) -> Any:
    """Create + log into a shioaji.Shioaji() session.

    Args:
        api_key: defaults to SHIOAJI_API_KEY from the environment, then from
            `~/.shioaji/.env`
        secret: defaults to SHIOAJI_SECRET (or SHIOAJI_SECRET_KEY) from the
            environment, then from `~/.shioaji/.env`

    Returns:
        Logged-in shioaji.Shioaji() instance (caller closes via `logout`).
    """
    env_key, env_secret = _credentials_in(os.environ)
    api_key = api_key or env_key
    secret = secret or env_secret
    if not api_key or not secret:
        file_key, file_secret = _credentials_in(
            dotenv_values(Path.home() / ".shioaji" / ".env")
        )
        api_key = api_key or file_key
        secret = secret or file_secret
    if not api_key or not secret:
        raise ShioajiAuthError(
            "SHIOAJI_API_KEY + SHIOAJI_SECRET (or SHIOAJI_SECRET_KEY) required "
            "(pass args, set env vars, or put them in ~/.shioaji/.env)"
        )
    api = shioaji.Shioaji()
    api.login(api_key=api_key, secret_key=secret)
    logger.info("[shioaji-bars] logged in")
    return api


def logout(api: Any) -> None:
    """Log out of a shioaji session."""
    api.logout()
    logger.info("[shioaji-bars] logged out")
