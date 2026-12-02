"""Detect when Toontown: Corporate Clash is running."""

from __future__ import annotations

import re
from collections.abc import Iterable


def is_corporate_clash_process(
    name: str = "",
    executable: str = "",
    command_line: Iterable[str] | None = None,
) -> bool:
    del command_line  # never scan arbitrary arguments; they caused false positives
    text = f"{name or ''} {executable or ''}".casefold()
    compact = re.sub(r"[^a-z0-9]", "", text)
    return "corporateclash" in compact or "corporate clash" in text


def corporate_clash_running() -> bool:
    try:
        import psutil
    except Exception:
        return False
    for process in psutil.process_iter(["name", "exe", "cmdline"]):
        try:
            info = process.info
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if is_corporate_clash_process(
            info.get("name") or "",
            info.get("exe") or "",
        ):
            return True
    return False
