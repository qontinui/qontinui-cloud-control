#!/usr/bin/env python3
"""Gate: the host's locked versions satisfy this package's peer ranges.

This package is never installed by npm. qontinui-web's overlay
(`npm run cloud:install`) links it into
`frontend/node_modules/@qontinui/cloud-control` by a directory junction, so
npm never reads its `peerDependencies` and never reports a mismatch. The ranges
read `^14` (next) and `^18` (react, react-dom) while the host ran Next 15.5.19
and React 19.1.5, and nothing noticed. This check is the only place they are
enforced: it reads the host's lockfile and tests each peer's locked version
against the range declared here.

For each peer, the host version is `packages["node_modules/<name>"].version`
in the lockfile (lockfileVersion 2 or 3). The range grammar is deliberately
small: `||`-separated alternatives of `^MAJOR[.MINOR[.PATCH]]`, with npm's
caret semantics (a 0.x caret stays inside its minor, a 0.0.x caret inside its
patch, and a prerelease host version satisfies no caret here, as in npm).

Exit codes:
    0  every peer is satisfied;
    1  a peer the host version does not satisfy, or one the host does not lock;
       the message names each such peer, the host version and the range;
    2  the check cannot evaluate its input as specified: a range outside the
       grammar (the message names it), no peers declared, or an unreadable or
       wrongly shaped file. Never a pass.

stdlib only. From a directory holding both checkouts:

    python3 cloud-control/scripts/check_host_peer_ranges.py \\
        --package-json cloud-control/package.json \\
        --host-lock qontinui-web/frontend/package-lock.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

_CARET = re.compile(r"\^(0|[1-9]\d*)(?:\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?)?")
_VERSION = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?"
)

Triple = tuple[int, int, int]


class RangeError(ValueError):
    """A range outside the supported grammar."""


class InputError(Exception):
    """An input file that cannot be read, or is not the expected shape."""


@dataclass(frozen=True)
class Caret:
    """One `^MAJOR[.MINOR[.PATCH]]` alternative, as a half-open interval."""

    lower: Triple
    upper: Triple

    def admits(self, version: Triple) -> bool:
        return self.lower <= version < self.upper


def parse_caret(text: str) -> Caret:
    match = _CARET.fullmatch(text)
    if match is None:
        raise RangeError(text)
    major = int(match.group(1))
    minor = None if match.group(2) is None else int(match.group(2))
    patch = None if match.group(3) is None else int(match.group(3))
    lower = (major, minor or 0, patch or 0)
    # npm's caret: the left-most non-zero component that was written may not
    # change. `^0` and `^0.0` are the cases where that component was never
    # written, so the left-most written one bounds the range instead.
    if major > 0 or minor is None:
        upper = (major + 1, 0, 0)
    elif minor > 0 or patch is None:
        upper = (0, minor + 1, 0)
    else:
        upper = (0, 0, patch + 1)
    return Caret(lower, upper)


def parse_range(text: str) -> list[Caret]:
    """Parse `||`-separated caret alternatives; raise RangeError otherwise."""
    alternatives = [part.strip() for part in text.split("||")]
    if any(not part for part in alternatives):
        raise RangeError(text)
    try:
        return [parse_caret(part) for part in alternatives]
    except RangeError:
        raise RangeError(text) from None


def parse_version(text: str) -> tuple[Triple, bool] | None:
    """Return (MAJOR, MINOR, PATCH) and whether it is a prerelease, or None."""
    match = _VERSION.fullmatch(text)
    if match is None:
        return None
    triple = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    return triple, match.group(4) is not None


def satisfies(version: str, carets: list[Caret]) -> bool:
    parsed = parse_version(version)
    if parsed is None:
        return False
    triple, prerelease = parsed
    # npm admits a prerelease only through a comparator that names a prerelease
    # of the same MAJOR.MINOR.PATCH, and this grammar has no such comparator.
    if prerelease:
        return False
    return any(caret.admits(triple) for caret in carets)


def read_json_object(path: Path, what: str) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc}") from None
    if not isinstance(data, dict):
        raise InputError(f"{what} {path} is not a JSON object")
    return data


def _fail(code: int, message: str) -> int:
    # The per-peer lines go to stdout; flush them first so a CI log shows them
    # before the summary rather than after it.
    sys.stdout.flush()
    print(f"check_host_peer_ranges: {message}", file=sys.stderr)
    return code


def check(package: dict[str, object], lock: dict[str, object]) -> int:
    peers = package.get("peerDependencies")
    if not isinstance(peers, dict) or not peers:
        return _fail(2, "package.json declares no peerDependencies to check")
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        return _fail(
            2,
            "host lock has no `packages` map (lockfileVersion 2 or 3 expected, "
            f"got {lock.get('lockfileVersion')!r})",
        )

    ranges: dict[str, tuple[str, list[Caret]]] = {}
    for name, spec in peers.items():
        if not isinstance(spec, str):
            return _fail(2, f"peer {name}: range {spec!r} is not a string")
        try:
            ranges[name] = (spec, parse_range(spec))
        except RangeError:
            return _fail(
                2,
                f"peer {name}: unsupported range {spec!r} (supported: "
                "`||`-separated alternatives of ^MAJOR[.MINOR[.PATCH]])",
            )

    unsatisfied: list[str] = []
    for name, (spec, carets) in ranges.items():
        entry = packages.get(f"node_modules/{name}")
        version = entry.get("version") if isinstance(entry, dict) else None
        if not isinstance(version, str):
            line = f"{name}: the host lock has no version for it; range {spec}"
        elif satisfies(version, carets):
            print(f"ok   {name}: host {version} satisfies {spec}")
            continue
        else:
            line = f"{name}: host {version} does not satisfy {spec}"
        print(f"FAIL {line}")
        unsatisfied.append(line)

    if unsatisfied:
        return _fail(
            1,
            "the host's locked versions leave a declared peer range: "
            + "; ".join(unsatisfied),
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check this package's peer ranges against a host lockfile."
    )
    parser.add_argument("--package-json", required=True, type=Path)
    parser.add_argument("--host-lock", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        package = read_json_object(args.package_json, "package.json")
        lock = read_json_object(args.host_lock, "host lock")
    except InputError as exc:
        return _fail(2, str(exc))
    return check(package, lock)


if __name__ == "__main__":
    sys.exit(main())
