#!/usr/bin/env python3
"""Guard: cloud-control must not read the device-session / auth-analytics tables.

qontinui-web is deleting the device-session surface (its `DeviceSession`,
`SessionActivity` and `AnalyticsEvent` models and the security/session health
services). cloud-control compiles against web's `app.*`, so any import of those
modules, or call of the retired health-service methods, would break the moment
web lands the deletion. This check keeps cloud-control clear of them.

Two things are scanned under ``backend/qontinui_cloud_control``:

1. Imports of the retired web modules (an AST walk, so a mention inside a
   comment or docstring is not a hit).
2. The attribute/name ``get_security_warnings`` / ``get_session_stats``, which
   an import guard cannot see because they are reached through the
   ``health_service`` object (an AST walk over Name and Attribute nodes).

stdlib only. Run from the repo root:

    python3 scripts/check_retired_session_symbols.py
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

SOURCE_DIR = "backend/qontinui_cloud_control"

RETIRED_MODULES = (
    "app.models.device_session",
    "app.models.analytics_event",
    "app.models.session_activity",
    "app.services.health.security_health",
    "app.services.health.session_health",
)

RETIRED_NAMES = (
    "get_security_warnings",
    "get_session_stats",
    "DeviceSession",
    "SessionActivity",
    "AnalyticsEvent",
)


def _imports_retired_module(module: str) -> bool:
    return any(module == m or module.startswith(m + ".") for m in RETIRED_MODULES)


def _violations_in(tree: ast.AST) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _imports_retired_module(alias.name):
                    found.append((node.lineno, f"imports {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if _imports_retired_module(module):
                found.append((node.lineno, f"imports from {module}"))
            else:
                # `from app.models import device_session` names the module too.
                for alias in node.names:
                    full = f"{module}.{alias.name}"
                    if _imports_retired_module(full):
                        found.append((node.lineno, f"imports {full}"))
                    elif alias.name in RETIRED_NAMES:
                        found.append((node.lineno, f"imports {alias.name}"))
        elif isinstance(node, ast.Attribute) and node.attr in RETIRED_NAMES:
            found.append((node.lineno, f"uses .{node.attr}"))
        elif isinstance(node, ast.Name) and node.id in RETIRED_NAMES:
            found.append((node.lineno, f"uses {node.id}"))
    return found


def find_violations(root: Path) -> list[str]:
    out: list[str] = []
    base = root / SOURCE_DIR
    if not base.is_dir():
        return out
    for path in sorted(base.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for lineno, what in _violations_in(tree):
            out.append(f"{path.relative_to(root).as_posix()}:{lineno}: {what}")
    return out


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    if not (root / SOURCE_DIR).is_dir():
        print(f"{SOURCE_DIR} not found under {root}", file=sys.stderr)
        return 2
    violations = find_violations(root)
    for v in violations:
        print(v)
    if violations:
        print(
            f"\n{len(violations)} use(s) of the retired device-session surface.",
            file=sys.stderr,
        )
        return 1
    print("No retired device-session symbols in backend/qontinui_cloud_control.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
