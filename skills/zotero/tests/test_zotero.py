"""Offline unit tests for ``scripts/zotero.py``.

Nothing here touches the network, the Zotero app, a real ``prefs.js`` or the
real credential store: every HTTP call is routed through an in-process fake,
every subprocess call is intercepted, the clock is simulated, and every file
lives in a temporary directory. Run from anywhere with::

    python3 -B -m unittest discover -s skills/zotero/tests -p "test_*.py"
"""

import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib import parse as urlparse

# Loading the script must never leave a __pycache__ beside it.
sys.dont_write_bytecode = True

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "zotero.py"
_spec = importlib.util.spec_from_file_location("zotero_cli_under_test", SCRIPT)
zotero = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(zotero)


# ---------------------------------------------------------------------------
# Fakes: clock, subprocess recorder, HTTP server
# ---------------------------------------------------------------------------

class FakeClock:
    """Replaces the ``time`` module inside the script: sleep advances time."""

    def __init__(self):
        self.now = 1_700_000_000.0

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def strftime(self, fmt, value=None):
        return time.strftime(fmt, time.gmtime(self.now if value is None else value))


class FakeCompleted:
    def __init__(self, returncode=0, stdout=b""):
        self.returncode = returncode
        self.stdout = stdout


class SubprocessRecorder:
    """Stands in for ``subprocess.run``; answers from a command table."""

    def __init__(self, answers=None, default=None):
        self.answers = {tuple(cmd): outcome for cmd, outcome in (answers or {}).items()}
        self.default = default if default is not None else FakeCompleted(1)
        self.commands = []

    def __call__(self, command, **_kwargs):
        command = list(command)
        self.commands.append(command)
        outcome = self.answers.get(tuple(command), self.default)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def matching(self, *words):
        return [cmd for cmd in self.commands if all(word in cmd for word in words)]


class FakeServer:
    """Scripted ``http_request``: routes ``(method, path)`` -> HttpResult."""

    def __init__(self):
        self.routes = {}
        self.calls = []
        self.default = zotero.HttpResult(
            404, b'{"error": "not found"}', {"Content-Type": "application/json"}, None)

    def add(self, method, path, status=200, body=b"", headers=None, error=None):
        self.routes[(method.upper(), path)] = zotero.HttpResult(
            status, body if isinstance(body, bytes) else body.encode("utf-8"),
            dict(headers or {}), error)

    def add_json(self, method, path, payload, status=200, headers=None):
        merged = {"Content-Type": "application/json"}
        merged.update(headers or {})
        self.add(method, path, status=status, body=json.dumps(payload), headers=merged)

    def add_query(self, method, path, params, payload, *args, **kwargs):
        """Route ``path?urlencode(params)``; a str *payload* is a raw text body."""
        url = "%s?%s" % (path, urlparse.urlencode(params))
        if isinstance(payload, str):
            self.add(method, url, body=payload, headers={"Content-Type": "text/plain"})
        else:
            self.add_json(method, url, payload, *args, **kwargs)

    def __call__(self, method, path, **kwargs):
        self.calls.append((method.upper(), path, kwargs.get("json_body")))
        return self.routes.get((method.upper(), path), self.default)

    def calls_for(self, method):
        return [(path, body) for m, path, body in self.calls if m == method.upper()]

    def paths(self, method):
        return [path for path, _ in self.calls_for(method)]


def bibtex_page(first_key, count):
    lines = []
    for index in range(first_key, first_key + count):
        lines.append("@article{key%d,\n  title = {Title %d},\n}" % (index, index))
    return "\n\n".join(lines) + "\n"


def item_json(key, title, extra="", version=1, tags=None, collections=None):
    return {"key": key, "version": version,
            "data": {"key": key, "version": version, "itemType": "journalArticle",
                     "title": title, "creators": [], "extra": extra,
                     "tags": tags or [], "collections": collections or []}}


# ---------------------------------------------------------------------------
# Shared fixture
# ---------------------------------------------------------------------------

class ZoteroTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="zotero-skill-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # Credential store lives inside the temp dir, never the real one.
        auth_env = {zotero.AUTH_FILE_ENV: str(self.tmp / "auth" / "auth.json")}
        self.patch_dict(os.environ, auth_env)
        # No network: every request goes to the scripted server.
        self.server = FakeServer()
        self.patch_object(zotero, "http_request", self.server)
        # No waiting: a simulated clock.
        self.clock = FakeClock()
        self.patch_object(zotero, "time", self.clock)
        # No real profile discovery and no real processes unless a test opts in.
        self.patch_object(zotero, "locate_zotero_profile", return_value=(None, None))
        self.forbid_subprocess()

    def patch_object(self, target, attribute, *args, **kwargs):
        patcher = mock.patch.object(target, attribute, *args, **kwargs)
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def patch_dict(self, mapping, values):
        patcher = mock.patch.dict(mapping, values)
        patcher.start()
        self.addCleanup(patcher.stop)

    def forbid_subprocess(self):
        self.patch_object(zotero.subprocess, "run",
                          side_effect=AssertionError("subprocess.run reached the real OS"))
        self.patch_object(zotero.subprocess, "Popen",
                          side_effect=AssertionError("subprocess.Popen reached the real OS"))

    def use_subprocess(self, recorder):
        self.patch_object(zotero.subprocess, "run", recorder)
        self.patch_object(zotero.subprocess, "Popen",
                          side_effect=AssertionError("unexpected Popen"))

    def on_platform(self, name):
        self.patch_object(zotero.platform, "system", return_value=name)

    def authorize(self):
        return zotero.save_auth_credentials(
            {"schema": 1, "server_id": "srv-1", "api_key": "k" * 32,
             "app_name": "zotero-skill"})

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = zotero.main(argv)
        return code, out.getvalue(), err.getvalue()

    @staticmethod
    def json_payload(stdout):
        return json.loads(stdout)

    @staticmethod
    def json_error(stderr):
        lines = [line for line in stderr.splitlines() if line.startswith("{")]
        assert lines, "no JSON error line on stderr: %r" % stderr
        return json.loads(lines[-1])

    @staticmethod
    def leftovers(directory):
        return sorted(p.name for p in Path(directory).iterdir() if p.name.endswith(".tmp"))


# ---------------------------------------------------------------------------
# prefs.js editing
# ---------------------------------------------------------------------------

class WriteLocalApiPrefTests(ZoteroTestCase):
    def setUp(self):
        super().setUp()
        self.prefs = self.tmp / "prefs.js"

    def test_add_appends_line_and_backs_up_original(self):
        self.prefs.write_text('user_pref("other", 1);\n', encoding="utf-8")
        backup = zotero.write_local_api_pref(self.prefs, True)
        text = self.prefs.read_text(encoding="utf-8")
        self.assertIn('user_pref("other", 1);', text)
        self.assertIn('user_pref("%s", true);' % zotero.LOCAL_API_PREF, text)
        self.assertEqual(backup.read_text(encoding="utf-8"), 'user_pref("other", 1);\n')
        self.assertTrue(backup.name.startswith("prefs.js.bak."))
        self.assertEqual(self.leftovers(self.tmp), [])

    def test_update_replaces_in_place_keeping_other_lines(self):
        original = ('user_pref("a", 1);\n'
                    'user_pref("%s", true);\n'
                    'user_pref("b", 2);\n') % zotero.LOCAL_API_PREF
        self.prefs.write_text(original, encoding="utf-8")
        zotero.write_local_api_pref(self.prefs, False)
        text = self.prefs.read_text(encoding="utf-8")
        self.assertEqual(text.count(zotero.LOCAL_API_PREF), 1)
        self.assertIn('user_pref("%s", false);' % zotero.LOCAL_API_PREF, text)
        self.assertEqual(zotero.read_local_api_pref(self.prefs), False)
        self.assertEqual(text.splitlines()[0], 'user_pref("a", 1);')
        self.assertEqual(text.splitlines()[-1], 'user_pref("b", 2);')

    def test_missing_final_newline_is_added_before_the_pref_line(self):
        self.prefs.write_text('user_pref("other", 1);', encoding="utf-8")
        zotero.write_local_api_pref(self.prefs, True)
        lines = self.prefs.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[-1], 'user_pref("%s", true);' % zotero.LOCAL_API_PREF)

    def test_keeps_file_mode_and_uses_a_unique_temp_file(self):
        self.prefs.write_text('user_pref("x", 1);\n', encoding="utf-8")
        os.chmod(self.prefs, 0o600)
        seen = {}
        real_replace = os.replace

        def spying_replace(src, dst):
            seen["src"] = Path(src).name
            seen["src_mode"] = stat_mode(src)
            return real_replace(src, dst)

        self.patch_object(zotero.os, "replace", spying_replace)
        zotero.write_local_api_pref(self.prefs, True)
        self.assertTrue(seen["src"].startswith("prefs.js.") and seen["src"].endswith(".tmp"))
        self.assertEqual(seen["src_mode"], 0o600)       # fixed before the swap
        self.assertEqual(stat_mode(self.prefs), 0o600)  # original mode kept
        self.assertEqual(self.leftovers(self.tmp), [])

    def test_failed_replace_keeps_original_and_removes_temp(self):
        self.prefs.write_text('user_pref("x", 1);\n', encoding="utf-8")
        self.patch_object(zotero.os, "replace", side_effect=OSError("disk full"))
        with self.assertRaises(OSError):
            zotero.write_local_api_pref(self.prefs, True)
        self.assertEqual(self.prefs.read_text(encoding="utf-8"), 'user_pref("x", 1);\n')
        self.assertEqual(self.leftovers(self.tmp), [])


def stat_mode(path):
    return os.stat(path).st_mode & 0o777


# ---------------------------------------------------------------------------
# enable / disable ordering
# ---------------------------------------------------------------------------

class SetLocalApiPrefTests(ZoteroTestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.tmp / "profile"
        self.profile.mkdir()
        self.prefs = self.profile / "prefs.js"
        self.prefs.write_text('user_pref("other", 1);\n', encoding="utf-8")
        self.patch_object(zotero, "locate_zotero_profile",
                          return_value=(self.profile, self.prefs))
        self.patch_object(zotero, "gather_status", return_value={"stub": True})
        self.events = []
        self.real_write = zotero.write_local_api_pref
        self.quit = self.patch_object(zotero, "_quit_zotero",
                                      side_effect=lambda: self.events.append("quit") or True)
        self.down = self.patch_object(
            zotero, "_wait_until_api_down",
            side_effect=lambda *a, **k: self.events.append("wait_down") or True)
        self.launch = self.patch_object(zotero, "_launch_zotero",
                                        side_effect=lambda: self.events.append("launch") or True)
        self.ready = self.patch_object(
            zotero, "wait_until_api_ready",
            side_effect=lambda: self.events.append("wait_ready") or True)
        self.restart = self.patch_object(
            zotero, "restart_zotero",
            side_effect=lambda wait_for_api: self.events.append("restart") or {
                "restarted": True, "quit": True, "shutdown": True,
                "launched": True, "api_ready": wait_for_api})
        self.write = self.patch_object(
            zotero, "write_local_api_pref",
            side_effect=lambda path, enabled: self.events.append("write")
            or self.real_write(path, enabled))

    def run_enable(self, restart, enabled=True):
        args = SimpleNamespace(restart=restart)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            (zotero.cmd_enable if enabled else zotero.cmd_disable)(args)
        return json.loads(out.getvalue())

    def test_change_with_restart_quits_waits_writes_launches_then_waits_api(self):
        payload = self.run_enable(restart=True)
        self.assertEqual(self.events, ["quit", "wait_down", "write", "launch", "wait_ready"])
        self.assertTrue(payload["changed"])
        self.assertTrue(payload["restarted"])
        self.assertIs(payload["api_ready"], True)
        self.assertIsNotNone(payload["backup"])
        self.assertIsNone(payload["previous"])
        self.assertEqual(zotero.read_local_api_pref(self.prefs), True)

    def test_change_without_restart_only_writes(self):
        payload = self.run_enable(restart=False)
        self.assertEqual(self.events, ["write"])
        self.assertFalse(payload["restarted"])
        self.assertIsNone(payload["api_ready"])
        self.assertFalse(payload["restart_requested"])

    def test_already_enabled_is_a_no_op_without_backup(self):
        self.real_write(self.prefs, True)
        before = sorted(p.name for p in self.profile.iterdir())
        payload = self.run_enable(restart=False)
        self.assertEqual(self.events, [])
        self.assertFalse(payload["changed"])
        self.assertIsNone(payload["backup"])
        self.assertIs(payload["previous"], True)
        self.assertEqual(sorted(p.name for p in self.profile.iterdir()), before)

    def test_already_enabled_with_restart_restarts_but_does_not_rewrite(self):
        self.real_write(self.prefs, True)
        payload = self.run_enable(restart=True)
        self.assertEqual(self.events, ["restart"])
        self.assertFalse(payload["changed"])
        self.assertIsNone(payload["backup"])
        self.assertTrue(payload["restarted"])
        self.assertIs(payload["api_ready"], True)

    def test_restarted_is_false_when_api_never_becomes_ready(self):
        self.ready.side_effect = lambda: self.events.append("wait_ready") or False
        payload = self.run_enable(restart=True)
        self.assertEqual(self.events, ["quit", "wait_down", "write", "launch", "wait_ready"])
        self.assertFalse(payload["restarted"])
        self.assertIs(payload["api_ready"], False)
        self.assertEqual(zotero.read_local_api_pref(self.prefs), True)  # edit still made

    def test_refuses_to_edit_when_shutdown_was_not_observed(self):
        self.down.side_effect = lambda *a, **k: self.events.append("wait_down") or False
        with self.assertRaises(SystemExit) as caught:
            self.run_enable(restart=True)
        self.assertIn("did not shut down", str(caught.exception))
        self.assertEqual(self.events, ["quit", "wait_down"])
        self.assertEqual(self.prefs.read_text(encoding="utf-8"), 'user_pref("other", 1);\n')
        self.assertEqual([p.name for p in self.profile.iterdir()], ["prefs.js"])

    def test_disable_with_restart_skips_the_api_wait(self):
        self.real_write(self.prefs, True)
        payload = self.run_enable(restart=True, enabled=False)
        self.assertEqual(self.events, ["quit", "wait_down", "write", "launch"])
        self.assertTrue(payload["restarted"])
        self.assertIsNone(payload["api_ready"])
        self.assertEqual(zotero.read_local_api_pref(self.prefs), False)

    def test_launch_failure_reports_restarted_false(self):
        self.launch.side_effect = lambda: self.events.append("launch") or False
        payload = self.run_enable(restart=True)
        self.assertFalse(payload["restarted"])
        self.assertIs(payload["api_ready"], False)
        self.assertNotIn("wait_ready", self.events)


# ---------------------------------------------------------------------------
# Process control
# ---------------------------------------------------------------------------

class ProcessControlTests(ZoteroTestCase):
    def test_run_capture_is_true_only_for_exit_status_zero(self):
        recorder = SubprocessRecorder({("echo",): FakeCompleted(0), ("false",): FakeCompleted(3)})
        self.use_subprocess(recorder)
        self.assertTrue(zotero._run_capture(["echo"], 1.0))
        self.assertFalse(zotero._run_capture(["false"], 1.0))
        self.use_subprocess(SubprocessRecorder(default=OSError("no such binary")))
        self.assertFalse(zotero._run_capture(["missing"], 1.0))

    def test_linux_quit_uses_exact_process_names_only(self):
        self.on_platform("Linux")
        self.patch_object(zotero, "_zotero_running", return_value=True)
        recorder = SubprocessRecorder(default=FakeCompleted(0))
        self.use_subprocess(recorder)
        self.assertTrue(zotero._quit_zotero())
        kills = recorder.matching("pkill")
        self.assertEqual(kills[0], ["pkill", "-x", "zotero"])
        for command in recorder.commands:
            self.assertNotIn("-f", command)
            self.assertIn("-x", command)

    def test_linux_quit_tries_the_alternate_binary_name(self):
        self.on_platform("Linux")
        self.patch_object(zotero, "_zotero_running", return_value=True)
        recorder = SubprocessRecorder({
            ("pkill", "-x", "zotero"): FakeCompleted(1),      # no such process
            ("pkill", "-x", "zotero-bin"): FakeCompleted(0),  # signalled
        })
        self.use_subprocess(recorder)
        self.assertTrue(zotero._quit_zotero())
        self.assertEqual(recorder.commands, [["pkill", "-x", "zotero"],
                                             ["pkill", "-x", "zotero-bin"]])

    def test_linux_quit_with_no_process_is_not_a_failure_and_signals_nothing(self):
        self.on_platform("Linux")
        self.patch_object(zotero, "_zotero_running", return_value=False)
        recorder = SubprocessRecorder()
        self.use_subprocess(recorder)
        self.assertTrue(zotero._quit_zotero())
        self.assertEqual(recorder.commands, [])

    def test_linux_running_probe_uses_exact_pgrep(self):
        self.on_platform("Linux")
        recorder = SubprocessRecorder({
            ("pgrep", "-x", "zotero"): FakeCompleted(1),
            ("pgrep", "-x", "zotero-bin"): FakeCompleted(0),
        })
        self.use_subprocess(recorder)
        self.assertIs(zotero._zotero_running(), True)
        self.assertEqual(recorder.commands, [["pgrep", "-x", "zotero"],
                                             ["pgrep", "-x", "zotero-bin"]])
        for command in recorder.commands:
            self.assertNotIn("-f", command)
        recorder.answers[("pgrep", "-x", "zotero-bin")] = FakeCompleted(1)
        recorder.commands.clear()
        self.assertIs(zotero._zotero_running(), False)

    def test_macos_quit_is_skipped_when_zotero_is_not_running(self):
        # AppleScript's `tell application "Zotero" to quit` would *launch*
        # Zotero; the pgrep pre-check must prevent that.
        self.on_platform("Darwin")
        recorder = SubprocessRecorder({("pgrep", "-x", zotero.ZOTERO_MACOS_PATTERN):
                                       FakeCompleted(1)})
        self.use_subprocess(recorder)
        self.assertIs(zotero._is_zotero_running_macos(), False)
        self.assertTrue(zotero._quit_zotero())
        self.assertEqual(recorder.matching("osascript"), [])
        self.assertEqual(recorder.commands[0][:2], ["pgrep", "-x"])
        self.assertEqual(zotero.ZOTERO_MACOS_PATTERN, "[Zz]otero")

    def test_macos_quit_is_issued_when_zotero_runs(self):
        self.on_platform("Darwin")
        recorder = SubprocessRecorder(default=FakeCompleted(0))
        self.use_subprocess(recorder)
        self.assertTrue(zotero._quit_zotero())
        scripts = recorder.matching("osascript")
        self.assertEqual(len(scripts), 1)
        self.assertIn('tell application "Zotero" to quit', scripts[0])

    def test_macos_quit_false_when_osascript_fails(self):
        self.on_platform("Darwin")
        recorder = SubprocessRecorder({
            ("pgrep", "-x", zotero.ZOTERO_MACOS_PATTERN): FakeCompleted(0),
            ("osascript", "-e", 'tell application "Zotero" to quit'): FakeCompleted(1),
        })
        self.use_subprocess(recorder)
        self.assertFalse(zotero._quit_zotero())

    def test_macos_unknown_process_state_still_attempts_the_quit(self):
        self.on_platform("Darwin")
        recorder = SubprocessRecorder(default=FakeCompleted(0))
        recorder.answers[("pgrep", "-x", zotero.ZOTERO_MACOS_PATTERN)] = OSError("no pgrep")
        self.use_subprocess(recorder)
        self.assertIsNone(zotero._is_zotero_running_macos())
        self.assertTrue(zotero._quit_zotero())
        self.assertEqual(len(recorder.matching("osascript")), 1)

    def test_windows_probe_reads_tasklist_output(self):
        self.on_platform("Windows")
        recorder = SubprocessRecorder(default=FakeCompleted(0, b'"zotero.exe" "1234 Console'))
        self.use_subprocess(recorder)
        self.assertIs(zotero._zotero_running(), True)
        recorder.default = FakeCompleted(0, b"INFO: No tasks are running")
        recorder.commands.clear()
        self.assertIs(zotero._zotero_running(), False)

    def test_wait_until_api_down_needs_api_down_and_process_gone(self):
        running = self.patch_object(zotero, "_zotero_running", return_value=True)
        self.server.add_json("GET", "/api/", {}, status=404)   # API already off ...
        self.assertFalse(zotero._wait_until_api_down(timeout=2.0))  # ... but process alive
        running.return_value = False
        self.assertTrue(zotero._wait_until_api_down(timeout=2.0))

    def test_wait_until_api_down_waits_for_the_process_to_exit(self):
        states = iter([True, True, False, False])
        self.patch_object(zotero, "_zotero_running", side_effect=lambda: next(states))
        self.server.add_json("GET", "/api/", {}, status=404)
        started = self.clock.now
        self.assertTrue(zotero._wait_until_api_down(timeout=8.0))
        self.assertEqual(self.clock.now - started, zotero.POLL_INTERVAL * 2)

    def test_wait_until_api_down_times_out_while_the_api_answers(self):
        self.patch_object(zotero, "_zotero_running", return_value=None)
        self.server.add_json("GET", "/api/", {"version": "10.0.1"}, status=200)
        self.assertFalse(zotero._wait_until_api_down(timeout=1.0))

    def test_wait_until_api_down_without_process_probe_honours_the_grace_period(self):
        self.patch_object(zotero, "_zotero_running", return_value=None)
        self.server.add_json("GET", "/api/", {}, status=404)
        started = self.clock.now
        self.assertTrue(zotero._wait_until_api_down(timeout=8.0))
        self.assertGreaterEqual(self.clock.now - started, zotero.SHUTDOWN_GRACE)

    def test_restart_zotero_reports_every_step_and_keeps_the_api_result(self):
        calls = []
        self.patch_object(zotero, "_quit_zotero", side_effect=lambda: calls.append("quit") or True)
        self.patch_object(zotero, "_wait_until_api_down",
                          side_effect=lambda: calls.append("down") or True)
        self.patch_object(zotero, "_launch_zotero", side_effect=lambda: calls.append("launch") or True)
        self.patch_object(zotero, "wait_until_api_ready",
                          side_effect=lambda: calls.append("ready") or False)
        outcome = zotero.restart_zotero(wait_for_api=True)
        self.assertEqual(calls, ["quit", "down", "launch", "ready"])
        self.assertEqual(outcome, {"restarted": False, "quit": True, "shutdown": True,
                                   "launched": True, "api_ready": False})

    def test_restart_zotero_without_api_wait_reports_none(self):
        for name in ("_quit_zotero", "_wait_until_api_down", "_launch_zotero"):
            self.patch_object(zotero, name, return_value=True)
        ready = self.patch_object(zotero, "wait_until_api_ready", return_value=True)
        outcome = zotero.restart_zotero(wait_for_api=False)
        self.assertEqual(outcome, {"restarted": True, "quit": True, "shutdown": True,
                                   "launched": True, "api_ready": None})
        ready.assert_not_called()

    def test_restart_zotero_launch_failure_does_not_poll_the_api(self):
        self.patch_object(zotero, "_quit_zotero", return_value=True)
        self.patch_object(zotero, "_wait_until_api_down", return_value=True)
        self.patch_object(zotero, "_launch_zotero", return_value=False)
        ready = self.patch_object(zotero, "wait_until_api_ready", return_value=True)
        outcome = zotero.restart_zotero(wait_for_api=True)
        self.assertEqual(outcome["restarted"], False)
        self.assertIs(outcome["api_ready"], False)
        ready.assert_not_called()

    def test_cmd_restart_exits_non_zero_when_the_api_stays_down(self):
        for name in ("_quit_zotero", "_wait_until_api_down", "_launch_zotero"):
            self.patch_object(zotero, name, return_value=True)
        self.patch_object(zotero, "wait_until_api_ready", return_value=False)
        code, out, err = self.run_main(["restart", "--json"])
        self.assertEqual(code, 1)
        self.assertIs(self.json_payload(out)["api_ready"], False)
        self.assertEqual(self.json_error(err)["error"]["type"], "command_failed")


# ---------------------------------------------------------------------------
# main(): uniform --json contract
# ---------------------------------------------------------------------------

class MainJsonContractTests(ZoteroTestCase):
    def test_every_subcommand_accepts_the_json_flag(self):
        parser = zotero.build_parser()
        subparsers = next(action for action in parser._actions
                          if isinstance(action, argparse._SubParsersAction))
        self.assertEqual(len(subparsers.choices), 35)
        for name, sub in subparsers.choices.items():
            with self.subTest(command=name):
                self.assertIn("--json", sub._option_string_actions)

    def test_usage_error_is_one_json_object_on_stderr(self):
        code, out, err = self.run_main(["no-such-command", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        error = self.json_error(err)["error"]
        self.assertEqual(error["type"], "usage_error")
        self.assertIn("invalid choice", error["message"])
        self.assertNotIn("usage:", err)

    def test_usage_error_detail_names_the_missing_argument(self):
        code, _, err = self.run_main(["item-update", "--item", "KEY1", "--json"])
        self.assertEqual(code, 2)
        self.assertIn("--fields", self.json_error(err)["error"]["message"])

    def test_usage_error_without_json_keeps_argparse_prose(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            zotero.main(["no-such-command"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("usage:", err.getvalue())
        self.assertIn("error:", err.getvalue())

    def test_help_exits_zero_even_with_json(self):
        code, out, err = self.run_main(["cite", "--help", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("--marker", out)
        self.assertEqual(err, "")

    def test_write_command_accepts_json_and_keeps_the_planned_change_on_refusal(self):
        self.authorize()
        code, out, err = self.run_main(
            ["item-create", "--fields", '{"itemType": "journalArticle", "title": "T"}',
             "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Planned change:", err)
        self.assertIn("create 1 item", err)
        error = self.json_error(err)["error"]
        self.assertEqual(error["type"], "command_failed")
        self.assertIn("Refusing to create an item", error["message"])
        self.assertEqual(self.server.paths("POST"), [])  # nothing was written

    def test_write_command_with_json_emits_payload_on_stdout_and_notes_on_stderr(self):
        self.authorize()
        self.server.add_json("POST", zotero.USER_ITEMS,
                             {"successful": {"0": item_json("NEWKEY01", "T")}, "failed": {}})
        code, out, err = self.run_main(
            ["item-create", "--fields", '{"itemType": "journalArticle", "title": "T"}',
             "--yes", "--json"])
        self.assertEqual(code, 0)
        payload = self.json_payload(out)
        self.assertTrue(payload["created"])
        self.assertEqual(payload["key"], "NEWKEY01")
        self.assertIn("Planned change:", err)
        self.assertEqual([line for line in err.splitlines() if line.startswith("{")], [])

    def test_string_system_exit_message_is_preserved_in_the_error(self):
        code, out, err = self.run_main(["enable", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        error = self.json_error(err)["error"]
        self.assertEqual(error["type"], "command_failed")
        self.assertIn("Could not locate a Zotero prefs.js", error["message"])

    def test_partial_result_keeps_warnings_printed_before_the_failure(self):
        html = "<html><head><title>Some Page</title></head><body></body></html>"
        self.server.add_json("POST", "/connector/getSelectedCollection",
                             {"id": "L1", "name": "My Library"})
        self.server.add_query("GET", zotero.USER_ITEMS_TOP,
                              {"q": "Some Page", "sort": "dateAdded", "direction": "asc",
                               "limit": 100, "start": 0}, [], headers={"Total-Results": "0"})
        self.server.add_json("POST", "/connector/detect", [])          # -> [warning]
        self.server.add_json("POST", "/connector/saveItems", {"error": "boom"}, status=500)
        code, out, err = self.run_main(["web-save", "--uri", "https://example.com/p",
                                        "--html", html, "--yes", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(self.json_payload(out)["status"], "unknown")
        self.assertIn("Planned change:", err)
        self.assertIn("[warning] no translator matched", err)
        self.assertEqual(self.json_error(err)["error"]["type"], "partial_result")

    def test_unexpected_exception_is_a_json_command_failed_without_traceback(self):
        self.patch_object(zotero, "gather_status", side_effect=RuntimeError("boom"))
        code, out, err = self.run_main(["status", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        error = self.json_error(err)["error"]
        self.assertEqual(error["type"], "command_failed")
        self.assertEqual(error["message"], "RuntimeError: boom")
        self.assertNotIn("Traceback", err)

    def test_unexpected_exception_without_json_still_propagates(self):
        self.patch_object(zotero, "gather_status", side_effect=RuntimeError("boom"))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(RuntimeError):
                zotero.main(["status"])

    def test_oserror_is_a_json_command_failed(self):
        self.patch_object(zotero, "cmd_status", side_effect=OSError("disk full"))
        code, _, err = self.run_main(["status", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(self.json_error(err)["error"]["message"], "disk full")

    def test_json_error_redacts_credential_patterns(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            zotero._json_error("command_failed",
                               "api_key=s3cr3t-value-xyz failed; cookie: abc123; ok")
        self.assertIn("[redacted]", err.getvalue())
        self.assertNotIn("s3cr3t-value-xyz", err.getvalue())
        self.assertNotIn("abc123", err.getvalue())
        self.assertIn("ok", err.getvalue())


# ---------------------------------------------------------------------------
# Atomic file writes and line endings
# ---------------------------------------------------------------------------

class AtomicWriteTests(ZoteroTestCase):
    def test_write_text_file_replaces_content_and_creates_parents(self):
        target = self.tmp / "a" / "b" / "out.txt"
        zotero.write_text_file(target, "héllo\n")
        self.assertEqual(target.read_text(encoding="utf-8"), "héllo\n")
        self.assertEqual(self.leftovers(target.parent), [])

    def test_failed_replace_keeps_the_old_file_and_no_temp(self):
        target = self.tmp / "out.txt"
        target.write_text("old", encoding="utf-8")
        self.patch_object(zotero.os, "replace", side_effect=OSError("disk full"))
        with self.assertRaises(OSError):
            zotero.write_text_file(target, "new")
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual(self.leftovers(self.tmp), [])

    def test_existing_mode_is_kept_and_new_files_follow_the_umask(self):
        existing = self.tmp / "existing.bib"
        existing.write_text("x", encoding="utf-8")
        os.chmod(existing, 0o640)
        zotero.write_text_file(existing, "y")
        self.assertEqual(stat_mode(existing), 0o640)
        fresh = self.tmp / "fresh.bib"
        zotero.write_text_file(fresh, "y")
        self.assertEqual(stat_mode(fresh), 0o666 & ~zotero._current_umask())

    def test_save_auth_credentials_uses_0600_0700_and_leaves_no_temp(self):
        path = self.authorize()
        self.assertEqual(stat_mode(path), 0o600)
        self.assertEqual(stat_mode(path.parent), 0o700)
        self.assertEqual(self.leftovers(path.parent), [])
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["server_id"], "srv-1")

    def test_save_auth_credentials_failure_keeps_previous_store(self):
        path = self.authorize()
        self.patch_object(zotero.os, "replace", side_effect=OSError("disk full"))
        with self.assertRaises(OSError):
            zotero.save_auth_credentials({"server_id": "other", "api_key": "x" * 32})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["server_id"], "srv-1")
        self.assertEqual(self.leftovers(path.parent), [])


class CiteNewlineTests(ZoteroTestCase):
    def setUp(self):
        super().setUp()
        self.server.add_json("GET", zotero.USER_ITEMS + "/KEY1", item_json("KEY1", "Alpha"))
        self.server.add_query("GET", zotero.USER_ITEMS,
                              {"itemKey": "KEY1", "format": "bibtex", "limit": 100},
                              "@article{smith2020,\n  title = {Alpha},\n}\n")

    def cite(self, draft_text, bib_text, marker=None):
        draft = self.tmp / "draft.md"
        bib = self.tmp / "references.bib"
        draft.write_bytes(draft_text.encode("utf-8"))
        bib.write_bytes(bib_text.encode("utf-8"))
        argv = ["cite", "--item-key", "KEY1", "--markdown", str(draft), "--bib", str(bib),
                "--no-bbt", "--json"]
        if marker is not None:
            argv += ["--marker", marker]
        code, out, err = self.run_main(argv)
        self.assertEqual(code, 0, err)
        return draft.read_bytes().decode("utf-8"), bib.read_bytes().decode("utf-8"), \
            self.json_payload(out)

    def test_crlf_draft_and_bib_keep_crlf(self):
        draft, bib, payload = self.cite(
            "Intro para.\r\n\r\n",
            "@article{other2001,\r\n  title = {Other},\r\n}\r\n\r\n")
        self.assertEqual(draft, "Intro para.\r\n\r\n[@smith2020]\r\n")
        self.assertEqual(bib, "@article{other2001,\r\n  title = {Other},\r\n}\r\n\r\n"
                               "@article{smith2020,\r\n  title = {Alpha},\r\n}\r\n")
        self.assertNotIn("\n", draft.replace("\r\n", ""))   # no bare LF anywhere
        self.assertNotIn("\n", bib.replace("\r\n", ""))
        self.assertTrue(payload["bib_entry_added"])

    def test_lf_draft_and_bib_keep_lf(self):
        draft, bib, _ = self.cite("Intro para.\n", "@article{other2001,\n  title = {Other},\n}\n")
        self.assertNotIn("\r", draft)
        self.assertNotIn("\r", bib)
        self.assertEqual(draft, "Intro para.\n[@smith2020]\n")

    def test_marker_replacement_keeps_surrounding_crlf(self):
        draft, _, _ = self.cite("A\r\n<<HERE>>\r\nB\r\n", "", marker="<<HERE>>")
        self.assertEqual(draft, "A\r\n[@smith2020]\r\nB\r\n")

    def test_draft_without_final_newline_gets_one_in_its_own_style(self):
        draft, _, _ = self.cite("Trailing text", "")
        self.assertEqual(draft, "Trailing text\n[@smith2020]\n")
        draft, _, _ = self.cite("Trailing text\r\n", "")
        self.assertEqual(draft, "Trailing text\r\n[@smith2020]\r\n")


# ---------------------------------------------------------------------------
# bbt-citekeys --pin
# ---------------------------------------------------------------------------

class BbtCitekeyPinTests(ZoteroTestCase):
    def setUp(self):
        super().setUp()
        self.server.add("GET", zotero.BBT_CAYW_PROBE_PATH, body="ready")
        self.server.add_json("POST", zotero.BBT_JSON_RPC_PATH,
                             {"error": {"code": -32603, "message": "azp is null"}})
        self.server.add_query("GET", zotero.USER_ITEMS, {"itemKey": "K1,K2"},
                              [item_json("K1", "Alpha"), item_json("K2", "Beta")])
        self.server.add_query("GET", zotero.USER_ITEMS, {"itemKey": "K1,K2", "format": "csljson"},
                              [{"id": "smith2020", "citation-key": "smith2020", "title": "Alpha"},
                               {"id": "jones2021", "citation-key": "jones2021", "title": "Beta"}])
        self.server.add_query("GET", zotero.USER_ITEMS, {"itemKey": "K1"},
                              [item_json("K1", "Alpha")])
        self.server.add_query("GET", zotero.USER_ITEMS, {"itemKey": "K1", "format": "csljson"},
                              [{"id": "smith2020", "citation-key": "smith2020", "title": "Alpha"}])
        self.server.add_json("GET", zotero.USER_ITEMS + "/K1", item_json("K1", "Alpha"))
        self.server.add_json("GET", zotero.USER_ITEMS + "/K2", item_json("K2", "Beta"))

    def run_pin(self, *extra):
        self.authorize()
        return self.run_main(["bbt-citekeys", "--item", "K1", "--item", "K2", "--pin",
                              "--yes", "--json", *extra])

    def test_partial_failure_reports_pinned_and_failed_and_exits_non_zero(self):
        self.server.add("PATCH", zotero.USER_ITEMS + "/K1", status=204)
        self.server.add_json("PATCH", zotero.USER_ITEMS + "/K2",
                             {"error": "Internal error"}, status=500)
        code, out, err = self.run_pin()
        self.assertEqual(code, 1)
        payload = self.json_payload(out)
        self.assertEqual(payload["pinned"], ["K1"])
        self.assertEqual([entry["item"] for entry in payload["failed"]], ["K2"])
        self.assertIn("500", payload["failed"][0]["error"])
        patch_bodies = [body for _, body in self.server.calls_for("PATCH")]
        self.assertEqual(patch_bodies[0], {"extra": "Citation Key: smith2020"})
        self.assertEqual(patch_bodies[1], {"extra": "Citation Key: jones2021"})
        self.assertTrue(payload["results"][0]["pinned"])
        self.assertFalse(payload["results"][1]["pinned"])
        self.assertEqual(len(self.server.calls_for("PATCH")), 2)  # K1's success kept, K2 attempted
        self.assertIn("[warning] pin failed for K2", err)
        self.assertEqual(self.json_error(err)["error"]["type"], "partial_result")

    def test_all_success_exits_zero(self):
        self.server.add("PATCH", zotero.USER_ITEMS + "/K1", status=204)
        self.server.add("PATCH", zotero.USER_ITEMS + "/K2", status=204)
        code, out, err = self.run_pin()
        self.assertEqual(code, 0)
        payload = self.json_payload(out)
        self.assertEqual(payload["pinned"], ["K1", "K2"])
        self.assertEqual(payload["failed"], [])
        self.assertIn("Planned change:", err)
        self.assertEqual([line for line in err.splitlines() if line.startswith("{")], [])

    def test_refuses_without_yes_before_any_patch(self):
        self.authorize()
        code, out, err = self.run_main(["bbt-citekeys", "--item", "K1", "--item", "K2",
                                        "--pin", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(self.server.paths("PATCH"), [])
        self.assertIn("Planned change:", err)
        self.assertEqual(self.json_error(err)["error"]["type"], "command_failed")

    def test_unreadable_item_is_reported_not_fatal(self):
        self.server.add("PATCH", zotero.USER_ITEMS + "/K1", status=204)
        self.server.routes[("GET", zotero.USER_ITEMS + "/K2")] = zotero.HttpResult(
            404, b'{"error": "not found"}', {}, None)
        code, out, _ = self.run_pin()
        self.assertEqual(code, 1)
        payload = self.json_payload(out)
        self.assertEqual(payload["pinned"], ["K1"])
        self.assertEqual(payload["failed"][0]["item"], "K2")
        self.assertEqual(self.server.paths("PATCH"), [zotero.USER_ITEMS + "/K1"])

    def test_read_only_run_keeps_bbt_export_warning_on_stderr_and_exits_zero(self):
        code, out, err = self.run_main(["bbt-citekeys", "--item", "K1", "--json"])
        self.assertEqual(code, 0)
        payload = self.json_payload(out)
        self.assertEqual(payload["results"][0]["citekey"], "smith2020")
        self.assertEqual(payload["pinned"], [])
        self.assertIn("[warning] BBT item.export error", err)
        self.assertEqual([line for line in err.splitlines() if line.startswith("{")], [])
        self.assertEqual(self.server.paths("PATCH"), [])


# ---------------------------------------------------------------------------
# Web capture helpers
# ---------------------------------------------------------------------------

class WebSaveVerificationTests(ZoteroTestCase):
    def candidates_route(self, items, total=None):
        total = len(items) if total is None else total
        self.server.add_query("GET", zotero.USER_ITEMS_TOP,
                              {"q": "Some Page", "sort": "dateAdded", "direction": "asc",
                               "limit": 100, "start": 0}, items,
                              headers={"Total-Results": str(total)})

    def test_missing_title_cannot_be_verified(self):
        result = zotero._verify_web_save({"title": ""}, before_keys=set())
        self.assertFalse(result["verified"])
        self.assertIn("no title", result["detail"])

    def test_missing_baseline_cannot_prove_a_save(self):
        result = zotero._verify_web_save({"title": "Some Page"}, before_keys=None)
        self.assertFalse(result["verified"])
        self.assertIn("baseline", result["detail"])

    def test_new_key_matching_title_and_tags_verifies(self):
        self.candidates_route([
            item_json("OLD00001", "Some Page"),
            item_json("NEW00001", "Some Page", tags=[{"tag": "to-read"}], collections=["CK1"])])
        item = {"title": "Some Page", "tags": [{"tag": "to-read"}]}
        target = {"id": "C23", "name": "Reading", "collectionKey": "CK1"}
        result = zotero._verify_web_save(item, before_keys={"OLD00001"}, target_info=target)
        self.assertTrue(result["verified"])
        self.assertEqual(result["item_key"], "NEW00001")
        self.assertEqual(result["attempt"], 1)

    def test_pre_existing_same_title_item_is_not_proof(self):
        self.candidates_route([item_json("OLD00001", "Some Page")])
        result = zotero._verify_web_save({"title": "Some Page"}, before_keys={"OLD00001"})
        self.assertFalse(result["verified"])
        self.assertIn("could not be uniquely verified", result["detail"])

    def test_url_mismatch_disqualifies_a_candidate(self):
        self.candidates_route([item_json("NEW00001", "Some Page")])
        result = zotero._verify_web_save({"title": "Some Page", "url": "https://other.example"},
                                         before_keys=set())
        self.assertFalse(result["verified"])

    def test_opaque_target_reports_observed_but_unverified(self):
        self.candidates_route([item_json("NEW00001", "Some Page")])
        target = {"id": "C23", "name": "Reading"}  # no collectionKey exposed
        result = zotero._verify_web_save({"title": "Some Page"}, before_keys=set(),
                                         target_info=target)
        self.assertTrue(result["item_observed"])
        self.assertFalse(result["verified"])

    def test_blank_title_refuses_before_anything_is_saved(self):
        self.server.add_json("POST", "/connector/getSelectedCollection", {"id": "L1"})
        code, out, err = self.run_main(
            ["web-save", "--uri", "https://example.com", "--html", "<html></html>",
             "--items", '{"itemType": "webpage", "title": "  "}', "--yes", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(self.server.paths("POST"), [])
        self.assertIn("no title", self.json_error(err)["error"]["message"])

    def test_candidates_search_for_a_blank_title_is_skipped(self):
        self.assertIsNone(zotero._web_save_candidates(None))
        self.assertIsNone(zotero._web_save_candidates("   "))
        self.assertEqual(self.server.calls, [])


class ConnectorTargetResolutionTests(ZoteroTestCase):
    def payload(self):
        return {"id": "L1", "name": "My Library", "targets": [
            {"id": "L1", "name": "My Library", "targets": [
                {"id": "C23", "name": "Reading", "collectionKey": "CK23"},
                {"id": "C24", "name": "Reading", "collectionKey": "CK24"},
                {"id": "C25", "name": "Papers"},
            ]},
        ]}

    def resolve(self, needle):
        self.server.add_json("POST", "/connector/getSelectedCollection", self.payload())
        return zotero._resolve_connector_target_info(needle)

    def test_unique_target_id_wins(self):
        self.assertEqual(self.resolve("C25")["name"], "Papers")

    def test_collection_key_and_exact_name_resolve_when_unique(self):
        self.assertEqual(self.resolve("CK23")["id"], "C23")
        self.assertEqual(self.resolve("Papers")["id"], "C25")

    def test_ambiguous_name_refuses_with_candidates(self):
        with self.assertRaises(SystemExit) as caught:
            self.resolve("Reading")
        self.assertIn("Ambiguous", str(caught.exception))
        self.assertIn("C23", str(caught.exception))

    def test_unknown_target_refuses_listing_available_ids(self):
        with self.assertRaises(SystemExit) as caught:
            self.resolve("Nope")
        self.assertIn("Could not map", str(caught.exception))
        self.assertIn("C23", str(caught.exception))

    def test_stable_id_takes_precedence_over_a_name(self):
        server_payload = {"id": "L1", "name": "My Library", "targets": [
            {"id": "X1", "name": "Shared"},
            {"id": "Shared", "name": "Other"},
        ]}
        self.server.add_json("POST", "/connector/getSelectedCollection", server_payload)
        self.assertEqual(zotero._resolve_connector_target_info("Shared")["id"], "Shared")


# ---------------------------------------------------------------------------
# CSL JSON -> Zotero item
# ---------------------------------------------------------------------------

class CslMappingTests(ZoteroTestCase):
    def test_identifiers_are_not_reported_as_unmapped_fields(self):
        csl = {"id": "smith2020", "citation-key": "smith2020", "type": "article-journal",
               "title": "A Study", "issued": {"date-parts": [["2020", "3", "5"]]}}
        item, unmapped = zotero.csl_to_zotero_item(csl)
        self.assertEqual(unmapped, [])
        self.assertEqual(item["itemType"], "journalArticle")
        self.assertEqual(item["date"], "2020-03-05")

    def test_literal_and_raw_dates_are_kept_verbatim(self):
        item, unmapped = zotero.csl_to_zotero_item(
            {"type": "book", "title": "Forthcoming Work", "issued": {"literal": "forthcoming"},
             "accessed": {"raw": "2023-01-02"}})
        self.assertEqual(item["date"], "forthcoming")
        self.assertEqual(item["accessDate"], "2023-01-02")
        self.assertEqual(unmapped, [])

    def test_unknown_fields_are_still_reported(self):
        _, unmapped = zotero.csl_to_zotero_item(
            {"id": "x", "type": "report", "title": "R", "number": "7", "genre": "tech report"})
        self.assertEqual(unmapped, ["genre", "number"])

    def test_unknown_type_falls_back_to_document_and_creators_map(self):
        item, _ = zotero.csl_to_zotero_item(
            {"type": "personal_communication_x", "title": "T",
             "author": [{"literal": "World Health Organization"},
                        {"given": "Ada", "family": "Lovelace"}]})
        self.assertEqual(item["itemType"], "document")
        self.assertEqual(item["creators"], [
            {"creatorType": "author", "name": "World Health Organization"},
            {"creatorType": "author", "firstName": "Ada", "lastName": "Lovelace"}])


# ---------------------------------------------------------------------------
# Library BibTeX export pagination
# ---------------------------------------------------------------------------

class ExportLibraryBibtexTests(ZoteroTestCase):
    def page(self, start, count, total=None, path=None):
        headers = {} if total is None else {"Total-Results": str(total)}
        self.server.add("GET", "%s?%s" % (
            path or zotero.USER_ITEMS_TOP, urlparse.urlencode({
                "format": "bibtex", "sort": "title", "direction": "asc",
                "limit": zotero.EXPORT_PAGE_SIZE, "start": start})),
            body=bibtex_page(start, count), headers=headers)

    def starts(self):
        starts = []
        for path in self.server.paths("GET"):
            starts.append(int(urlparse.parse_qs(urlparse.urlparse(path).query)["start"][0]))
        return starts

    def test_total_equal_to_page_size_makes_no_extra_empty_request(self):
        self.page(0, 100, total=100)
        text = zotero.export_library_bibtex(include_children=False)
        self.assertEqual(zotero.count_bibtex_entries(text), 100)
        self.assertEqual(self.starts(), [0])

    def test_exact_multiple_of_page_size_stops_on_the_last_full_page(self):
        self.page(0, 100, total=200)
        self.page(100, 100, total=200)
        zotero.export_library_bibtex(include_children=False)
        self.assertEqual(self.starts(), [0, 100])

    def test_partial_last_page(self):
        self.page(0, 100, total=250)
        self.page(100, 100, total=250)
        self.page(200, 50, total=250)
        text = zotero.export_library_bibtex(include_children=False)
        self.assertEqual(zotero.count_bibtex_entries(text), 250)
        self.assertEqual(self.starts(), [0, 100, 200])

    def test_missing_total_header_stops_on_a_short_page(self):
        self.page(0, 40)
        text = zotero.export_library_bibtex(include_children=False)
        self.assertEqual(zotero.count_bibtex_entries(text), 40)
        self.assertEqual(self.starts(), [0])

    def test_include_children_paginates_the_items_endpoint(self):
        self.page(0, 100, total=250, path=zotero.USER_ITEMS)
        self.page(100, 100, total=250, path=zotero.USER_ITEMS)
        self.page(200, 50, total=250, path=zotero.USER_ITEMS)
        zotero.export_library_bibtex(include_children=True)
        self.assertEqual(self.server.paths("GET"), [
            "%s?%s" % (zotero.USER_ITEMS, urlparse.urlencode({
                "format": "bibtex", "sort": "title", "direction": "asc",
                "limit": zotero.EXPORT_PAGE_SIZE, "start": start}))
            for start in (0, 100, 200)])

    def test_server_error_stops_the_export_with_a_mapped_message(self):
        self.page(0, 100, total=150)
        self.server.add("GET", "%s?%s" % (zotero.USER_ITEMS_TOP, urlparse.urlencode({
            "format": "bibtex", "sort": "title", "direction": "asc",
            "limit": zotero.EXPORT_PAGE_SIZE, "start": 100})), status=503, body="busy")
        with self.assertRaises(SystemExit) as caught:
            zotero.export_library_bibtex(include_children=False)
        self.assertIn("status=503", str(caught.exception))

    def test_missing_total_header_continues_through_full_pages(self):
        self.page(0, 100)
        self.page(100, 100)
        self.page(200, 10)
        zotero.export_library_bibtex(include_children=False)
        self.assertEqual(self.starts(), [0, 100, 200])

    def test_ceiling_exhausted_raises_instead_of_truncating(self):
        self.patch_object(zotero, "EXPORT_PAGE_CEILING", 3)
        for start in (0, 100, 200):
            self.page(start, 100, total=10_000)
        with self.assertRaises(SystemExit) as caught:
            zotero.export_library_bibtex(include_children=False)
        self.assertIn("ceiling", str(caught.exception))
        self.assertIn("truncated", str(caught.exception))
        self.assertEqual(self.starts(), [0, 100, 200])

    def test_ceiling_exactly_reached_at_the_end_is_fine(self):
        self.patch_object(zotero, "EXPORT_PAGE_CEILING", 2)
        self.page(0, 100, total=200)
        self.page(100, 100, total=200)
        self.assertEqual(zotero.count_bibtex_entries(
            zotero.export_library_bibtex(include_children=False)), 200)


if __name__ == "__main__":
    unittest.main()
