"""CLI contract tests: PEP 723 runtime metadata, doctor's dependency report, exit-code mapping and
the dependency-free help path of ``python cli.py``."""

import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts/literature"))
import acquisition as acq  # noqa: E402
import cli  # noqa: E402
import institutional  # noqa: E402

SCRIPTS = Path(__file__).parents[1] / "scripts/literature"
CLI = SCRIPTS / "cli.py"
REQUIREMENTS = SCRIPTS / "requirements.txt"


def pep723_metadata(path):
    """Parse the ``# /// script`` block of a PEP 723 script with the stdlib TOML reader."""
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "#!/usr/bin/env python3", lines[0]
    start = lines.index("# /// script")
    end = lines.index("# ///", start + 1)
    block = []
    for line in lines[start + 1 : end]:
        assert line.startswith("# "), line
        block.append(line[2:])
    return tomllib.loads("\n".join(block))


def requirement_pins(path):
    return sorted(line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#"))


def isolated_home():
    home = tempfile.TemporaryDirectory()
    env = mock.patch.dict(os.environ, {"HOME": home.name})
    env.start()
    os.environ.pop(institutional.PLUGIN_ENV_VAR, None)
    institutional.reset_institution_adapter()
    return home, env


def release_home(home, env):
    institutional.reset_institution_adapter()
    env.stop()
    home.cleanup()


def run_cli(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(list(argv))
    return code, json.loads(out.getvalue())


class Pep723RuntimeTests(unittest.TestCase):
    def test_inline_dependencies_match_requirements_txt(self):
        metadata = pep723_metadata(CLI)
        self.assertEqual(metadata["requires-python"], ">=3.11")
        self.assertEqual(sorted(metadata["dependencies"]), requirement_pins(REQUIREMENTS))

    def test_pins_are_the_approved_pair(self):
        self.assertEqual(requirement_pins(REQUIREMENTS), ["pypdf>=6,<8", "requests>=2.32,<3"])

    def test_metadata_block_sits_directly_under_the_shebang(self):
        lines = CLI.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "#!/usr/bin/env python3")
        self.assertEqual(lines[1], "# /// script")
        self.assertLess(lines.index("# ///"), 10)

    def test_docs_tell_agents_to_run_through_uv(self):
        for doc in ("SKILL.md", "references/schema.md", "references/fulltext.md"):
            with self.subTest(doc=doc):
                text = (SCRIPTS.parents[1] / doc).read_text(encoding="utf-8")
                self.assertIn('lit() { uv run "<SKILL_ROOT>/scripts/literature/cli.py" "$@"; }', text)
                self.assertIn("requirements.txt", text)


class IsolatedHomeTestCase(unittest.TestCase):
    def setUp(self):
        self.home, self.env = isolated_home()

    def tearDown(self):
        release_home(self.home, self.env)


class DoctorTests(IsolatedHomeTestCase):
    def test_doctor_exits_zero_and_probes_dependencies_dynamically(self):
        code, envelope = run_cli("doctor")
        self.assertEqual(code, 0)
        self.assertEqual(envelope["exit_code"], 0)
        self.assertEqual(envelope["errors"], [])
        data = envelope["data"]
        self.assertTrue(data["python"]["supported"])
        self.assertTrue(data["requests"]["available"])
        self.assertTrue(data["pypdf"]["available"])
        self.assertEqual(data["credential_injection"], {"mode": "environment", "optional": True, "secrets_read": False})
        self.assertNotIn("proton_pass", data)
        self.assertEqual(data["institutional_adapter"]["configured"], False)

    def test_missing_pypdf_is_a_dependency_missing_error_naming_the_remedy(self):
        with mock.patch.object(acq, "PdfReader", None):
            code, envelope = run_cli("doctor")
        self.assertEqual(code, 4)
        self.assertEqual(envelope["exit_code"], 4)
        self.assertFalse(envelope["data"]["pypdf"]["available"])
        self.assertTrue(envelope["data"]["requests"]["available"])
        self.assertEqual(len(envelope["errors"]), 1)
        error = envelope["errors"][0]
        self.assertEqual(error["code"], "dependency_missing")
        self.assertIn("pypdf", error["message"])
        self.assertIn("uv run", error["next_action"])
        self.assertIn("requirements.txt", error["next_action"])

    def test_missing_requests_is_detected_with_find_spec_not_assumed(self):
        real = importlib.util.find_spec

        def find_spec(name, *args, **kwargs):
            return None if name == "requests" else real(name, *args, **kwargs)

        with mock.patch.object(cli.importlib.util, "find_spec", side_effect=find_spec):
            code, envelope = run_cli("doctor")
        self.assertEqual(code, 4)
        self.assertFalse(envelope["data"]["requests"]["available"])
        self.assertEqual(envelope["errors"][0]["code"], "dependency_missing")
        self.assertIn("requests", envelope["errors"][0]["message"])

    def test_unsupported_python_is_reported_alongside_other_missing_pieces(self):
        with mock.patch.object(cli.sys, "version_info", (3, 10, 0, "final", 0)), mock.patch.object(acq, "PdfReader", None):
            code, envelope = run_cli("doctor")
        self.assertEqual(code, 4)
        self.assertFalse(envelope["data"]["python"]["supported"])
        messages = [error["message"] for error in envelope["errors"]]
        self.assertEqual(len(messages), 2)
        self.assertTrue(any("Python 3.11" in message for message in messages), messages)
        self.assertTrue(any("pypdf" in message for message in messages), messages)
        self.assertTrue(all(error["code"] == "dependency_missing" for error in envelope["errors"]))


class ExitCodeMappingTests(IsolatedHomeTestCase):
    def test_locked_sqlite_exits_75_as_lock_busy(self):
        for detail in ("database is locked", "database is busy", "Database is LOCKED"):
            with self.subTest(detail=detail), mock.patch.object(cli, "execute", side_effect=sqlite3.OperationalError(detail)):
                code, envelope = run_cli("sources")
            self.assertEqual(code, 75)
            self.assertEqual(envelope["exit_code"], 75)
            self.assertEqual(envelope["errors"][0]["code"], "lock_busy")

    def test_other_sqlite_errors_exit_3_with_redacted_detail(self):
        broken = sqlite3.DatabaseError("file is not a database: /p/literature.sqlite?token=abc")
        with mock.patch.object(cli, "execute", side_effect=broken):
            code, envelope = run_cli("show", "--project", "/p")
        self.assertEqual(code, 3)
        self.assertEqual(envelope["errors"][0]["code"], "database_error")
        self.assertIn("file is not a database", envelope["errors"][0]["message"])
        self.assertNotIn("abc", envelope["errors"][0]["message"])

    def test_unexpected_exception_keeps_type_and_redacted_detail(self):
        failure = RuntimeError("boom at https://x.example/p?token=abc and more")
        with mock.patch.object(cli, "execute", side_effect=failure):
            code, envelope = run_cli("sources")
        self.assertEqual(code, 1)
        self.assertEqual(envelope["command"], "sources")
        self.assertEqual(envelope["errors"][0]["code"], "internal_error")
        self.assertEqual(envelope["errors"][0]["message"], "Operation failed (RuntimeError: boom at https://x.example/p and more)")

    def test_unexpected_exception_detail_is_truncated(self):
        with mock.patch.object(cli, "execute", side_effect=RuntimeError("x" * 5000)):
            _, envelope = run_cli("sources")
        message = envelope["errors"][0]["message"]
        self.assertTrue(message.startswith("Operation failed (RuntimeError: xxx"))
        self.assertLessEqual(len(message), len("Operation failed (RuntimeError: )") + 200)


class HelpDetectionTests(unittest.TestCase):
    def test_help_requested_only_for_option_tokens(self):
        self.assertTrue(cli.help_requested(["--help"]))
        self.assertTrue(cli.help_requested(["-h"]))
        self.assertTrue(cli.help_requested(["search", "-h"]))
        self.assertTrue(cli.help_requested(["--project", "/p", "show", "--help"]))
        self.assertFalse(cli.help_requested([]))
        self.assertFalse(cli.help_requested(["search", "query"]))
        self.assertFalse(cli.help_requested(["search", "--", "-h"]))  # positional after --

    def test_command_name_skips_options_and_their_values(self):
        self.assertEqual(cli.command_name(["doctor"]), "doctor")
        self.assertEqual(cli.command_name(["--project", "/p", "show"]), "show")
        self.assertEqual(cli.command_name(["--project=/p", "files", "--selected"]), "files")
        self.assertEqual(cli.command_name(["search", "-h"]), "search")
        self.assertEqual(cli.command_name(["search", "--", "-h"]), "search")
        self.assertIsNone(cli.command_name([]))
        self.assertIsNone(cli.command_name(["--dry-run"]))
        self.assertIsNone(cli.command_name(["bogus"]))
        self.assertIsNone(cli.command_name(["--", "show"]))


class ScriptEntryPointTests(unittest.TestCase):
    """``python cli.py`` as a subprocess, with site-packages disabled so optional dependencies are absent."""

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.env = {**os.environ, "HOME": self.home.name, "PYTHONDONTWRITEBYTECODE": "1"}
        self.env.pop(institutional.PLUGIN_ENV_VAR, None)
        probe = subprocess.run([sys.executable, "-S", "-c", "import importlib.util, sys; print(importlib.util.find_spec('requests') is None)"],
                               capture_output=True, text=True, env=self.env)
        if probe.stdout.strip() != "True":
            self.skipTest("requests stays importable with -S on this interpreter")

    def tearDown(self):
        self.home.cleanup()

    def run_script(self, *argv):
        return subprocess.run([sys.executable, "-S", "-B", str(CLI), *argv], capture_output=True, text=True, env=self.env, cwd=self.home.name)

    def test_missing_requests_reports_dependency_missing_with_the_subcommand(self):
        result = self.run_script("doctor")
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        envelope = json.loads(result.stdout)
        self.assertEqual(envelope["command"], "doctor")
        self.assertEqual(envelope["exit_code"], 4)
        self.assertEqual(envelope["data"]["requests"], {"available": False})
        self.assertEqual(envelope["errors"][0]["code"], "dependency_missing")
        self.assertIn("requests", envelope["errors"][0]["message"])
        self.assertIn("uv run", envelope["errors"][0]["next_action"])
        for argv, command in ((["--project", "/p", "show"], "show"), (["search", "query"], "search"), (["search", "--", "-h"], "search")):
            with self.subTest(argv=argv):
                envelope = json.loads(self.run_script(*argv).stdout)
                self.assertEqual((envelope["command"], envelope["exit_code"]), (command, 4))

    def test_help_stays_available_without_any_dependency(self):
        for argv in (["--help"], ["-h"], ["search", "-h"]):
            with self.subTest(argv=argv):
                result = self.run_script(*argv)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("usage:", result.stdout)

    def test_subprocess_leaves_no_bytecode_in_the_skill_directory(self):
        self.run_script("--help")
        self.assertEqual(list(SCRIPTS.rglob("__pycache__")), [])


if __name__ == "__main__":
    unittest.main()
