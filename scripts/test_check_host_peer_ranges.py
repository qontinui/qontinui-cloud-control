#!/usr/bin/env python3
"""Self-tests for scripts/check_host_peer_ranges.py.

The grammar cases pin npm's caret semantics and the exit codes. The repo case
runs the checker on THIS repo's package.json against a fixture holding the
versions qontinui-web's lockfile locked at bc80d7824 (lockfileVersion 3), in
the shape the checker reads. With the peers at `^18` / `^14` it is red.

stdlib only. Run from the repo root:

    python3 -m unittest discover -s scripts -p 'test_*.py' -v
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_host_peer_ranges as peers  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parent
HOST_LOCK_AT_AUTHORING = SCRIPTS / "fixtures" / "host-lock-bc80d7824.json"


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = peers.main(argv)
    return code, out.getvalue(), err.getvalue()


class GrammarTests(unittest.TestCase):
    """`parse_range` and `satisfies`."""

    def admits(self, spec: str, version: str) -> bool:
        return peers.satisfies(version, peers.parse_range(spec))

    def test_caret_major(self) -> None:
        self.assertTrue(self.admits("^19", "19.0.0"))
        self.assertTrue(self.admits("^19", "19.1.5"))
        self.assertFalse(self.admits("^19", "18.3.1"))
        self.assertFalse(self.admits("^19", "20.0.0"))

    def test_caret_minor_and_patch(self) -> None:
        self.assertTrue(self.admits("^15.5", "15.5.19"))
        self.assertFalse(self.admits("^15.5", "15.4.9"))
        self.assertTrue(self.admits("^15.5.19", "15.5.19"))
        self.assertFalse(self.admits("^15.5.20", "15.5.19"))
        self.assertTrue(self.admits("^15.5.20", "15.9.0"))
        self.assertFalse(self.admits("^15.5.20", "16.0.0"))

    def test_caret_below_1_stays_inside_its_leftmost_written_component(self) -> None:
        self.assertTrue(self.admits("^0.3", "0.3.9"))
        self.assertFalse(self.admits("^0.3", "0.4.0"))
        self.assertTrue(self.admits("^0.0.3", "0.0.3"))
        self.assertFalse(self.admits("^0.0.3", "0.0.4"))
        self.assertTrue(self.admits("^0.0", "0.0.9"))
        self.assertFalse(self.admits("^0.0", "0.1.0"))
        self.assertTrue(self.admits("^0", "0.9.9"))
        self.assertFalse(self.admits("^0", "1.0.0"))

    def test_alternatives(self) -> None:
        self.assertTrue(self.admits("^15 || ^16", "15.5.19"))
        self.assertTrue(self.admits("^15 || ^16", "16.0.3"))
        self.assertTrue(self.admits("^15||^16", "16.0.3"))
        self.assertFalse(self.admits("^15 || ^16", "14.2.35"))
        self.assertFalse(self.admits("^15 || ^16", "17.0.0"))

    def test_host_versions_npm_would_not_admit(self) -> None:
        self.assertFalse(self.admits("^16", "16.0.0-canary.1"))
        self.assertTrue(self.admits("^16", "16.0.1+build.5"))
        self.assertFalse(self.admits("^16", "16.0"))
        self.assertFalse(self.admits("^16", "file:../next"))

    def test_any_other_range_form_is_refused(self) -> None:
        for spec in (
            ">=18",
            "~19",
            "19",
            "19.x",
            "^19.x",
            "*",
            "latest",
            "",
            "^19 ||",
            "^19 - ^20",
            "^19 ^20",
            "^01",
        ):
            with self.subTest(spec=spec), self.assertRaises(peers.RangeError):
                peers.parse_range(spec)


class ExitCodeTests(unittest.TestCase):
    """`main`: 0 satisfied, 1 unsatisfied, 2 cannot evaluate."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, name: str, data: object) -> Path:
        path = self.root / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def check(
        self, ranges: dict[str, str], lock: Path = HOST_LOCK_AT_AUTHORING
    ) -> tuple[int, str, str]:
        package = self.write("package.json", {"peerDependencies": ranges})
        return run(["--package-json", str(package), "--host-lock", str(lock)])

    def test_every_peer_satisfied_exits_0_and_prints_each(self) -> None:
        code, out, _ = self.check({"next": "^15", "react": "^19"})
        self.assertEqual(code, 0)
        self.assertIn("ok   next: host 15.5.19 satisfies ^15", out)
        self.assertIn("ok   react: host 19.1.5 satisfies ^19", out)

    def test_unsatisfied_peer_exits_1_naming_peer_version_and_range(self) -> None:
        code, _, err = self.check({"next": "^14", "react": "^19"})
        self.assertEqual(code, 1)
        self.assertIn("next: host 15.5.19 does not satisfy ^14", err)
        self.assertNotIn("react", err)

    def test_peer_the_host_does_not_lock_exits_1(self) -> None:
        code, _, err = self.check({"vue": "^3"})
        self.assertEqual(code, 1)
        self.assertIn("vue: the host lock has no version for it", err)

    def test_unsupported_range_exits_2_naming_it(self) -> None:
        code, _, err = self.check({"next": ">=15", "react": "^19"})
        self.assertEqual(code, 2)
        self.assertIn("'>=15'", err)

    def test_no_peers_is_not_a_pass(self) -> None:
        self.assertEqual(self.check({})[0], 2)

    def test_lock_without_a_packages_map_is_not_a_pass(self) -> None:
        lock = self.write("lock.json", {"lockfileVersion": 1, "dependencies": {}})
        self.assertEqual(self.check({"next": "^15"}, lock)[0], 2)

    def test_unreadable_lock_is_not_a_pass(self) -> None:
        self.assertEqual(self.check({"next": "^15"}, self.root / "absent.json")[0], 2)

    def test_narrowing_next_to_16_fails_against_the_authoring_host(self) -> None:
        code, _, err = self.check({"react": "^19", "react-dom": "^19", "next": "^16"})
        self.assertEqual(code, 1)
        self.assertIn("next: host 15.5.19 does not satisfy ^16", err)


class RepoPackageTests(unittest.TestCase):
    """This repo's own package.json against the host at authoring."""

    def test_repo_package_admits_host_at_authoring(self) -> None:
        code, out, err = run(
            [
                "--package-json",
                str(REPO / "package.json"),
                "--host-lock",
                str(HOST_LOCK_AT_AUTHORING),
            ]
        )
        self.assertEqual(code, 0, msg=out + err)
        for name in ("next", "react", "react-dom"):
            self.assertIn(f"ok   {name}: host ", out)


if __name__ == "__main__":
    unittest.main()
