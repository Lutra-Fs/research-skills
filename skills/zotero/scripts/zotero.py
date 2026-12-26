#!/usr/bin/env python3
"""Command-line interface to a local Zotero Desktop library.

This single-file tool speaks to the HTTP services that Zotero Desktop hosts
on 127.0.0.1:23119:

* the local Web API under ``/api`` (``/api/users/0`` is the local user).
  Reads need no API key; writes (Zotero 10+) require a local API key
  obtained once via ``POST /api/local/authorize`` (see ``authorize``) and
  sent with the ``Zotero-Server-ID`` + ``Zotero-API-Key`` header pair,
* the Connector server under ``/connector`` (used to import BibTeX/RIS
  records, ask which library/collection is selected, and capture web pages
  via ``detect``/``saveItems``/``updateSession``), and
* the Better BibTeX JSON-RPC endpoint under ``/better-bibtex/json-rpc``
  (stable citekeys, optional pinning) when that plugin is installed.

Everything is implemented with the Python 3 standard library only; run it
directly with ``python3 zotero.py <command> [...]``.

Exit codes: ``0`` success, ``1`` business/HTTP failure or an unverified
partial write, ``2`` usage error. With ``--json``, failures are one JSON
object on stderr and stdout holds only the command's payload; the prose
lines the command printed first (planned changes, ``[warning]`` notes) are
kept above that JSON line so nothing is silently dropped.
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import http.client
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_BASE_URL = "http://127.0.0.1:23119"
BASE_URL_ENV = "ZOTERO_LOCAL_BASE_URL"

LOCAL_API_PREF = "extensions.zotero.httpServer.localAPI.enabled"

REQUEST_TIMEOUT = 5.0        # ordinary requests
DIAGNOSTIC_TIMEOUT = 2.0     # status probes
POLL_TIMEOUT = 1.0           # single restart-polling request
POLL_ATTEMPTS = 30           # restart polling tries ...
POLL_INTERVAL = 0.5          # ... spaced this far apart
QUIT_TIMEOUT = 5.0           # osascript / taskkill / pkill grace period
API_DOWN_TIMEOUT = 8.0       # wait for Zotero to disappear after a quit
SHUTDOWN_GRACE = 2.0         # settle time when no process probe exists

ERROR_SNIPPET_CHARS = 300    # response-body excerpt used in error messages
PROBE_SNIPPET_CHARS = 160    # response excerpt used in `probe` summaries
PROBE_OBJECT_KEYS = 8        # keys shown when a probe response is an object

EXPORT_PAGE_SIZE = 100       # BibTeX export pagination window
EXPORT_PAGE_CEILING = 500    # hard stop against a server that ignores `start`

IMPORT_SESSION_PREFIX = "zotero-skill-"
WEB_SESSION_PREFIX = "zotero-skill-web-"

AUTHORIZE_PATH = "/api/local/authorize"
AUTH_APP_NAME = "zotero-skill"
AUTH_FILE_ENV = "ZOTERO_SKILL_AUTH_FILE"
DEFAULT_AUTH_FILE = "~/.config/zotero-skill/auth.json"
AUTH_DIR_MODE = 0o700
AUTH_FILE_MODE = 0o600
AUTHORIZE_TIMEOUT = 120.0          # the user must click Allow in the dialog
AUTH_SCOPES = ("local-api-write",)  # what this skill uses the key for

WEB_SAVE_VERIFY_ATTEMPTS = 6       # post-save read-back verification tries
WEB_SAVE_VERIFY_INTERVAL = 0.5     # ... spaced this far apart
WEB_SAVE_CANDIDATE_PAGE_CEILING = 20  # incomplete searches never prove a new save

CONNECTION_HINT = (
    "Zotero Desktop is probably not running, or its local API is disabled. "
    "Start Zotero, check with `status`, and if local_api_enabled_pref is "
    "false run `enable --restart`."
)

USER_ITEMS = "/api/users/0/items"
USER_ITEMS_TOP = "/api/users/0/items/top"
USER_COLLECTIONS = "/api/users/0/collections"
USER_TAGS = "/api/users/0/tags"
USER_GROUPS = "/api/users/0/groups"
USER_SEARCHES = "/api/users/0/searches"

ITEM_KEY_CHUNK = 50           # keys per itemKey= request (API batch cap)
ANNOTATION_ITEM_TYPE = "annotation"

# Process names Zotero runs under. The macOS bundle executable is lowercase
# `zotero` while the app is spelled `Zotero`, and `pgrep -x` is a
# case-sensitive regex, so one pattern covers both spellings. Linux builds
# ship as `zotero` or `zotero-bin`. Only exact names are ever matched: a
# full-command-line pattern kill would also hit this very script
# (`python3 .../zotero.py enable --restart`) and kill it mid-command.
ZOTERO_MACOS_PATTERN = "[Zz]otero"
ZOTERO_LINUX_NAMES = ("zotero", "zotero-bin")
ZOTERO_WINDOWS_IMAGE = "zotero.exe"

# Better BibTeX (plugin). BBT 9 serves everything on the main Zotero port;
# the old standalone port 23319 is gone (connection refused on Zotero 10).
BBT_CAYW_PROBE_PATH = "/better-bibtex/cayw?probe=true"
BBT_JSON_RPC_PATH = "/better-bibtex/json-rpc"
BBT_PROBE_TIMEOUT = 2.0

# How a pinned Better BibTeX citekey is recorded on an item: a line in the
# item's Extra field (this is BBT's own pinning mechanism).
BBT_PIN_LABEL = "Citation Key"

# (label, path) pairs probed by the `probe` command, in report order.
PROBE_ENDPOINTS = (
    ("api-root", "/api/"),
    ("schema", "/api/schema"),
    ("item-types", "/api/itemTypes"),
    ("item-fields", "/api/itemFields"),
    ("creator-fields", "/api/creatorFields"),
    ("collections", USER_COLLECTIONS),
    ("collections-top", USER_COLLECTIONS + "/top"),
    ("items-top", USER_ITEMS_TOP),
    ("tags", USER_TAGS),
    ("searches", USER_SEARCHES),
    ("groups", USER_GROUPS),
    ("fulltext", "/api/users/0/fulltext?since=0"),
    ("connector-ping", "/connector/ping"),
    ("better-bibtex-cayw", BBT_CAYW_PROBE_PATH),
)


# ---------------------------------------------------------------------------
# Output and exit helpers
# ---------------------------------------------------------------------------

def emit_json(payload) -> None:
    """Print *payload* as indented JSON preserving key order."""
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def expand_path(user_path: str) -> Path:
    """Expand ``~`` and resolve *user_path* to an absolute Path."""
    return Path(os.path.abspath(os.path.expanduser(user_path)))


# ---------------------------------------------------------------------------
# Filesystem helpers (atomic writes, line endings)
# ---------------------------------------------------------------------------

def _current_umask() -> int:
    current = os.umask(0)
    os.umask(current)
    return current


def _replace_atomically(path: Path, text: str, *, mode: int = None) -> None:
    """Overwrite *path* with UTF-8 *text* so readers never see a partial file.

    The text lands in a uniquely named temporary file in the same directory
    (``tempfile.mkstemp``, created 0600) and is moved into place with
    ``os.replace``; any failure removes the temporary file and leaves the
    original untouched. *mode* sets the final permission bits — by default an
    existing file keeps its mode and a new file gets the umask-derived default.
    """
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True)
    handle_fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                                           dir=directory)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is None:
            try:
                mode = path.stat().st_mode & 0o777
            except OSError:
                mode = 0o666 & ~_current_umask()
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def write_text_file(path: Path, text: str) -> None:
    """Create parent directories and overwrite *path* with UTF-8 *text*."""
    _replace_atomically(path, text)


def read_text_or_exit(path: Path, what: str) -> str:
    """UTF-8 text of *path*; a clean exit naming *what* when it is unreadable."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise SystemExit("Could not read %s from %s: %s" % (what, path, exc))


def read_text_preserving_newlines(path: Path) -> str:
    """File text with CRLF/LF line endings kept exactly as stored."""
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def newline_of(text: str) -> str:
    """The line ending *text* already uses (CRLF when present, else LF)."""
    return "\r\n" if "\r\n" in text else "\n"


def with_newlines(text: str, newline: str) -> str:
    """Normalize every line ending in *text* to *newline*."""
    normalized = text.replace("\r\n", "\n")
    return normalized if newline == "\n" else normalized.replace("\n", newline)


# ---------------------------------------------------------------------------
# HTTP transport
# ---------------------------------------------------------------------------

class HttpResult:
    """Outcome of one HTTP call.

    Transport-level failures (connection refused, timeout, DNS) never raise;
    they produce ``status=None`` plus an ``error`` string so diagnostics can
    report them like any other response.
    """

    def __init__(self, status, body: bytes, headers, error):
        self.status = status
        self.body = body or b""
        self.headers = dict(headers or {})
        self.error = error

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def header(self, name):
        """Case-insensitive response header lookup; None when absent."""
        wanted = name.lower()
        for key, value in self.headers.items():
            if key.lower() == wanted:
                return value
        return None

    def int_header(self, name):
        """Integer value of *name*, or None when missing/unparseable."""
        raw = self.header(name)
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None


def base_url() -> str:
    """Local server base URL (overridable for tests via environment)."""
    return os.environ.get(BASE_URL_ENV, DEFAULT_BASE_URL).rstrip("/")


def http_request(method: str, path: str, *, body=None, json_body=None,
                 content_type: str = "text/plain", extra_headers=None,
                 timeout: float = REQUEST_TIMEOUT) -> HttpResult:
    """Perform one request against the local Zotero server.

    The API-version header is chosen from the path prefix: ``/api`` routes
    get ``Zotero-API-Version: 3`` and ``/connector`` routes get
    ``X-Zotero-Connector-API-Version: 3``. *extra_headers* can add more
    (e.g. the write-authorization pair from :func:`api_write`).
    """
    headers = {}
    if path.startswith("/api"):
        headers["Zotero-API-Version"] = "3"
    elif path.startswith(("/connector", "/better-bibtex")):
        # Better BibTeX rides on the connector header guard as well (BBT 9
        # rejects or ignores requests that look like plain browser traffic).
        headers["X-Zotero-Connector-API-Version"] = "3"
    if extra_headers:
        headers.update(extra_headers)

    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif body is not None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        headers["Content-Type"] = content_type

    request = urlrequest.Request(base_url() + path, data=data,
                                 headers=headers, method=method.upper())
    try:
        with urlrequest.urlopen(request, timeout=timeout) as response:
            return HttpResult(response.getcode(), response.read(),
                              response.headers, None)
    except urlerror.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception:  # pragma: no cover - body already consumed
            raw = b""
        return HttpResult(exc.code, raw, exc.headers, None)
    except (urlerror.URLError, http.client.HTTPException, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None)
        return HttpResult(None, b"", {}, str(reason if reason is not None else exc))


def api_get(path: str, timeout: float = REQUEST_TIMEOUT) -> HttpResult:
    """GET a local-API path (must already start with ``/api``)."""
    return http_request("GET", path, timeout=timeout)


def require_ok(action: str, result: HttpResult) -> HttpResult:
    """Return *result* when it is 2xx, otherwise exit with a mapped error."""
    if result.ok:
        return result
    if result.status is None:
        detail = result.error or "connection failed"
        raise SystemExit(
            f"{action} failed: status=None detail={detail} — {CONNECTION_HINT}")
    raise SystemExit(
        f"{action} failed: status={result.status} "
        f"detail={result.text[:ERROR_SNIPPET_CHARS].strip()}")


def require_json(action: str, result: HttpResult):
    """``require_ok`` plus a JSON body parse, with a mapped parse error."""
    require_ok(action, result)
    try:
        return json.loads(result.text)
    except ValueError:
        raise SystemExit(
            f"{action} failed: response was not valid JSON "
            f"(first {ERROR_SNIPPET_CHARS} chars: {result.text[:ERROR_SNIPPET_CHARS]!r})")


def parse_json_body(result: HttpResult):
    """Best-effort JSON parse of a response body; raw text on failure."""
    try:
        return json.loads(result.text)
    except ValueError:
        return result.text.strip()


# ---------------------------------------------------------------------------
# Zotero profile and prefs.js handling
# ---------------------------------------------------------------------------

_PREF_LINE = re.compile(
    r'user_pref\(\s*"' + re.escape(LOCAL_API_PREF) + r'"\s*,\s*(true|false)\s*\)\s*;')


def _candidate_data_dirs():
    """Platform-ordered Zotero data-directory candidates (best first).

    The macOS location is always appended as a last-resort candidate so the
    discovery still works inside shells that misreport the platform.
    """
    home = Path.home()
    system = platform.system()
    dirs = []
    if system == "Darwin":
        dirs.append(home / "Library" / "Application Support" / "Zotero")
    elif system == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            dirs.append(Path(appdata) / "Zotero" / "Zotero")
            dirs.append(Path(appdata) / "Zotero")
    else:
        dirs.append(home / ".zotero" / "zotero")
        dirs.append(home / ".var" / "app" / "org.zotero.Zotero" / "data" / "zotero")
    mac_fallback = home / "Library" / "Application Support" / "Zotero"
    if mac_fallback not in dirs:
        dirs.append(mac_fallback)
    return [d for d in dirs if d.is_dir()]


def _profiles_from_ini(data_dir: Path):
    """Parse profiles.ini into ``(dir, name, is_default)`` tuples."""
    ini = data_dir / "profiles.ini"
    if not ini.is_file():
        return []
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        parser.read(ini, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return []
    profiles = []
    for section in parser.sections():
        if not section.lower().startswith("profile"):
            continue
        raw_path = parser.get(section, "Path", fallback="")
        if not raw_path:
            continue
        is_relative = parser.get(section, "IsRelative", fallback="1") == "1"
        profile_dir = (data_dir / Path(raw_path)) if is_relative else Path(raw_path)
        profiles.append((
            profile_dir,
            parser.get(section, "Name", fallback=""),
            parser.get(section, "Default", fallback="0") == "1",
        ))
    return profiles


def locate_zotero_profile():
    """Find the active Zotero profile directory and its prefs.js.

    Returns ``(profile_dir, prefs_path)``, either possibly None. Profiles are
    scored preferring the ``Default`` one that actually has a prefs.js, with
    ``*.default*`` directory names as a fallback when profiles.ini is absent
    or unparseable.
    """
    for data_dir in _candidate_data_dirs():
        ranked = sorted(
            _profiles_from_ini(data_dir),
            key=lambda entry: (
                1 if entry[2] else 0,                       # marked Default
                1 if (entry[0] / "prefs.js").is_file() else 0,
                1 if "default" in entry[1].lower() else 0,  # name heuristic
            ),
            reverse=True,
        )
        for profile_dir, _, _ in ranked:
            prefs = profile_dir / "prefs.js"
            if prefs.is_file():
                return profile_dir, prefs
        try:
            children = sorted(data_dir.iterdir())
        except OSError:
            children = []
        for candidate in list(data_dir.glob("*.default*")) + children:
            prefs = candidate / "prefs.js"
            if candidate.is_dir() and prefs.is_file():
                return candidate, prefs
    return None, None


def read_local_api_pref(prefs_path: Path):
    """Current value of the local-API preference: True/False/None (unset)."""
    try:
        text = prefs_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = _PREF_LINE.search(text)
    return match.group(1) == "true" if match else None


def _unique_backup_path(prefs_path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = prefs_path.with_name(f"{prefs_path.name}.bak.{stamp}")
    counter = 1
    while backup.exists():
        backup = prefs_path.with_name(f"{prefs_path.name}.bak.{stamp}-{counter}")
        counter += 1
    return backup


def write_local_api_pref(prefs_path: Path, enabled: bool) -> Path:
    """Set the local-API preference in prefs.js and return the backup path.

    prefs.js is copied to a timestamped sibling before any modification, and
    the new content is moved into place atomically (see
    :func:`_replace_atomically`). Callers that also restart Zotero must quit
    it first: a running Zotero flushes prefs.js as it shuts down and would
    overwrite the edit.
    """
    backup = _unique_backup_path(prefs_path)
    shutil.copy2(prefs_path, backup)

    text = prefs_path.read_text(encoding="utf-8", errors="replace")
    line = 'user_pref("%s", %s);' % (LOCAL_API_PREF, "true" if enabled else "false")
    if _PREF_LINE.search(text):
        new_text = _PREF_LINE.sub(lambda _m: line, text)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        new_text = text + line + "\n"

    _replace_atomically(prefs_path, new_text)
    return backup


# ---------------------------------------------------------------------------
# Process control (quit / relaunch)
# ---------------------------------------------------------------------------

def _capture(command, timeout: float):
    """Run *command* to completion; ``(returncode, stdout)`` or None.

    None means the command could not be run at all (missing binary,
    timeout); its output is never shown to the user.
    """
    try:
        proc = subprocess.run(command, timeout=timeout, check=False,
                              capture_output=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.returncode, proc.stdout or b""


def _run_capture(command, timeout: float) -> bool:
    """True only when *command* ran *and* exited with status 0.

    Merely executing is not success: ``pkill``/``taskkill`` exit non-zero
    when no process matched, and ``osascript`` fails on a denied
    Automation permission — both must read as "quit did not happen".
    """
    outcome = _capture(command, timeout)
    return outcome is not None and outcome[0] == 0


def _spawn_detached(command) -> bool:
    """Launch Zotero in the background without blocking this process."""
    kwargs = {}
    if os.name == "posix":
        kwargs["start_new_session"] = True
    else:
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **kwargs)
        return True
    except OSError:
        return False


def _is_zotero_running_macos():
    """True/False when a process named exactly ``Zotero`` is (not) running.

    ``pgrep -x`` takes a case-sensitive regex, so one call covers both the
    ``Zotero`` display spelling and the bundle's lowercase ``zotero``
    executable. None when the check itself could not run. This exists so a
    quit is never sent to a Zotero that is not running: AppleScript's
    ``tell application "Zotero" to quit`` would *launch* it first.
    """
    outcome = _capture(["pgrep", "-x", ZOTERO_MACOS_PATTERN], DIAGNOSTIC_TIMEOUT)
    return None if outcome is None else outcome[0] == 0


def _zotero_running():
    """True/False when Zotero is (not) running; None when it cannot be told."""
    system = platform.system()
    if system == "Darwin":
        return _is_zotero_running_macos()
    if system == "Windows":
        outcome = _capture(["tasklist", "/FI", "IMAGENAME eq " + ZOTERO_WINDOWS_IMAGE,
                            "/NH"], DIAGNOSTIC_TIMEOUT)
        if outcome is None:
            return None
        # tasklist exits 0 even when nothing matched; the image name itself
        # is the (locale-independent) signal.
        return ZOTERO_WINDOWS_IMAGE.encode() in outcome[1]
    for name in ZOTERO_LINUX_NAMES:
        outcome = _capture(["pgrep", "-x", name], DIAGNOSTIC_TIMEOUT)
        if outcome is None:
            return None
        if outcome[0] == 0:
            return True
    return False


def _quit_zotero() -> bool:
    """Ask Zotero to quit; True when it was asked (or was not running).

    False means a running Zotero could not be told to quit. On macOS the
    AppleScript quit is skipped entirely when no Zotero process exists, so
    the command never launches Zotero as a side effect. Linux/BSD matches
    exact process names only (``pkill -x``) — a full-command-line pattern
    would also match this very script (``python3 .../zotero.py enable
    --restart``) and kill it mid-command.
    """
    if _zotero_running() is False:
        return True  # nothing to quit
    system = platform.system()
    if system == "Darwin":
        return _run_capture(
            ["osascript", "-e", 'tell application "Zotero" to quit'], QUIT_TIMEOUT)
    if system == "Windows":
        outcome = _capture(["taskkill", "/IM", ZOTERO_WINDOWS_IMAGE, "/F"],
                           QUIT_TIMEOUT)
        # 128 = "process not found": already gone, which is not a failure.
        return outcome is not None and outcome[0] in (0, 128)
    for name in ZOTERO_LINUX_NAMES:
        outcome = _capture(["pkill", "-x", name], QUIT_TIMEOUT)
        if outcome is None:
            return False
        if outcome[0] == 0:
            return True   # signalled a live Zotero
        if outcome[0] != 1:
            return False  # 2 = usage error, 3 = fatal error
    return True  # exit 1 from both: no Zotero process to quit


def _wait_until_api_down(timeout: float = API_DOWN_TIMEOUT) -> bool:
    """Wait for Zotero to shut down after a quit; True when it was observed.

    Shutdown counts when ``GET /api/`` stops answering 2xx *and*, wherever a
    process probe exists, no Zotero process is left. With the local API
    pref already off the endpoint never answers, so the process probe is
    what carries the signal there. Without any probe (exotic platforms) a
    short grace period of the API staying down has to do.
    """
    deadline = time.monotonic() + timeout
    grace = time.monotonic() + SHUTDOWN_GRACE
    while True:
        running = _zotero_running()
        api_down = not api_get("/api/", timeout=POLL_TIMEOUT).ok
        if api_down and (running is False
                         or (running is None and time.monotonic() >= grace)):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_INTERVAL)


def _launch_zotero() -> bool:
    """Spawn Zotero detached; True when the spawn itself ran.

    True is not proof that Zotero came up — pair it with
    :func:`wait_until_api_ready` when the API matters.
    """
    system = platform.system()
    if system == "Darwin":
        return _spawn_detached(["open", "-a", "Zotero"])
    if system == "Windows":
        return _spawn_detached([ZOTERO_WINDOWS_IMAGE])
    for name in ZOTERO_LINUX_NAMES:
        if _spawn_detached([name]):
            return True
    return False


def wait_until_api_ready() -> bool:
    """Poll ``GET /api/`` until it answers 2xx or the budget runs out."""
    for _ in range(POLL_ATTEMPTS):
        if api_get("/api/", timeout=POLL_TIMEOUT).ok:
            return True
        time.sleep(POLL_INTERVAL)
    return False


def restart_zotero(wait_for_api: bool) -> dict:
    """Quit Zotero, wait for the shutdown, relaunch it, and (with
    *wait_for_api*) wait for the local API.

    Returns ``{"restarted", "quit", "shutdown", "launched", "api_ready"}``.
    ``restarted`` is True only when the quit was issued (or Zotero was not
    running), the shutdown was observed, the launch ran, and — when asked
    for — :func:`wait_until_api_ready` returned True; that result is never
    discarded. ``api_ready`` is None when no API wait was requested, False
    when it was requested and not achieved.

    Platform recipes: macOS uses ``pgrep`` + AppleScript + ``open``; Windows
    uses ``tasklist``/``taskkill`` + a detached ``zotero.exe``; Linux uses
    exact-name ``pkill`` + a detached ``zotero``.
    """
    quit_ok = _quit_zotero()
    shutdown = _wait_until_api_down()
    launched = _launch_zotero()
    api_ready = None
    if wait_for_api:
        api_ready = wait_until_api_ready() if launched else False
    restarted = bool(quit_ok and shutdown and launched and api_ready is not False)
    return {"restarted": restarted, "quit": quit_ok, "shutdown": shutdown,
            "launched": launched, "api_ready": api_ready}


# ---------------------------------------------------------------------------
# Write authorization (local API key store)
# ---------------------------------------------------------------------------

def auth_file_path() -> Path:
    """Credential store path: ``$ZOTERO_SKILL_AUTH_FILE`` or the default."""
    override = os.environ.get(AUTH_FILE_ENV)
    return expand_path(override if override else DEFAULT_AUTH_FILE)


def _mask_key(key: str) -> str:
    """Masked form of *key* for terminal output."""
    if key and len(key) > 8:
        return key[:4] + "..." + key[-4:]
    return "***"


def save_auth_credentials(creds: dict) -> Path:
    """Persist *creds* atomically with 0600 file / 0700 directory modes.

    The temporary file is created by ``mkstemp`` beside the target (0600
    from birth, never a shared fixed ``.tmp`` name) and replaced into place;
    a failed write removes it and leaves any previous store intact.
    """
    path = auth_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, AUTH_DIR_MODE)
    except OSError:
        pass  # best effort; `status` reports the resulting modes
    _replace_atomically(
        path, json.dumps(creds, indent=2, ensure_ascii=False) + "\n",
        mode=AUTH_FILE_MODE)
    return path


def read_auth_credentials():
    """Parsed credential dict, or None when absent/unreadable/invalid."""
    path = auth_file_path()
    if not path.is_file():
        return None
    try:
        creds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(creds, dict):
        return None
    if not creds.get("api_key") or not creds.get("server_id"):
        return None
    return creds


def credential_permission_detail():
    """None when the store is tight enough; otherwise a problem description."""
    path = auth_file_path()
    if not path.is_file():
        return None
    problems = []
    try:
        file_mode = path.stat().st_mode & 0o777
        dir_mode = path.parent.stat().st_mode & 0o777
    except OSError as exc:
        return "could not inspect credential permissions (%s)" % exc
    if file_mode & 0o077:
        problems.append("file mode %s is more permissive than 0600" % oct(file_mode))
    if dir_mode & 0o077:
        problems.append("directory mode %s is more permissive than 0700" % oct(dir_mode))
    return "; ".join(problems) if problems else None


def authorize_hint() -> str:
    return ("run `authorize` first — it pops an Allow/Always-Allow dialog in "
            "the Zotero window and stores the key in %s" % auth_file_path())


def require_write_auth() -> dict:
    """Credentials for write requests, or SystemExit pointing at `authorize`."""
    creds = read_auth_credentials()
    if creds is None:
        raise SystemExit("Write commands need a local API key: %s." % authorize_hint())
    problem = credential_permission_detail()
    if problem:
        path = auth_file_path()
        raise SystemExit(
            "Refusing to use the credential store: %s. Fix with "
            "`chmod 600 %s` and `chmod 700 %s`, or re-run `authorize`."
            % (problem, path, path.parent))
    return creds


# ---------------------------------------------------------------------------
# Write transport (dual auth headers) and write-error mapping
# ---------------------------------------------------------------------------

def api_write(method: str, path: str, *, json_body=None, extra_headers=None,
              timeout: float = REQUEST_TIMEOUT) -> HttpResult:
    """Write request against the local API with the dual auth headers."""
    creds = require_write_auth()
    headers = {
        "Zotero-Server-ID": creds["server_id"],
        "Zotero-API-Key": creds["api_key"],
    }
    if extra_headers:
        headers.update(extra_headers)
    return http_request(method, path, json_body=json_body,
                        extra_headers=headers, timeout=timeout)


def require_write_ok(action: str, result: HttpResult) -> HttpResult:
    """``require_ok`` for writes, mapping auth errors to authorize guidance."""
    if result.ok:
        return result
    if result.status == 401:
        raise SystemExit(
            "%s failed: 401 — the stored write credential is missing, "
            "invalid, or was revoked. Re-run `authorize` to obtain a fresh "
            "key." % action)
    if result.status == 412:
        raise SystemExit(
            "%s failed: 412 precondition — either the target changed since "
            "it was read (re-run the command) or this Zotero instance "
            "differs from the authorized one (re-run `authorize`)." % action)
    if result.status == 428:
        raise SystemExit(
            "%s failed: 428 — Zotero-Server-ID missing/not accepted "
            "(detail: %s). Re-run `authorize`."
            % (action, result.text[:ERROR_SNIPPET_CHARS].strip()))
    if result.status == 429:
        retry = result.header("Retry-After")
        raise SystemExit(
            "%s failed: 429 rate-limited (authorization is capped at "
            "5/min); retry after %ss." % (action, retry or "60"))
    return require_ok(action, result)


# ---------------------------------------------------------------------------
# Response summaries
# ---------------------------------------------------------------------------

_YEAR_RE = re.compile(r"\d{4}")


def _field(item, name):
    """Read *name* from an API item, looking inside ``data`` when present."""
    data = item.get("data") if isinstance(item, dict) else None
    if isinstance(data, dict) and name in data:
        return data.get(name)
    return item.get(name) if isinstance(item, dict) else None


def summarize_item(raw: dict) -> dict:
    """Compact item summary: key, type, title, creator list, year."""
    creators = []
    for creator in _field(raw, "creators") or []:
        if not isinstance(creator, dict):
            continue
        name = creator.get("name")
        if not name:
            name = " ".join(part for part in
                            (creator.get("firstName"), creator.get("lastName"))
                            if part).strip()
        if name:
            creators.append(name)
    match = _YEAR_RE.search(str(_field(raw, "date") or ""))
    return {
        "key": raw.get("key"),
        "itemType": _field(raw, "itemType"),
        "title": _field(raw, "title"),
        "creators": creators,
        "year": int(match.group(0)) if match else None,
    }


def format_item_line(summary: dict, suffix: str = "") -> str:
    """Fixed-width text row for one item summary."""
    year = "" if summary["year"] is None else str(summary["year"])
    return "%-10s %-14s %4s %s | %s%s" % (
        str(summary["key"] or ""), str(summary["itemType"] or ""), year,
        summary["title"] or "", ", ".join(summary["creators"]), suffix)


def summarize_collection(raw: dict) -> dict:
    return {
        "key": raw.get("key"),
        "name": _field(raw, "name"),
        "parentCollection": _field(raw, "parentCollection") or None,
        "version": raw.get("version", _field(raw, "version")),
    }


def summarize_tag(raw: dict) -> dict:
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    return {"tag": raw.get("tag"), "numItems": meta.get("numItems")}


def summarize_group(raw: dict) -> dict:
    return {
        "id": raw.get("id", _field(raw, "id")),
        "name": _field(raw, "name"),
        "type": _field(raw, "type"),
    }


def print_items(items, as_json: bool) -> None:
    """Render item summaries as JSON or fixed-width text lines."""
    rows = [summarize_item(item) for item in items]
    if as_json:
        emit_json(rows)
        return
    for row in rows:
        print(format_item_line(row))


# ---------------------------------------------------------------------------
# BibTeX helpers
# ---------------------------------------------------------------------------

_BIBTEX_ENTRY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")


def first_bibtex_key(bibtex_text: str):
    """First ``@type{key,`` citation key in *bibtex_text*, or None."""
    match = _BIBTEX_ENTRY_RE.search(bibtex_text)
    return match.group(1) if match else None


def count_bibtex_entries(bibtex_text: str) -> int:
    """Number of BibTeX entries in *bibtex_text*."""
    return len(_BIBTEX_ENTRY_RE.findall(bibtex_text))


def bibtex_key_pattern(key: str):
    """Regex matching a BibTeX entry line that already defines *key*."""
    return re.compile(r"@\w+\s*\{\s*" + re.escape(key) + r"\s*,")


def export_item_bibtex(item_key: str) -> str:
    """Export one item as raw BibTeX via the ``itemKey`` query parameter."""
    query = urlparse.urlencode(
        {"itemKey": item_key, "format": "bibtex", "limit": EXPORT_PAGE_SIZE})
    result = api_get(f"{USER_ITEMS}?{query}")
    return require_ok(f"GET {USER_ITEMS} (single-item BibTeX export)", result).text


def export_library_bibtex(include_children: bool) -> str:
    """Export the whole library as BibTeX, paginating at EXPORT_PAGE_SIZE.

    Pagination stops once the entries received so far reach ``Total-Results``
    (or, when that header is missing, when a page holds fewer entries than
    the page size) — no trailing request for an empty page. Running out of
    ``EXPORT_PAGE_CEILING`` pages with results still outstanding is an
    error, never a silently truncated export.
    """
    path = USER_ITEMS if include_children else USER_ITEMS_TOP
    pages = []
    start = 0
    for _ in range(EXPORT_PAGE_CEILING):
        query = urlparse.urlencode({
            "format": "bibtex", "sort": "title", "direction": "asc",
            "limit": EXPORT_PAGE_SIZE, "start": start})
        result = api_get(f"{path}?{query}")
        page = require_ok(f"GET {path} (library BibTeX export)", result).text
        pages.append(page)
        received = count_bibtex_entries(page)
        total = result.int_header("Total-Results")
        if total is not None:
            if start + received >= total:
                break
        elif received < EXPORT_PAGE_SIZE:
            break
        start += EXPORT_PAGE_SIZE
    else:
        raise SystemExit(
            "Library BibTeX export hit the %d-page ceiling (%d entries) with "
            "results still outstanding; refusing to write a truncated .bib. "
            "Export in parts instead (export-bibtex --item-key per item, or "
            "export-csljson --collection)."
            % (EXPORT_PAGE_CEILING, sum(count_bibtex_entries(p) for p in pages)))
    parts = [page.strip() for page in pages if page.strip()]
    return "\n\n".join(parts) + "\n" if parts else ""


# ---------------------------------------------------------------------------
# CSL JSON (format=csljson) — citation keys and structured export
# ---------------------------------------------------------------------------

def _chunks(sequence, size):
    """Yield *sequence* in chunks of at most *size* elements."""
    for start in range(0, len(sequence), size):
        yield sequence[start:start + size]


def fetch_csljson(items_path: str, params: dict = None) -> list:
    """GET *items_path* with ``format=csljson`` and return the parsed array.

    The server labels the body ``text/plain`` but it holds a JSON array of
    CSL items; each regular item carries ``citation-key`` (equal to the
    Better BibTeX citekey when BBT is installed, Zotero's built-in key
    otherwise). Attachments/notes come back without a ``citation-key``.
    """
    query = dict(params or {})
    query["format"] = "csljson"
    result = api_get(f"{items_path}?{urlparse.urlencode(query)}")
    parsed = require_json(f"GET {items_path} (format=csljson)", result)
    if not isinstance(parsed, list):
        raise SystemExit(
            f"GET {items_path} (format=csljson) failed: expected a JSON "
            f"array, got {type(parsed).__name__}")
    return parsed


def fetch_items_by_keys(keys) -> dict:
    """Batch-fetch items by key (``?itemKey=K1,K2``); returns {key: raw item}.

    Note the local API also returns child items of the listed keys, which is
    harmless here — the dict is keyed by each item's own key.
    """
    found = {}
    for chunk in _chunks(sorted(set(keys)), ITEM_KEY_CHUNK):
        query = urlparse.urlencode({"itemKey": ",".join(chunk)})
        items = require_json(f"GET {USER_ITEMS} (itemKey batch)",
                             api_get(f"{USER_ITEMS}?{query}"))
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and item.get("key"):
                found[item["key"]] = item
    return found


def citation_keys_by_title(keys) -> dict:
    """Map ``title -> citation-key`` for *keys* via one csljson request per 50.

    The csljson format does not carry Zotero item keys and the server
    re-orders responses, so items are joined on the (verbatim) title. Titles
    that are missing or ambiguous are simply absent from the map — callers
    fall back to the per-item BibTeX export for those rows.
    """
    by_title = {}
    for chunk in _chunks(sorted(set(keys)), ITEM_KEY_CHUNK):
        entries = fetch_csljson(USER_ITEMS, {"itemKey": ",".join(chunk)})
        for entry in entries:
            citekey = entry.get("citation-key")
            title = entry.get("title")
            if citekey and isinstance(title, str):
                by_title.setdefault(title, []).append(citekey)
    return {title: keys_found[0]
            for title, keys_found in by_title.items() if len(keys_found) == 1}


def annotate_rows_with_bibtex_keys(rows) -> None:
    """Set ``row["bibtexKey"]`` on each summary row.

    Primary path: one ``format=csljson`` request per 50 items, joined by
    title (N+1 -> 1). Rows whose title cannot be matched unambiguously fall
    back to the classic per-item ``format=bibtex`` export + key regex.
    """
    keys = [row.get("key") for row in rows if row.get("key")]
    by_title = citation_keys_by_title(keys)
    for row in rows:
        title = row.get("title")
        citekey = by_title.get(title) if isinstance(title, str) else None
        if citekey:
            row["bibtexKey"] = citekey
        elif row.get("key"):
            row["bibtexKey"] = first_bibtex_key(export_item_bibtex(row["key"]))
        else:
            row["bibtexKey"] = None


def citation_key_for_item(item_key: str, title=None):
    """The citation key of one item via ``format=csljson`` (or None).

    The response may include child items; regular items are recognized by
    carrying a ``citation-key``. When several carry one, the item's own
    *title* disambiguates.
    """
    entries = [entry for entry in fetch_csljson(USER_ITEMS, {"itemKey": item_key})
               if entry.get("citation-key")]
    if len(entries) == 1:
        return entries[0].get("citation-key")
    if title is not None:
        matches = [entry for entry in entries if entry.get("title") == title]
        if len(matches) == 1:
            return matches[0].get("citation-key")
    return None


# ---------------------------------------------------------------------------
# Better BibTeX (plugin): cayw probe + JSON-RPC on the main Zotero port
# ---------------------------------------------------------------------------

def bbt_status_from_result(result: HttpResult) -> dict:
    """Availability picture computed from one cayw-probe HttpResult."""
    ready = result.ok and result.text.strip().lower().startswith("ready")
    return {
        "available": bool(ready),
        "status": result.status,
        "error": result.error,
        "probe": "GET %s" % BBT_CAYW_PROBE_PATH,
    }


def bbt_probe(timeout: float = BBT_PROBE_TIMEOUT) -> dict:
    """Liveness probe for the Better BibTeX plugin (never pops the CAYW UI).

    ``GET /better-bibtex/cayw?probe=true`` answers 200 ``ready`` when BBT is
    installed and running. Without the ``probe=true`` parameter the endpoint
    would open the cite-as-you-write picker, so it is never called bare.
    """
    return bbt_status_from_result(
        http_request("GET", BBT_CAYW_PROBE_PATH, timeout=timeout))


def bbt_json_rpc(method: str, params: dict, timeout: float = REQUEST_TIMEOUT) -> dict:
    """POST one JSON-RPC 2.0 call to Better BibTeX; returns the envelope.

    Transport/protocol failures raise SystemExit; a JSON-RPC method error is
    returned as ``{"error": {...}}`` for the caller to handle gracefully.
    """
    result = http_request("POST", BBT_JSON_RPC_PATH,
                          json_body={"jsonrpc": "2.0", "method": method,
                                     "params": params, "id": 1},
                          timeout=timeout)
    if result.status is None:
        raise SystemExit("POST %s failed: status=None detail=%s — %s"
                         % (BBT_JSON_RPC_PATH, result.error or "connection failed",
                            CONNECTION_HINT))
    payload = parse_json_body(result)
    if not isinstance(payload, dict):
        raise SystemExit(
            "POST %s failed: unexpected response (first %d chars: %r)"
            % (BBT_JSON_RPC_PATH, ERROR_SNIPPET_CHARS,
               result.text[:ERROR_SNIPPET_CHARS]))
    return payload


def bbt_export_bibtex(citekeys):
    """Export *citekeys* via BBT ``item.export`` (translator ``bibtex``).

    Returns ``(entry_text, error_message)`` — exactly one is None. BBT's
    json-rpc accepts **citekeys only** (Zotero item keys are rejected with
    ``not found``), and the call needs an active Zotero window; when it
    fails the callers degrade instead of aborting.
    """
    payload = bbt_json_rpc("item.export",
                           {"citekeys": list(citekeys), "translator": "bibtex"})
    error = payload.get("error")
    if error:
        return None, "BBT item.export error %s: %s" % (
            error.get("code"), error.get("message"))
    result = payload.get("result")
    if not isinstance(result, str) or not result.strip():
        return None, "BBT item.export returned no result text"
    return result, None


_BBT_PIN_LINE_RE = re.compile(r"^[ \t]*%s[ \t]*:.*$" % BBT_PIN_LABEL,
                              re.IGNORECASE | re.MULTILINE)


def pinned_extra_text(extra: str, citekey: str) -> str:
    """Item Extra text with a ``Citation Key: <citekey>`` line in place.

    This is how Better BibTeX itself records a pinned key: a labeled line in
    the item's Extra field. An existing line is replaced in situ (other
    Extra content is preserved verbatim); otherwise the line is appended.
    """
    line = "%s: %s" % (BBT_PIN_LABEL, citekey)
    if _BBT_PIN_LINE_RE.search(extra or ""):
        return _BBT_PIN_LINE_RE.sub(line, extra, count=1)
    if extra and extra.strip():
        return extra.rstrip() + "\n" + line
    return line


# ---------------------------------------------------------------------------
# CSL JSON -> Zotero item mapping (for `item-create --from-csljson`)
# ---------------------------------------------------------------------------

CSL_TYPE_MAP = {
    "article": "journalArticle",
    "article-journal": "journalArticle",
    "article-magazine": "magazineArticle",
    "article-newspaper": "newspaperArticle",
    "bill": "bill",
    "book": "book",
    "broadcast": "broadcast",
    "chapter": "bookSection",
    "entry": "dictionaryEntry",
    "entry-dictionary": "dictionaryEntry",
    "entry-encyclopedia": "encyclopediaArticle",
    "graphic": "artwork",
    "interview": "interview",
    "legal_case": "case",
    "legislation": "statute",
    "map": "map",
    "motion_picture": "film",
    "paper-conference": "conferencePaper",
    "patent": "patent",
    "personal_communication": "letter",
    "post": "forumPost",
    "post-weblog": "blogPost",
    "report": "report",
    "song": "audioRecording",
    "speech": "presentation",
    "thesis": "thesis",
    "webpage": "webpage",
}

CSL_FIELD_MAP = {
    "title": "title",
    "shortTitle": "shortTitle",
    "container-title": "publicationTitle",
    "collection-title": "seriesTitle",
    "volume": "volume",
    "issue": "issue",
    "page": "pages",
    "publisher": "publisher",
    "publisher-place": "place",
    "edition": "edition",
    "language": "language",
    "DOI": "DOI",
    "URL": "url",
    "ISBN": "ISBN",
    "ISSN": "ISSN",
    "abstract": "abstractNote",
}

CSL_CREATOR_ROLES = ("author", "editor", "translator", "contributor")


def _csl_date(value):
    """CSL date (``date-parts``, ``literal``/``raw``, or a string) as Zotero text."""
    if isinstance(value, dict):
        # Free-form dates: "forthcoming", "in press", a raw "2023-01-01", ...
        literal = value.get("literal", value.get("raw"))
        if isinstance(literal, str) and literal.strip():
            return literal.strip()
        parts = value.get("date-parts") or []
        if parts and isinstance(parts[0], list):
            pieces = [str(piece) for piece in parts[0]
                      if isinstance(piece, (str, int, float))]
            if pieces:
                padded = [pieces[0]]
                for piece in pieces[1:3]:
                    padded.append(piece.zfill(2) if piece.isdigit() else piece)
                return "-".join(padded)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def csl_to_zotero_item(csl: dict):
    """Map one CSL-JSON object to a Zotero item dict.

    Returns ``(item, unmapped_keys)``. Unknown CSL types fall back to
    ``document``; fields without a known mapping are reported, not guessed.
    """
    item = {"itemType": CSL_TYPE_MAP.get(
        str(csl.get("type") or "").strip(), "document")}
    for csl_key, zotero_key in CSL_FIELD_MAP.items():
        value = csl.get(csl_key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            item[zotero_key] = str(value).strip()
    for csl_key, zotero_key in (("issued", "date"), ("accessed", "accessDate")):
        date = _csl_date(csl.get(csl_key))
        if date:
            item[zotero_key] = date
    creators = []
    for role in CSL_CREATOR_ROLES:
        for person in csl.get(role) or []:
            if not isinstance(person, dict):
                continue
            literal = str(person.get("literal") or "").strip()
            if literal:
                creators.append({"creatorType": role, "name": literal})
                continue
            given = str(person.get("given") or "").strip()
            family = str(person.get("family") or "").strip()
            if given or family:
                creators.append({"creatorType": role,
                                 "firstName": given, "lastName": family})
    if creators:
        item["creators"] = creators
    # CSL's own identifiers (`id`, `citation-key`) are consumed by Zotero /
    # Better BibTeX, not field data, so they are not "unmapped".
    mapped = (set(CSL_FIELD_MAP) | {"id", "citation-key", "type", "issued", "accessed"}
              | set(CSL_CREATOR_ROLES))
    unmapped = sorted(key for key in csl if key not in mapped)
    return item, unmapped


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

def _probe_in_parallel(paths):
    """Probe several GET paths concurrently; returns results keyed by path."""
    results = {}

    def worker(path):
        results[path] = api_get(path, timeout=DIAGNOSTIC_TIMEOUT)

    threads = [Thread(target=worker, args=(path,)) for path in paths]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def gather_write_auth_status(api_result: HttpResult) -> dict:
    """Write-credential picture for `status`; never touches the network."""
    creds = read_auth_credentials()
    problem = credential_permission_detail()
    live_server_id = api_result.header("Zotero-Server-ID") if api_result else None
    return {
        "file": str(auth_file_path()),
        "exists": auth_file_path().is_file(),
        "authorized": creds is not None and problem is None,
        "credential_valid": creds is not None,
        "permission_detail": problem,
        "server_id": creds.get("server_id") if creds else None,
        "app_name": creds.get("app_name") if creds else None,
        "authorized_at": creds.get("authorized_at") if creds else None,
        "scopes": creds.get("scopes") if creds else None,
        "server_id_match": (creds.get("server_id") == live_server_id)
                           if (creds and live_server_id) else None,
    }


def gather_status() -> dict:
    """Full readiness picture: prefs, HTTP services, versions, base URL."""
    profile_dir, prefs_path = locate_zotero_profile()
    probes = _probe_in_parallel(["/api/", "/connector/ping", BBT_CAYW_PROBE_PATH])
    api, connector = probes["/api/"], probes["/connector/ping"]
    version = api.header("X-Zotero-Version") or connector.header("X-Zotero-Version")
    return {
        "profile": str(profile_dir) if profile_dir else None,
        "prefs_file": str(prefs_path) if prefs_path else None,
        "local_api_enabled_pref": read_local_api_pref(prefs_path) if prefs_path else None,
        "api_running": api.ok,
        "api_status": api.status,
        "api_error": api.error,
        "zotero_version": version,
        "api_version": api.header("Zotero-API-Version"),
        "schema_version": api.header("Zotero-Schema-Version"),
        "connector_running": connector.ok,
        "connector_status": connector.status,
        "connector_error": connector.error,
        "better_bibtex": bbt_status_from_result(probes[BBT_CAYW_PROBE_PATH]),
        "base_url": base_url(),
        "write_auth": gather_write_auth_status(api),
    }


def summarize_response_for_probe(result: HttpResult):
    """Short structural summary of a probe response body."""
    parsed = None
    try:
        parsed = json.loads(result.text)
    except ValueError:
        pass
    if isinstance(parsed, list):
        return {"type": "array", "len": len(parsed)}
    if isinstance(parsed, dict):
        return {"type": "object", "keys": list(parsed.keys())[:PROBE_OBJECT_KEYS]}
    if parsed is not None:
        return str(parsed)[:PROBE_SNIPPET_CHARS]
    return result.text[:PROBE_SNIPPET_CHARS]


def render_probe_summary(summary) -> str:
    if isinstance(summary, dict):
        return json.dumps(summary, ensure_ascii=False)
    return str(summary)


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def cmd_status(args) -> None:
    """Report readiness; never fails just because services are down."""
    payload = gather_status()
    if args.json:
        emit_json(payload)
        return
    pref = payload["local_api_enabled_pref"]
    pref_text = "unset" if pref is None else ("true" if pref else "false")
    location = payload["prefs_file"] or "prefs.js not found — has Zotero been started once?"
    print(f"local API pref: {pref_text} ({location})")
    if payload["api_running"]:
        print("local API: running (status=%s, Zotero %s, API v%s, schema %s)" % (
            payload["api_status"], payload["zotero_version"],
            payload["api_version"], payload["schema_version"]))
    else:
        reason = payload["api_error"] or f"status={payload['api_status']}"
        print(f"local API: not running ({reason}) — start Zotero Desktop; "
              "if the pref above is false, run `enable --restart`")
    if payload["connector_running"]:
        print(f"connector: running (status={payload['connector_status']})")
    else:
        reason = payload["connector_error"] or f"status={payload['connector_status']}"
        print(f"connector: not reachable ({reason}) — Zotero Desktop must be running")
    bbt = payload.get("better_bibtex") or {}
    if bbt.get("available"):
        print("better-bibtex: available (cayw probe ready) — cite/bbt-citekeys "
              "prefer BBT stable citekeys")
    else:
        reason = bbt.get("error") or f"status={bbt.get('status')}"
        print("better-bibtex: not available (%s) — cite falls back to Zotero's "
              "own BibTeX export keys" % reason)
    auth = payload.get("write_auth") or {}
    if auth.get("authorized"):
        match = auth.get("server_id_match")
        match_text = "" if match is None else (
            ", server id matches" if match else
            ", SERVER ID MISMATCH — re-run `authorize`")
        print("write auth: authorized (app %s, at %s%s) — %s"
              % (auth.get("app_name"), auth.get("authorized_at"),
                 match_text, auth.get("file")))
    elif auth.get("permission_detail"):
        print("write auth: credential file problem — %s; fix the permissions "
              "or re-run `authorize` (%s)"
              % (auth["permission_detail"], auth.get("file")))
    elif auth.get("exists"):
        print("write auth: credential file present but invalid — re-run "
              f"`authorize` ({auth.get('file')})")
    else:
        print("write auth: not authorized — run `authorize` to unlock write "
              "commands (a Zotero dialog will ask you to click Allow)")


def _set_local_api_pref(args, enabled: bool) -> None:
    """Shared body of `enable` / `disable`: maybe rewrite prefs.js, maybe restart.

    When prefs.js is already in the requested state nothing is rewritten and
    no backup appears; a restart still happens if it was asked for. When the
    file must change *and* Zotero is to be restarted the order is fixed —
    quit, wait for the shutdown, write, relaunch, wait for the API — because
    a running Zotero flushes prefs.js as it exits and would otherwise
    overwrite the new value.
    """
    _, prefs_path = locate_zotero_profile()
    if prefs_path is None:
        raise SystemExit(
            "Could not locate a Zotero prefs.js. Start Zotero Desktop once so "
            "it creates a profile, then retry this command.")
    current = read_local_api_pref(prefs_path)
    changed = current != enabled
    restart_requested = bool(args.restart)
    backup = None
    restarted = False
    api_ready = None
    if changed:
        if restart_requested:
            _quit_zotero()
            if not _wait_until_api_down():
                raise SystemExit(
                    "Zotero did not shut down within %.0f s, so prefs.js was left "
                    "untouched (editing it under a running Zotero means its "
                    "shutdown flush overwrites the change). Quit Zotero manually, "
                    "then re-run with --restart." % API_DOWN_TIMEOUT)
        backup = write_local_api_pref(prefs_path, enabled)
        if restart_requested:
            launched = _launch_zotero()
            if launched and enabled:
                api_ready = wait_until_api_ready()
            elif enabled:
                api_ready = False
            restarted = bool(launched and api_ready is not False)
    elif restart_requested:
        outcome = restart_zotero(wait_for_api=enabled)
        restarted = outcome["restarted"]
        api_ready = outcome["api_ready"]
    emit_json({
        "enabled": enabled,
        "changed": changed,
        "previous": current,
        "backup": str(backup) if backup else None,
        "restart_requested": restart_requested,
        "restarted": restarted,
        "api_ready": api_ready,
        "status": gather_status(),
    })


def cmd_enable(args) -> None:
    _set_local_api_pref(args, True)


def cmd_disable(args) -> None:
    _set_local_api_pref(args, False)


def cmd_restart(args) -> None:
    outcome = restart_zotero(wait_for_api=True)
    emit_json(outcome)
    if not outcome["restarted"]:
        print("Zotero could not be restarted end-to-end on this platform "
              "(quit=%s, shutdown=%s, launched=%s, api_ready=%s) — quit and "
              "reopen Zotero manually, then check `status`."
              % (outcome["quit"], outcome["shutdown"], outcome["launched"],
                 outcome["api_ready"]), file=sys.stderr)
        sys.exit(1)


def cmd_probe(args) -> None:
    records = []
    for label, path in PROBE_ENDPOINTS:
        result = api_get(path)
        record = {
            "label": label,
            "path": path,
            "status": result.status,
            "content_type": result.header("Content-Type"),
            "total": result.int_header("Total-Results"),
            "summary": summarize_response_for_probe(result),
        }
        records.append(record)
        if not args.json:
            status_text = "ERR" if result.status is None else str(result.status)
            print("%3s %-18s %-45s total=%s %s" % (
                status_text, label, path, record["total"],
                render_probe_summary(record["summary"])))
    if args.json:
        emit_json(records)


def cmd_inventory(args) -> None:
    path = USER_ITEMS if args.include_children else USER_ITEMS_TOP
    query = urlparse.urlencode(_range_params(args, {"sort": "title", "direction": "asc"}))
    items = require_json(f"GET {path}", api_get(f"{path}?{query}"))
    print_items(items, args.json)


def cmd_collections(args) -> None:
    rows = [summarize_collection(c)
            for c in require_json(f"GET {USER_COLLECTIONS}", api_get(USER_COLLECTIONS))]
    if args.json:
        emit_json(rows)
        return
    for row in rows:
        line = "%-10s %s" % (str(row["key"] or ""), row["name"] or "")
        if row["parentCollection"]:
            line += f" parent={row['parentCollection']}"
        print(line)


def cmd_tags(args) -> None:
    rows = [summarize_tag(t) for t in require_json(f"GET {USER_TAGS}", api_get(USER_TAGS))]
    if args.json:
        emit_json(rows)
        return
    for row in rows:
        print(f"{row['tag']} ({row['numItems']})")


def cmd_groups(args) -> None:
    rows = [summarize_group(g) for g in require_json(f"GET {USER_GROUPS}", api_get(USER_GROUPS))]
    if args.json:
        emit_json(rows)
        return
    for row in rows:
        print("%10s %-12s %s" % (str(row["id"]), str(row["type"] or ""), row["name"] or ""))


def summarize_search(raw: dict) -> dict:
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    conditions = data.get("conditions")
    if not isinstance(conditions, list):
        conditions = []
    return {
        "key": raw.get("key"),
        "name": data.get("name") or raw.get("name"),
        "matchMode": data.get("matchMode"),
        "conditions": [condition for condition in conditions
                       if isinstance(condition, dict)],
        "version": raw.get("version", data.get("version")),
    }


def _format_search_condition(condition: dict) -> str:
    return "%s %s %s" % (condition.get("condition", "?"),
                         condition.get("operator", "?"),
                         json.dumps(condition.get("value", ""), ensure_ascii=False))


def cmd_searches(args) -> None:
    rows = [summarize_search(s)
            for s in require_json(f"GET {USER_SEARCHES}", api_get(USER_SEARCHES))]
    if args.json:
        emit_json(rows)
        return
    if not rows:
        print("0 saved searches (create one in the Zotero UI to use it here)")
        return
    for row in rows:
        line = "%-10s %s" % (str(row["key"] or ""), row["name"] or "")
        if row.get("matchMode"):
            line += "  [match %s]" % row["matchMode"]
        print(line)
        for condition in row["conditions"]:
            print("    %s" % _format_search_condition(condition))
    print("run one with: search --saved <key>")


def _search_result_items(args) -> list:
    """Items for `search`: a quicksearch query or a saved search execution."""
    if args.saved:
        if args.query:
            raise SystemExit("Pass either a search query or --saved, not both.")
        path = "%s/%s/items" % (USER_SEARCHES,
                                urlparse.quote(args.saved.strip(), safe=""))
        query = urlparse.urlencode(_range_params(args))
        return require_json(f"GET {path} (execute saved search)",
                            api_get(path + ("?" + query if query else "")))
    if not args.query:
        raise SystemExit("A search query (or --saved <key>) is required; "
                         "`searches` lists the saved searches.")
    query = urlparse.urlencode(_range_params(args, {"q": args.query}))
    return require_json(f"GET {USER_ITEMS_TOP}", api_get(f"{USER_ITEMS_TOP}?{query}"))


def cmd_search(args) -> None:
    items = _search_result_items(args)
    rows = [summarize_item(item) for item in items]
    if args.with_bibtex_keys:
        # One format=csljson request (per 50 items) instead of one BibTeX
        # export per item; unresolved titles fall back to that older path.
        annotate_rows_with_bibtex_keys(rows)
    if args.json:
        emit_json(rows)
        return
    for row in rows:
        suffix = ""
        if args.with_bibtex_keys:
            key = row.get("bibtexKey")
            suffix = f"  bibtex={key}" if key else "  bibtex=?"
        print(format_item_line(row, suffix))


def cmd_export_bibtex(args) -> None:
    if args.item_key:
        text = export_item_bibtex(args.item_key)
    else:
        text = export_library_bibtex(args.include_children)
    if not args.out:
        sys.stdout.write(text)
        return
    path = expand_path(args.out)
    write_text_file(path, text)
    emit_json({
        "path": str(path),
        "bytes": len(text.encode("utf-8")),
        "bibtex_entries": count_bibtex_entries(text),
    })


def cmd_sync_bib(args) -> None:
    text = export_library_bibtex(args.include_children)
    path = expand_path(args.out)
    write_text_file(path, text)
    emit_json({"path": str(path), "entries": count_bibtex_entries(text)})


def cmd_export_csljson(args) -> None:
    """Export top-level items as CSL JSON (structured, with citation keys)."""
    if args.collection:
        path = ("%s/%s/items/top" % (USER_COLLECTIONS,
                                     urlparse.quote(args.collection.strip(), safe="")))
    else:
        path = USER_ITEMS_TOP
    params = {}
    if args.limit:
        params["limit"] = args.limit
    csl_items = fetch_csljson(path, params)
    text = json.dumps(csl_items, indent=2, ensure_ascii=False) + "\n"
    if not args.out:
        sys.stdout.write(text)
        return
    path_out = expand_path(args.out)
    write_text_file(path_out, text)
    emit_json({
        "path": str(path_out),
        "items": len(csl_items),
        "with_citation_key": sum(1 for c in csl_items if c.get("citation-key")),
        "bytes": len(text.encode("utf-8")),
    })


def cmd_citations(args) -> None:
    query = urlparse.urlencode({"include": "data,citation", "style": args.style})
    items = require_json(f"GET {USER_ITEMS_TOP}", api_get(f"{USER_ITEMS_TOP}?{query}"))
    rows = []
    for item in items:
        row = summarize_item(item)
        row["citation"] = str(item.get("citation") or "").strip()
        rows.append(row)
    if args.json:
        emit_json(rows)
        return
    for row in rows:
        print(f"{row['key']} {row['citation']}")


def cmd_children(args) -> None:
    path = f"{USER_ITEMS}/{urlparse.quote(args.item_key, safe='')}/children"
    items = require_json(f"GET {path}", api_get(path))
    print_items(items, args.json)


def cmd_fulltext(args) -> None:
    path = f"{USER_ITEMS}/{urlparse.quote(args.attachment_key, safe='')}/fulltext"
    result = require_ok(f"GET {path}", api_get(path))
    parsed = None
    try:
        parsed = json.loads(result.text)
    except ValueError:
        pass
    if isinstance(parsed, dict):
        content = parsed.get("content")
        indexed_pages = parsed.get("indexedPages")
        total_pages = parsed.get("totalPages")
    else:
        content = str(parsed) if parsed is not None else result.text
        indexed_pages = total_pages = None
    if not isinstance(content, str):
        content = str(content)
    if args.out:
        path_out = expand_path(args.out)
        write_text_file(path_out, content)
        emit_json({
            "path": str(path_out),
            "chars": len(content),
            "indexedPages": indexed_pages,
            "totalPages": total_pages,
        })
    else:
        sys.stdout.write(content)


def cmd_file_url(args) -> None:
    path = f"{USER_ITEMS}/{urlparse.quote(args.attachment_key, safe='')}/file/view/url"
    result = require_ok(f"GET {path}", api_get(path))
    print(result.text.strip())


# ---------------------------------------------------------------------------
# PDF annotations (itemType=annotation child items)
# ---------------------------------------------------------------------------

def summarize_annotation(raw: dict, parents: dict) -> dict:
    """Compact annotation summary; *parents* maps attachment key -> (item, title)."""
    attachment_key = _field(raw, "parentItem")
    parent_key, parent_title = parents.get(attachment_key, (None, None))
    tags = [entry.get("tag") for entry in (_field(raw, "tags") or [])
            if isinstance(entry, dict) and entry.get("tag")]
    return {
        "key": raw.get("key"),
        "type": _field(raw, "annotationType"),
        "color": _field(raw, "annotationColor"),
        "page": _field(raw, "annotationPageLabel"),
        "text": _field(raw, "annotationText"),
        "comment": _field(raw, "annotationComment"),
        "tags": tags,
        "attachment": attachment_key,
        "parentItem": parent_key,
        "parentTitle": parent_title,
    }


def _annotation_parent_map(attachment_keys) -> dict:
    """Map attachment key -> (parent item key, parent title) via two batches."""
    parents = {}
    attachments = fetch_items_by_keys(attachment_keys)
    top_keys = set()
    for attachment_key, attachment in attachments.items():
        top_key = _field(attachment, "parentItem")
        parents[attachment_key] = (top_key, None)
        if top_key:
            top_keys.add(top_key)
    tops = fetch_items_by_keys(top_keys)
    for attachment_key, (top_key, _) in list(parents.items()):
        top_item = tops.get(top_key) if top_key else None
        parents[attachment_key] = (top_key,
                                   _field(top_item, "title") if top_item else None)
    return parents


def cmd_annotations(args) -> None:
    parents = {}
    if args.item:
        key = args.item.strip()
        item_path = "%s/%s" % (USER_ITEMS, urlparse.quote(key, safe=""))
        item = require_json(f"GET {item_path}", api_get(item_path))
        item_title = _field(item, "title")
        # Defensive: map the item key too, in case an annotation hangs
        # directly off the regular item instead of an attachment.
        parents[key] = (key, item_title)
        children = require_json(f"GET {item_path}/children", api_get(item_path + "/children"))
        annotations = [child for child in children
                       if _field(child, "itemType") == ANNOTATION_ITEM_TYPE]
        for child in children:
            if _field(child, "itemType") != "attachment":
                continue
            attachment_key = child.get("key")
            parents[attachment_key] = (key, item_title)
            att_path = "%s/%s/children" % (USER_ITEMS,
                                           urlparse.quote(attachment_key, safe=""))
            att_children = require_json(f"GET {att_path}", api_get(att_path))
            annotations.extend(child2 for child2 in att_children
                               if _field(child2, "itemType") == ANNOTATION_ITEM_TYPE)
        scope = "item %s (%s)" % (key, item_title or "no title")
    else:
        if args.collection:
            path = "%s/%s/items" % (USER_COLLECTIONS,
                                    urlparse.quote(args.collection.strip(), safe=""))
            scope = "collection %s" % args.collection.strip()
        else:
            path = USER_ITEMS
            scope = "the whole library"
        params = {"itemType": ANNOTATION_ITEM_TYPE}
        if args.tag:
            params["tag"] = args.tag
        if args.limit:
            params["limit"] = args.limit
        annotations = require_json(f"GET {path}",
                                   api_get(f"{path}?{urlparse.urlencode(params)}"))
        attachment_keys = sorted({_field(a, "parentItem") for a in annotations
                                  if _field(a, "parentItem")})
        parents = _annotation_parent_map(attachment_keys)

    if args.type:
        wanted = args.type.strip().lower()
        annotations = [a for a in annotations
                       if str(_field(a, "annotationType") or "").lower() == wanted]

    rows = [summarize_annotation(a, parents) for a in annotations]
    if args.json:
        emit_json(rows)
        return
    if not rows:
        print("0 annotation items in %s — PDF highlights/notes appear here "
              "once they are made in the Zotero reader" % scope)
        return
    for row in rows:
        text = re.sub(r"\s+", " ", str(row["text"] or row["comment"] or "")).strip()
        if len(text) > 72:
            text = text[:71] + "…"
        print("%-10s %-10s p.%-5s %-8s %s" % (
            str(row["key"] or ""), str(row["type"] or ""),
            str(row["page"] or "-"), str(row["color"] or ""), text))
        if row["parentItem"]:
            print("           parent=%s %s" % (row["parentItem"],
                                               row["parentTitle"] or ""))


def _locate_item_for_cite(args) -> dict:
    """Resolve the cite target from --item-key or --query (first match)."""
    if args.item_key:
        path = f"{USER_ITEMS}/{urlparse.quote(args.item_key, safe='')}"
        return require_json(f"GET {path}", api_get(path))
    query = urlparse.urlencode({"q": args.query})
    items = require_json(f"GET {USER_ITEMS_TOP}", api_get(f"{USER_ITEMS_TOP}?{query}"))
    if not items:
        raise SystemExit(f"No top-level Zotero items matched query: {args.query}")
    chosen = summarize_item(items[0])
    if len(items) > 1:
        print(f"[warning] {len(items)} items matched {args.query!r}; "
              f"using {chosen['key']} ({chosen['title']})", file=sys.stderr)
    return items[0]


def rename_first_bibtex_key(entry_text: str, new_key: str) -> str:
    """Replace the citation key of the first ``@type{key,`` line in place."""
    match = _BIBTEX_ENTRY_RE.search(entry_text)
    if not match:
        return entry_text
    renamed = (entry_text[match.start():match.start(1)] + new_key
               + entry_text[match.end(1):match.end()])
    return entry_text[:match.start()] + renamed + entry_text[match.end():]


def resolve_citation_entry(item_key: str, title, use_bbt: bool = True):
    """Pick the citation key and .bib entry for one item.

    Returns ``(bibtex_key, entry_text, key_source, entry_source, note)``.
    With Better BibTeX available the key is the BBT citekey (the one the
    user sees in Zotero; the local API's csljson ``citation-key`` carries it
    when BBT is installed) and the entry comes from BBT's json-rpc
    ``item.export``. If that export fails — it needs an open Zotero window —
    the Zotero BibTeX export is used with its entry key renamed to the BBT
    citekey so the .bib stays consistent with the inserted ``\\cite{...}``.
    Without BBT this degrades to Zotero's own export key.
    """
    if use_bbt and bbt_probe()["available"]:
        citekey = citation_key_for_item(item_key, title)
        if citekey:
            entry_text, export_error = bbt_export_bibtex([citekey])
            note = None
            if entry_text is not None:
                if first_bibtex_key(entry_text) == citekey:
                    return (citekey, entry_text, "better-bibtex",
                            "better-bibtex item.export", None)
                note = ("BBT export returned key %r instead of %r; falling "
                        "back to the Zotero export entry (renamed)"
                        % (first_bibtex_key(entry_text), citekey))
            else:
                note = export_error
            stock = export_item_bibtex(item_key)
            stock_key = first_bibtex_key(stock)
            if stock_key == citekey:
                return citekey, stock, "better-bibtex", "zotero-export", note
            if stock_key:
                return (citekey, rename_first_bibtex_key(stock, citekey),
                        "better-bibtex",
                        "zotero-export (entry key renamed to the BBT citekey)",
                        note)
            return None, stock, "better-bibtex", "zotero-export", note
    entry_text = export_item_bibtex(item_key)
    return (first_bibtex_key(entry_text), entry_text,
            "zotero-bibtex-export", "zotero-export", None)


def cmd_cite(args) -> None:
    # Validate both local destinations before changing either file.
    bib_path = expand_path(args.bib)
    target = expand_path(args.tex if args.tex is not None else args.markdown)
    if bib_path.resolve() == target.resolve():
        raise SystemExit("The bibliography and draft must be different files")
    for path in (bib_path, target):
        if path.exists() and not path.is_file():
            raise SystemExit(f"Expected a regular file: {path}")
        parent = path.parent
        while not parent.exists() and parent != parent.parent:
            parent = parent.parent
        parent_mode = os.X_OK if path.exists() else os.W_OK | os.X_OK
        if (not parent.is_dir() or not os.access(parent, parent_mode)
                or (path.exists() and not os.access(path, os.W_OK))):
            raise SystemExit(f"Destination is not writable: {path}")
    # newline="" keeps CRLF/LF exactly as stored so the rewrite does not
    # convert the user's draft or .bib to the other style.
    text = read_text_preserving_newlines(target) if target.is_file() else ""
    existing = read_text_preserving_newlines(bib_path) if bib_path.is_file() else ""
    if args.marker is not None and (not args.marker or args.marker not in text):
        raise SystemExit(f"Marker not found in {target}: {args.marker}")
    item = _locate_item_for_cite(args)
    summary = summarize_item(item)
    bibtex_key, entry_text, key_source, entry_source, note = \
        resolve_citation_entry(summary["key"], summary["title"],
                               use_bbt=not args.no_bbt)
    if not bibtex_key:
        raise SystemExit("Could not extract a BibTeX key from Zotero export")
    if note:
        print(f"[warning] {note}", file=sys.stderr)

    entry_added = False
    if not bibtex_key_pattern(bibtex_key).search(existing):
        bib_newline = newline_of(existing)
        entry = with_newlines(entry_text.strip(), bib_newline)
        merged = (with_newlines(existing.rstrip(), bib_newline) + bib_newline * 2
                  + entry + bib_newline) if existing.strip() \
            else entry + bib_newline
        write_text_file(bib_path, merged)
        entry_added = True

    if args.tex is not None:
        citation = "\\cite{%s}" % bibtex_key
    else:
        citation = "[@%s]" % bibtex_key

    draft_newline = newline_of(text)
    if args.marker is not None:
        text = text.replace(args.marker, citation, 1)
    else:
        if text and not text.endswith("\n"):
            text += draft_newline
        text += citation + draft_newline
    try:
        write_text_file(target, text)
    except OSError as exc:
        raise SystemExit("Draft write failed at %s: %s; bibliography entry added: %s. "
                         "Inspect both files before retrying." % (target, exc, entry_added))

    emit_json({
        "item_key": summary["key"],
        "title": summary["title"],
        "bibtex_key": bibtex_key,
        "key_source": key_source,
        "entry_source": entry_source,
        "bib_path": str(bib_path),
        "bib_entry_added": entry_added,
        "edited_file": str(target),
        "inserted": citation,
    })


def cmd_bbt_citekeys(args) -> None:
    """Resolve (and optionally pin) Better BibTeX citekeys for item keys."""
    keys = [key.strip() for key in (args.item or []) if key.strip()]
    if not keys:
        raise SystemExit("Pass at least one --item KEY.")
    bbt = bbt_probe()
    if not bbt["available"]:
        reason = bbt.get("error") or "status=%s" % bbt.get("status")
        raise SystemExit(
            "Better BibTeX is not available (%s; probed %s). Without the "
            "plugin there are no BBT citekeys — `status` shows the BBT "
            "state, and `cite` falls back to Zotero's own export keys."
            % (reason, bbt["probe"]))

    items = fetch_items_by_keys(keys)
    by_title = citation_keys_by_title(keys)
    results = []
    for key in keys:
        item = items.get(key)
        title = _field(item, "title")
        citekey = by_title.get(title) if isinstance(title, str) else None
        row = {"item": key, "title": title, "citekey": citekey,
               "resolved": bool(citekey)}
        if item is None:
            row["detail"] = "item key not found in the local library"
        elif not citekey:
            row["detail"] = ("no citation key mapped (title missing or "
                             "ambiguous in the CSL JSON response)")
        results.append(row)

    # Optional read-only verification through BBT's own export. Never a hard
    # failure: item.export needs an open Zotero window and can be down even
    # though the citekeys themselves (from the csljson citation-key, which
    # BBT keeps in sync) are valid.
    verification = {"method": "json-rpc item.export", "verified": [], "error": None}
    citekeys = [row["citekey"] for row in results if row["citekey"]]
    if citekeys:
        entry_text, export_error = bbt_export_bibtex(citekeys)
        if entry_text is None:
            verification["error"] = export_error
        else:
            found = set(_BIBTEX_ENTRY_RE.findall(entry_text))
            verification["verified"] = [ck for ck in citekeys if ck in found]

    pinned, failed = [], []
    if args.pin:
        targets = [row for row in results if row["citekey"]]
        if not targets:
            raise SystemExit("Nothing to pin: no citekeys were resolved.")
        require_write_auth()
        lines = ["pin %d citekey(s) by writing a '%s: <key>' line into each "
                 "item's Extra field (PATCH %s/<KEY>)"
                 % (len(targets), BBT_PIN_LABEL, USER_ITEMS)]
        if verification.get("error"):
            lines.append("note: BBT export verification was unavailable (%s); "
                         "the keys come from the csljson citation-key"
                         % verification["error"])
        for row in targets:
            lines.append("item %s -> %s" % (row["item"], row["citekey"]))
        print_planned_change(lines)
        if not args.yes:
            refuse_without_yes("pin the citekeys")
        # One failed PATCH must not erase the progress made before it: every
        # item is attempted, and the outcome lists what was and was not done.
        for row in targets:
            error = _pin_citekey(row["item"], row["citekey"])
            if error is None:
                pinned.append(row["item"])
                row["pinned"] = True
            else:
                failed.append({"item": row["item"], "citekey": row["citekey"],
                               "error": error})
                row["pinned"] = False
                row["pin_error"] = error

    if args.json:
        emit_json({"bbt": bbt, "results": results,
                   "verification": verification, "pinned": pinned,
                   "failed": failed})
    else:
        print("better-bibtex: available (cayw probe ready)")
        for row in results:
            if row["citekey"]:
                flags = ""
                if row["citekey"] in verification.get("verified", []):
                    flags += " verified"
                if row.get("pinned"):
                    flags += " pinned"
                print("%-10s %s%s" % (row["item"], row["citekey"], flags))
            else:
                print("%-10s ? (%s)" % (row["item"], row.get("detail", "unresolved")))
    if verification.get("error"):
        print("[warning] %s" % verification["error"], file=sys.stderr)
        print("          (keys still come from the csljson citation-key, "
              "which equals the BBT key while the plugin is installed)",
              file=sys.stderr)
    for entry in failed:
        print("[warning] pin failed for %s -> %s: %s"
              % (entry["item"], entry["citekey"], entry["error"]), file=sys.stderr)
    if failed:
        return 1
    return None


def _exit_message(exc: SystemExit) -> str:
    """Text of a SystemExit raised by the require_* helpers."""
    code = exc.code
    if isinstance(code, str) and code.strip():
        return code
    return "exited with code %s" % (code,)


def cmd_selected_target(args) -> None:
    result = http_request("POST", "/connector/getSelectedCollection", json_body={})
    require_ok("POST /connector/getSelectedCollection", result)
    payload = parse_json_body(result)
    if args.json:
        emit_json(payload)
    elif isinstance(payload, str):
        print(payload)
    else:
        print(json.dumps(payload, ensure_ascii=False))


def _run_import(format_label: str, args) -> None:
    if not args.yes:
        raise SystemExit(
            f"Refusing to import {format_label} without confirmation: this "
            "writes records into the Zotero library/collection currently "
            "selected in the Zotero UI. Confirm the exact records and target "
            "with the user (see `selected-target`), then re-run with --yes.")
    if args.file is not None:
        source = expand_path(args.file)
        text = read_text_or_exit(source, "%s records" % format_label)
    else:
        text = args.text
    if not text.strip():
        raise SystemExit(f"Nothing to import: the {format_label} input is empty.")

    session = args.session or (IMPORT_SESSION_PREFIX + uuid.uuid4().hex)
    query = urlparse.urlencode({"session": session})
    result = http_request("POST", f"/connector/import?{query}", body=text,
                          content_type="text/plain")
    require_ok("POST /connector/import", result)
    emit_json({
        "status": result.status,
        "session": session,
        "response": parse_json_body(result),
    })


def cmd_import_bibtex(args) -> None:
    _run_import("BibTeX", args)


def cmd_import_ris(args) -> None:
    _run_import("RIS", args)


# ---------------------------------------------------------------------------
# Write path: authorization + local-API CRUD (all --yes gated)
# ---------------------------------------------------------------------------

def print_planned_change(lines) -> None:
    """Print the human-readable change summary shown before any write."""
    print("Planned change:", file=sys.stderr)
    for line in lines:
        print("  " + line, file=sys.stderr)


def refuse_without_yes(noun: str) -> None:
    """Exit 1 with the same gate message style as the import commands."""
    raise SystemExit(
        "Refusing to %s without confirmation: this writes to the Zotero "
        "library. Confirm the planned change above with the user, then "
        "re-run with --yes." % noun)


def parse_json_or_exit(text: str, flag: str):
    """Parse a JSON command-line/file argument, or exit naming *flag*."""
    try:
        return json.loads(text)
    except ValueError as exc:
        raise SystemExit("%s is not valid JSON: %s" % (flag, exc))


def _parse_tags_argument(text: str):
    tags = [part.strip() for part in (text or "").split(",")]
    return [tag for tag in tags if tag]


def _normalize_tags(value):
    """Coerce ``["a"]`` / ``[{"tag": "a"}]`` lists to ``[{"tag": str}]``."""
    if not isinstance(value, list):
        return []
    tags = []
    for entry in value:
        name = (str(entry.get("tag") or "").strip()
                if isinstance(entry, dict) else str(entry).strip())
        if name:
            tags.append({"tag": name})
    return tags


# Shared tails of the local-API write commands ----------------------------

def _version_headers(obj) -> dict:
    """``If-Unmodified-Since-Version`` for a read item/collection (or ``{}`)."""
    version = obj.get("version") if isinstance(obj, dict) else None
    return {"If-Unmodified-Since-Version": str(version)} if version else {}


def _patch_with_version_guard(path: str, changes: dict) -> HttpResult:
    """GET *path*, then PATCH *changes* under the version just read."""
    current = require_json("GET %s" % path, api_get(path))
    result = api_write("PATCH", path, json_body=changes,
                       extra_headers=_version_headers(current))
    return require_write_ok("PATCH %s" % path, result)


def _new_version(result: HttpResult):
    """Version reported by a PATCH/PUT response body or header."""
    payload = parse_json_body(result)
    version = payload.get("version") if isinstance(payload, dict) else None
    return version if version is not None else result.int_header("Last-Modified-Version")


def _delete_with_path(path: str) -> HttpResult:
    """Authorized DELETE of *path* (always to the Zotero trash)."""
    result = api_write("DELETE", path)
    return require_write_ok("DELETE %s" % path, result)


def _created_key(payload):
    """Key of the first ``successful`` entry of a write-array response."""
    successful = payload.get("successful") if isinstance(payload, dict) else None
    if isinstance(successful, dict) and successful:
        first = next(iter(successful.values()))
        if isinstance(first, dict):
            return first.get("key") or (first.get("data") or {}).get("key")
    return None


def _reject_failed_objects(payload, what: str) -> None:
    """Exit when a write-array response reports per-object failures."""
    failed = payload.get("failed") if isinstance(payload, dict) else None
    if failed:
        raise SystemExit("%s reported failures: %s"
                         % (what, json.dumps(failed, ensure_ascii=False)[:ERROR_SNIPPET_CHARS]))


def _pin_citekey(item_key: str, citekey: str):
    """PATCH the ``Citation Key: <citekey>`` line into one item's Extra.

    Returns None on success, otherwise the error text — so a multi-item pin
    can report exactly what was and was not done instead of aborting
    mid-loop.
    """
    path = "%s/%s" % (USER_ITEMS, urlparse.quote(item_key, safe=""))
    try:
        current = require_json("GET %s" % path, api_get(path))
        data = current.get("data") if isinstance(current, dict) else None
        if not isinstance(data, dict):
            return "could not read item %s — is it a valid item key?" % item_key
        new_extra = pinned_extra_text(str(data.get("extra") or ""), citekey)
        result = api_write("PATCH", path, json_body={"extra": new_extra},
                           extra_headers=_version_headers(current))
        require_write_ok("PATCH %s (pin)" % path, result)
    except SystemExit as exc:
        return _exit_message(exc)
    return None


def cmd_authorize(args) -> None:
    """Run the local-API authorization handshake and store the key."""
    root = api_get("/api/")
    if root.status is None:
        raise SystemExit("authorize failed: status=None detail=%s — %s"
                         % (root.error or "connection failed", CONNECTION_HINT))
    server_id = root.header("Zotero-Server-ID")
    if not server_id:
        raise SystemExit(
            "authorize failed: the local API returned no Zotero-Server-ID "
            "header (Zotero versions before 10 have no write API)")
    print("Requesting write authorization from Zotero (server %s, app %r)."
          % (server_id, args.app_name))
    print(">>> PLEASE SWITCH TO THE ZOTERO WINDOW NOW: an authorization "
          "dialog will pop up and wait — click 'Allow' or 'Always Allow' "
          "there. <<<")
    print("(Waiting up to %d seconds for your click...)"
          % int(AUTHORIZE_TIMEOUT))
    result = http_request("POST", AUTHORIZE_PATH,
                          json_body={"appName": args.app_name},
                          extra_headers={"Zotero-Server-ID": server_id},
                          timeout=AUTHORIZE_TIMEOUT)
    if result.status == 429:
        retry = result.header("Retry-After")
        raise SystemExit(
            "authorize failed: 429 rate-limited (the dialog endpoint is "
            "capped at 5 requests/min); retry after %ss"
            % (retry or "60"))
    require_write_ok("POST %s" % AUTHORIZE_PATH, result)
    payload = require_json("POST %s" % AUTHORIZE_PATH, result)
    key = payload.get("key") if isinstance(payload, dict) else None
    if not key:
        raise SystemExit("authorize failed: response carried no key: %r"
                         % str(payload)[:ERROR_SNIPPET_CHARS])
    creds = {
        "schema": 1,
        "server_id": server_id,
        "api_key": str(key),
        "app_name": args.app_name,
        "authorized_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scopes": list(AUTH_SCOPES),
        "remember": bool(payload.get("remember")),
        "base_url": base_url(),
    }
    path = save_auth_credentials(creds)
    emit_json({
        "authorized": True,
        "server_id": server_id,
        "api_key_masked": _mask_key(str(key)),
        "remember": creds["remember"],
        "scopes": creds["scopes"],
        "stored_at": str(path),
        "note": "write commands are unlocked; Zotero's settings can clear "
                "write authorizations later",
    })


def _read_csljson(path_text: str) -> dict:
    if path_text == "-":
        raw = sys.stdin.read()
    else:
        raw = read_text_or_exit(expand_path(path_text), "CSL JSON")
    parsed = parse_json_or_exit(raw, "--from-csljson file")
    if isinstance(parsed, list):
        if not parsed:
            raise SystemExit("The CSL JSON input is an empty array.")
        if len(parsed) > 1:
            print("[warning] CSL JSON held %d objects; using the first "
                  "(CSL splits one work across related objects)" % len(parsed),
                  file=sys.stderr)
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise SystemExit("--from-csljson must hold a JSON object (or an array of them)")
    return parsed


def _build_item_payload(args):
    """Assemble the Zotero item JSON from --fields/--from-csljson/--type.

    Returns ``(item, unmapped_csl_keys)``.
    """
    unmapped = []
    if args.from_csljson:
        item, unmapped = csl_to_zotero_item(_read_csljson(args.from_csljson))
    else:
        item = {}
    if args.fields:
        overlay = parse_json_or_exit(args.fields, "--fields")
        if not isinstance(overlay, dict):
            raise SystemExit("--fields must be a JSON object")
        item.update(overlay)
    if args.type:
        item["itemType"] = args.type
    if not str(item.get("itemType") or "").strip():
        raise SystemExit(
            "itemType is required: pass --type (or itemType inside "
            "--fields, or use --from-csljson)")
    if not str(item.get("title") or "").strip():
        raise SystemExit("title is required: include it in --fields "
                         "(or a title in the CSL JSON)")
    tags = _normalize_tags(item.get("tags"))
    for tag in _parse_tags_argument(args.tags):
        if all(existing["tag"] != tag for existing in tags):
            tags.append({"tag": tag})
    if tags:
        item["tags"] = tags
    if args.collection:
        item["collections"] = [args.collection.strip()]
    return item, unmapped


def cmd_item_create(args) -> None:
    item, unmapped = _build_item_payload(args)
    require_write_auth()
    lines = [
        "create 1 item (POST %s)" % USER_ITEMS,
        "itemType: %s" % item["itemType"],
        "title: %s" % item["title"],
    ]
    if item.get("collections"):
        lines.append("collections: %s" % ", ".join(item["collections"]))
    tags = [entry["tag"] for entry in item.get("tags", [])]
    if tags:
        lines.append("tags: %s" % ", ".join(tags))
    if unmapped:
        lines.append("unmapped CSL fields ignored: %s" % ", ".join(unmapped))
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("create an item")
    result = api_write("POST", USER_ITEMS, json_body=[item])
    require_write_ok("POST %s" % USER_ITEMS, result)
    payload = parse_json_body(result)
    created_key = _created_key(payload)
    _reject_failed_objects(payload, "Item creation")
    emit_json({
        "created": True,
        "key": created_key,
        "itemType": item["itemType"],
        "title": item["title"],
        "collections": item.get("collections", []),
        "tags": [entry["tag"] for entry in item.get("tags", [])],
        "response": payload,
    })


def cmd_item_update(args) -> None:
    fields = parse_json_or_exit(args.fields, "--fields")
    if not isinstance(fields, dict) or not fields:
        raise SystemExit("--fields must be a non-empty JSON object of field updates")
    for forbidden in ("itemType", "key", "version"):
        if forbidden in fields:
            raise SystemExit("--fields may not change %s (PATCH merges "
                             "ordinary fields; tags/collections lists are "
                             "replaced wholesale when included)" % forbidden)
    require_write_auth()
    key = args.item.strip()
    path = "%s/%s" % (USER_ITEMS, urlparse.quote(key, safe=""))
    lines = ["update item %s (PATCH %s)" % (key, path)]
    for name in sorted(fields):
        lines.append("%s = %s" % (name, json.dumps(fields[name], ensure_ascii=False)))
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("update the item")
    result = _patch_with_version_guard(path, fields)
    emit_json({"updated": True, "item": key, "version": _new_version(result),
               "status": result.status})


def cmd_item_delete(args) -> None:
    require_write_auth()
    key = args.item.strip()
    path = "%s/%s" % (USER_ITEMS, urlparse.quote(key, safe=""))
    lines = [
        "delete item %s (DELETE %s)" % (key, path),
        "semantics: DELETE always moves the item to the Zotero trash "
        "(recoverable there); the local API has no permanent-delete endpoint",
    ]
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("delete the item")
    result = _delete_with_path(path)
    emit_json({"deleted": True, "item": key, "trashed": True,
               "status": result.status})


def cmd_collection_create(args) -> None:
    name = args.name.strip()
    if not name:
        raise SystemExit("--name must be a non-empty collection name")
    require_write_auth()
    body = [{"name": name}]
    if args.parent:
        body[0]["parentCollection"] = args.parent.strip()
    lines = ["create collection %r (POST %s)" % (name, USER_COLLECTIONS)]
    if args.parent:
        lines.append("parentCollection: %s" % args.parent.strip())
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("create the collection")
    result = api_write("POST", USER_COLLECTIONS, json_body=body)
    require_write_ok("POST %s" % USER_COLLECTIONS, result)
    payload = parse_json_body(result)
    created_key = _created_key(payload)
    _reject_failed_objects(payload, "Collection creation")
    emit_json({"created": True, "key": created_key, "name": name,
               "response": payload})


def cmd_collection_update(args) -> None:
    changes = {}
    if args.name is not None:
        if not args.name.strip():
            raise SystemExit("--name must be a non-empty collection name")
        changes["name"] = args.name.strip()
    if args.no_parent:
        changes["parentCollection"] = False
    elif args.parent:
        changes["parentCollection"] = args.parent.strip()
    if not changes:
        raise SystemExit("Nothing to update: pass --name and/or --parent "
                         "(or --no-parent to move the collection to the top level)")
    require_write_auth()
    key = args.collection.strip()
    path = "%s/%s" % (USER_COLLECTIONS, urlparse.quote(key, safe=""))
    lines = ["update collection %s (PATCH %s)" % (key, path)]
    for name in sorted(changes):
        lines.append("%s = %s" % (name, json.dumps(changes[name])))
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("update the collection")
    result = _patch_with_version_guard(path, changes)
    emit_json({"updated": True, "collection": key, "version": _new_version(result),
               "status": result.status})


def cmd_collection_delete(args) -> None:
    require_write_auth()
    key = args.collection.strip()
    path = "%s/%s" % (USER_COLLECTIONS, urlparse.quote(key, safe=""))
    lines = [
        "delete collection %s (DELETE %s)" % (key, path),
        "semantics: deleted collections sit in the Zotero trash and can be "
        "restored; the items inside are kept in the library",
    ]
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("delete the collection")
    result = _delete_with_path(path)
    emit_json({"deleted": True, "collection": key, "status": result.status})


def cmd_tag_delete(args) -> None:
    tag = args.tag.strip()
    if not tag:
        raise SystemExit("--tag must be a non-empty tag name")
    require_write_auth()
    key = args.item.strip()
    path = "%s/%s" % (USER_ITEMS, urlparse.quote(key, safe=""))
    lines = [
        "remove tag %r from item %s (PATCH %s with the remaining tag list)"
        % (tag, key, path),
        "note: only this item is touched — the library-wide tag stays "
        "(the library-wide DELETE /api/users/0/tags endpoint is not used)",
    ]
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("remove the tag")
    current = require_json("GET %s" % path, api_get(path))
    data = current.get("data") if isinstance(current, dict) else None
    if not isinstance(data, dict):
        raise SystemExit("Could not read item %s — is it a valid item key?" % key)
    current_tags = _normalize_tags(data.get("tags"))
    remaining = [entry for entry in current_tags if entry["tag"] != tag]
    if len(remaining) == len(current_tags):
        raise SystemExit(
            "Item %s has no tag %r (current tags: %s)"
            % (key, tag, ", ".join(entry["tag"] for entry in current_tags) or "none"))
    result = api_write("PATCH", path, json_body={"tags": remaining},
                       extra_headers=_version_headers(current))
    require_write_ok("PATCH %s" % path, result)
    emit_json({"removed": True, "item": key, "tag": tag,
               "remaining_tags": [entry["tag"] for entry in remaining]})


_PAGES_ARG_RE = re.compile(r"^\s*(\d+)(?:\s*/\s*(\d+))?\s*$")


def cmd_set_fulltext(args) -> None:
    """PUT an attachment's full-text index (external/OCR text into Zotero)."""
    if args.text_file is not None:
        text = read_text_or_exit(expand_path(args.text_file), "the full text")
    else:
        text = args.text
    if not text.strip():
        raise SystemExit("Nothing to index: the text input is empty.")
    body = {"content": text}
    if args.pages:
        match = _PAGES_ARG_RE.match(args.pages)
        if not match:
            raise SystemExit('--pages must look like "5" or "5/12" '
                             "(indexedPages[/totalPages])")
        body["indexedPages"] = int(match.group(1))
        if match.group(2):
            body["totalPages"] = int(match.group(2))
        if ("totalPages" in body
                and body["indexedPages"] > body["totalPages"]):
            raise SystemExit("--pages: indexedPages (%d) cannot exceed "
                             "totalPages (%d)"
                             % (body["indexedPages"], body["totalPages"]))
    require_write_auth()
    key = args.item.strip()
    path = "%s/%s/fulltext" % (USER_ITEMS, urlparse.quote(key, safe=""))
    lines = [
        "set the full-text index of attachment %s (PUT %s)" % (key, path),
        "content: %d chars of text" % len(text),
    ]
    if "indexedPages" in body:
        pages = "indexedPages=%d" % body["indexedPages"]
        if "totalPages" in body:
            pages += ", totalPages=%d" % body["totalPages"]
        lines.append("pages: %s" % pages)
    lines.append(
        "semantics: overwrites Zotero's derived full-text index for this "
        "attachment (e.g. with OCR text extracted outside Zotero); this "
        "changes what q= full-text search covers, not the file itself, and "
        "Zotero can reindex the attachment again later")
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("set the full-text index")
    result = api_write("PUT", path, json_body=body)
    require_write_ok("PUT %s" % path, result)
    emit_json({
        "updated": True,
        "item": key,
        "chars": len(text),
        "indexedPages": body.get("indexedPages"),
        "totalPages": body.get("totalPages"),
        "status": result.status,
        "version": result.int_header("Last-Modified-Version"),
    })


# ---------------------------------------------------------------------------
# Web capture: connector detect / saveItems / updateSession
# ---------------------------------------------------------------------------

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def _title_from_html(html: str, uri: str) -> str:
    match = _TITLE_RE.search(html or "")
    if match:
        title = re.sub(r"\s+", " ", match.group(1)).strip()
        if title:
            return title
    return uri


def _load_html_argument(args) -> str:
    if args.html_file is not None:
        return read_text_or_exit(expand_path(args.html_file), "HTML")
    return args.html or ""


def cmd_web_detect(args) -> None:
    html = _load_html_argument(args)
    if not html.strip():
        raise SystemExit("Nothing to detect: the HTML input is empty.")
    body = {"uri": args.uri, "html": html}
    if args.cookie:
        body["cookie"] = args.cookie
    result = http_request("POST", "/connector/detect", json_body=body)
    require_ok("POST /connector/detect", result)
    payload = parse_json_body(result)
    if args.json:
        emit_json(payload)
        return
    translators = payload if isinstance(payload, list) else []
    print("translators detected: %d" % len(translators))
    for translator in translators:
        if isinstance(translator, dict):
            print("  %-34s %s" % (str(translator.get("translatorID", "?"))[:34],
                                  translator.get("label", "")))
    if not translators:
        print("no translator matched this page (a later `web-save` would "
              "synthesize a plain webpage item)")


def _walk_connector_targets(nodes):
    """Yield connector target-tree nodes depth-first."""
    for node in nodes if isinstance(nodes, list) else []:
        if isinstance(node, dict):
            yield node
            for child in _walk_connector_targets(
                    node.get("targets") or node.get("children")):
                yield child


def _resolve_connector_target_info(needle: str) -> dict:
    """Map a collection key / exact name / target id to a connector treeViewID."""
    result = http_request("POST", "/connector/getSelectedCollection", json_body={})
    require_ok("POST /connector/getSelectedCollection", result)
    payload = parse_json_body(result)
    roots = payload.get("targets") if isinstance(payload, dict) else None
    nodes = list(_walk_connector_targets(roots))
    # Stable IDs take precedence over names, but duplicated keys/names refuse.
    matches = [node for node in nodes if needle == node.get("id")]
    if not matches:
        matches = [node for node in nodes if needle == node.get("collectionKey")]
    if not matches:
        matches = [node for node in nodes if needle == node.get("name")]
    unique = {node.get("id"): node for node in matches if node.get("id")}
    if len(unique) == 1:
        return next(iter(unique.values()))
    if len(unique) > 1:
        candidates = [{key: node.get(key) for key in
                       ("id", "name", "libraryID", "collectionKey")}
                      for node in unique.values()]
        raise SystemExit("Ambiguous --collection %r; choose a target id from: %s"
                         % (needle, json.dumps(candidates, ensure_ascii=False)))
    available = ["%s (%s)" % (node.get("id"), node.get("name"))
                 for node in _walk_connector_targets(roots)][:20]
    raise SystemExit(
        "Could not map --collection %r to a connector target. Pass a target "
        "id (e.g. C23) or an exact collection name from `selected-target`; "
                      "first targets: %s" % (needle, "; ".join(available) or "none returned"))


def _selected_connector_target_info() -> dict:
    """Snapshot the current target without treating an opaque ID as proof."""
    result = http_request("POST", "/connector/getSelectedCollection", json_body={})
    payload = parse_json_body(result) if result.ok else None
    if not isinstance(payload, dict):
        return {"target_unresolved": True}
    # The connector reports an internal collection/library ID, not an API key.
    return {key: payload.get(key) for key in
            ("id", "name", "libraryID", "libraryName", "collectionKey", "groupID")}


def _load_items_argument(args):
    """Connector-format items JSON from --items/--items-file, or None."""
    if args.items is not None:
        parsed = parse_json_or_exit(args.items, "--items")
    elif args.items_file is not None:
        parsed = parse_json_or_exit(
            read_text_or_exit(expand_path(args.items_file), "items JSON"),
            "--items-file")
    else:
        return None
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list) or not parsed:
        raise SystemExit("--items/--items-file must be a JSON object or a "
                         "non-empty array of connector item objects")
    for entry in parsed:
        if not isinstance(entry, dict):
            raise SystemExit("each saved item must be a JSON object")
    return parsed


def _web_save_candidates(title, items_path=USER_ITEMS_TOP):
    """Return a complete bounded search, or None if completeness is unknown."""
    if not isinstance(title, str) or not title.strip():
        return None  # nothing to search for, so no baseline can be built
    items, keys = [], set()
    expected_total = version = None
    for page in range(WEB_SAVE_CANDIDATE_PAGE_CEILING):
        start = page * EXPORT_PAGE_SIZE
        query = {"q": title, "sort": "dateAdded", "direction": "asc",
                 "limit": EXPORT_PAGE_SIZE, "start": start}
        result = api_get("%s?%s" % (items_path, urlparse.urlencode(query)),
                         timeout=DIAGNOSTIC_TIMEOUT)
        if not result.ok:
            return None
        try:
            batch = json.loads(result.text)
        except ValueError:
            return None
        if not isinstance(batch, list) or not all(isinstance(item, dict) for item in batch):
            return None
        total = result.int_header("Total-Results")
        current_version = result.header("Last-Modified-Version")
        if page == 0:
            expected_total, version = total, current_version
        elif total != expected_total or current_version != version:
            return None  # library changed mid-search; the baseline is unreliable
        for item in batch:
            key = item.get("key")
            if not isinstance(key, str) or not key or key in keys:
                return None  # missing IDs, overlapping pages, or ignored start
            keys.add(key)
        items.extend(batch)
        if total is not None:
            if len(items) == total:
                return items
            if len(items) > total or len(batch) < EXPORT_PAGE_SIZE:
                return None
        elif len(batch) < EXPORT_PAGE_SIZE:
            return items
    return None  # ceiling reached: never use a partial baseline as evidence


def _verify_web_save(item, before_keys=None, *, target_info=None,
                     items_path=USER_ITEMS_TOP, used_keys=None):
    """Verify a newly observed item, never a pre-existing title match."""
    title = item.get("title")
    if not title:
        return {"verified": False, "detail": "no title available to verify"}
    if before_keys is None:
        return {"verified": False, "detail": "pre-save baseline unavailable; "
                "a title match cannot prove this save completed"}
    used_keys = used_keys if used_keys is not None else set()
    target_key = target_info.get("collectionKey") if target_info else None
    # An opaque connector C-id is not a local API collection key. Do not guess.
    target_known = bool(target_info) and (bool(target_key) or bool(target_info.get("groupID")))
    if target_info and str(target_info.get("id", "")).startswith("C") and not target_key:
        target_known = False
    wanted_tags = {tag["tag"] for tag in _normalize_tags(item.get("tags"))}
    for attempt in range(1, WEB_SAVE_VERIFY_ATTEMPTS + 1):
        matches = []
        for candidate in _web_save_candidates(title, items_path) or []:
            key = candidate.get("key")
            if not key or key in before_keys or key in used_keys:
                continue
            if str(_field(candidate, "title") or "").strip() != str(title).strip():
                continue
            if item.get("url") and _field(candidate, "url") != item["url"]:
                continue
            tags = {tag["tag"] for tag in _normalize_tags(_field(candidate, "tags"))}
            if not wanted_tags.issubset(tags):
                continue
            if target_key and target_key not in (_field(candidate, "collections") or []):
                continue
            matches.append(candidate)
        if len(matches) == 1:
            key = matches[0]["key"]
            used_keys.add(key)
            return {"verified": target_known, "item_observed": True,
                    "method": "new item key + fields read-back", "item_key": key,
                    "target_verified": target_known, "attempt": attempt,
                    "detail": None if target_known else
                    "item observed, but connector target lacks a verifiable library/collection key"}
        if attempt < WEB_SAVE_VERIFY_ATTEMPTS:
            time.sleep(WEB_SAVE_VERIFY_INTERVAL)
    return {"verified": False, "method": "local API read-back",
            "detail": "new item could not be uniquely verified after %d attempts "
                      "(read-back may be unavailable, incomplete, ambiguous, "
                      "or the save may still be in flight)" % WEB_SAVE_VERIFY_ATTEMPTS}


def cmd_web_save(args) -> None:
    html = _load_html_argument(args)
    if not html.strip():
        raise SystemExit("Nothing to save: the HTML input is empty.")
    items = _load_items_argument(args)
    synthesized = False
    if items is None:
        items = [{"itemType": "webpage", "title": _title_from_html(html, args.uri),
                  "url": args.uri, "attachments": [], "tags": []}]
        synthesized = True
    # Verification matches saved items by title, so an untitled --items entry
    # could never be confirmed — refuse it before anything is written.
    for index, item in enumerate(items):
        if not isinstance(item.get("title"), str) or not item["title"].strip():
            raise SystemExit(
                "--items entry %d has no title; web-save verifies saves by "
                "title and refuses to write an item it could not confirm" % index)
    extra_tags = _parse_tags_argument(args.tags)
    for item in items:
        merged = [entry["tag"] for entry in _normalize_tags(item.get("tags"))]
        for tag in extra_tags:
            if tag not in merged:
                merged.append(tag)
        item["tags"] = [{"tag": tag} for tag in merged]
    target_info = (_resolve_connector_target_info(args.collection) if args.collection
                   else _selected_connector_target_info())
    target = target_info["id"] if args.collection else None
    session = args.session or (WEB_SESSION_PREFIX + uuid.uuid4().hex)
    lines = [
        "save %d item(s) from %s via POST /connector/saveItems (session %s)"
        % (len(items), args.uri, session),
        "target: %s" % ("%r -> connector target %s" % (args.collection, target)
                        if target
                        else "whatever is currently selected in the Zotero UI"),
    ]
    for item in items:
        lines.append("item: %s — %s" % (item.get("itemType"), item.get("title")))
    tags_flat = [entry["tag"] for entry in items[0].get("tags", [])]
    if tags_flat:
        lines.append("tags: %s" % ", ".join(tags_flat))
    if synthesized:
        lines.append("note: no --items given — a webpage item is synthesized "
                     "from the page <title>")
    print_planned_change(lines)
    if not args.yes:
        refuse_without_yes("save the page")

    items_path = USER_ITEMS_TOP
    if target_info and target_info.get("groupID"):
        items_path = "/api/groups/%s/items/top" % urlparse.quote(str(target_info["groupID"]), safe="")
    baselines = []
    for item in items:
        candidates = _web_save_candidates(item.get("title"), items_path)
        baselines.append({candidate.get("key") for candidate in candidates}
                         if candidates is not None else None)

    detect = http_request("POST", "/connector/detect",
                          json_body={"uri": args.uri, "html": html})
    translators = parse_json_body(detect) if detect.ok else None
    detected_count = len(translators) if isinstance(translators, list) else None
    if detected_count == 0:
        print("[warning] no translator matched the page; saving the "
              "(synthesized) item as-is", file=sys.stderr)

    result = http_request("POST", "/connector/saveItems",
                          json_body={"sessionID": session, "uri": args.uri,
                                     "items": items})
    if not result.ok:
        # A lost response can follow a completed write. Never suggest a retry.
        emit_json({"status": "unknown", "accepted": None, "saved": False,
                   "retry_safe": False, "session": session, "uri": args.uri,
                   "target": target, "target_applied": None,
                   "stage": "saveItems", "request_status": result.status,
                   "detail": "saveItems was attempted but acceptance was not confirmed; "
                             "inspect Zotero before recovery"})
        return 1

    session_update = None
    if target or extra_tags:
        body = {"sessionID": session}
        if target:
            body["target"] = target
        if extra_tags:
            body["tags"] = extra_tags
        updated = http_request("POST", "/connector/updateSession", json_body=body)
        session_update = {"status": updated.status, "ok": updated.ok}
        if not updated.ok:
            print("[warning] updateSession failed after saveItems was accepted; "
                  "inspect existing items and adjust target/tags in Zotero",
                  file=sys.stderr)

    used_keys = set()
    checks = [_verify_web_save(item, before, target_info=target_info,
                              items_path=items_path, used_keys=used_keys)
              for item, before in zip(items, baselines)]
    verified = all(check["verified"] for check in checks)
    update_ok = session_update is None or session_update["ok"]
    complete = verified and update_ok
    status = "completed" if complete else ("partial" if not update_ok else "unknown")
    verification = {"verified": verified, "items": checks}
    target_applied = (True if all(check.get("target_verified") for check in checks)
                      else None)  # a failed update response alone does not prove non-application
    emit_json({
        "status": status,
        "accepted": True,
        "saved": complete,
        "retry_safe": False,
        "session": session,
        "uri": args.uri,
        "translators_detected": detected_count,
        "synthesized_item": synthesized,
        "target": target,
        "target_applied": target_applied,
        "tags": extra_tags,
        "items": [{"itemType": item.get("itemType"), "title": item.get("title")}
                  for item in items],
        "session_update": session_update,
        "verification": verification,
    })
    return 0 if complete else 1


# ---------------------------------------------------------------------------
# CLI construction
# ---------------------------------------------------------------------------

def _add_children_flag(parser):
    parser.add_argument("--include-children", dest="include_children",
                        action="store_true",
                        help="include child notes/attachments, not just top-level items")
    parser.add_argument("--all", dest="include_children", action="store_true",
                        help=argparse.SUPPRESS)


def _add_json_flag(parser):
    parser.add_argument("--json", action="store_true",
                        help="emit JSON (indent 2) instead of text lines")


def _positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _nonnegative_int(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def _range_params(args, params=None):
    result = dict(params or {})
    if getattr(args, "limit", None) is not None:
        result["limit"] = args.limit
    if getattr(args, "start", 0):
        result["start"] = args.start
    return result


def _add_range_flags(parser):
    parser.add_argument("--limit", type=_positive_int,
                        help="return at most N items (default: full local result set)")
    parser.add_argument("--start", type=_nonnegative_int, default=0,
                        help="skip N results (default: 0)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zotero.py",
        description="Read, search, and export a local Zotero library (BibTeX "
                    "or CSL JSON); list PDF annotations and saved searches; "
                    "insert citations (preferring Better BibTeX citekeys); "
                    "import records via the connector; authorize and perform "
                    "structured writes (items/collections/tags/full-text "
                    "index) via the local API; capture web pages via the "
                    "connector.")
    parser.add_argument(
        "--auth-file", dest="auth_file", default=None,
        help="credential store for the write API key (default: "
             "$ZOTERO_SKILL_AUTH_FILE or ~/.config/zotero-skill/auth.json); "
             "accepted before or after the subcommand")
    commands = parser.add_subparsers(dest="command", metavar="<command>",
                                     required=True)

    # Attached to every subcommand so `--auth-file` also works after the
    # subcommand; SUPPRESS keeps it from clobbering a value parsed earlier.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--auth-file", dest="auth_file",
                        default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    def command(name, help_text, func):
        sub = commands.add_parser(name, help=help_text, description=help_text,
                                  parents=[common])
        sub.set_defaults(func=func)
        # One uniform contract: every subcommand takes --json. Write commands
        # then parse it (instead of failing with usage_error) and main()
        # can read args.json rather than sniffing argv.
        _add_json_flag(sub)
        return sub

    def add_yes_flag(sub, what):
        sub.add_argument("--yes", action="store_true",
                         help="confirm the %s; without this flag the command "
                              "refuses to touch the library" % what)

    command("status", "Check Zotero readiness (never fails "
           "when services are down)", cmd_status)

    for name, help_text, func in (
            ("enable", "Enable the local API pref (backs up prefs.js first)", cmd_enable),
            ("disable", "Disable the local API pref (backs up prefs.js first)", cmd_disable)):
        sub = command(name, help_text, func)
        sub.add_argument("--restart", action="store_true",
                         help="also restart Zotero so the change takes effect")

    command("restart", "Restart Zotero and wait for the local API", cmd_restart)

    command("probe", "Probe every read-only endpoint this tool "
           "uses", cmd_probe)

    sub = command("inventory", "List library items (top-level by default)",
                  cmd_inventory)
    _add_children_flag(sub)
    _add_range_flags(sub)

    command("collections", "List collections", cmd_collections)
    command("tags", "List tags with item counts", cmd_tags)
    command("groups", "List group libraries visible locally",
            cmd_groups)

    command("searches", "List saved searches (key, name, "
            "conditions); run one with `search --saved <key>`",
            cmd_searches)

    sub = command("search", "Search top-level items, or execute a saved "
                  "search (--saved)", cmd_search)
    sub.add_argument("query", nargs="?", default=None,
                     help="text matched against titles, creators, etc. "
                          "(omit when using --saved)")
    sub.add_argument("--saved", metavar="KEY",
                     help="execute this saved search instead of a text query "
                          "(local-API-only capability; `searches` lists keys)")
    sub.add_argument("--with-bibtex-keys", action="store_true",
                     help="also resolve each result's citation key (one "
                          "format=csljson request per 50 items; per-item "
                          "BibTeX export as fallback)")
    _add_range_flags(sub)

    sub = command("export-bibtex", "Export items as BibTeX", cmd_export_bibtex)
    sub.add_argument("--item-key", help="export a single Zotero item key")
    _add_children_flag(sub)
    sub.add_argument("--out", help="write to this file (prints a JSON summary) "
                                   "instead of stdout")

    sub = command("sync-bib", "Overwrite references.bib with a full-library "
                  "BibTeX export", cmd_sync_bib)
    _add_children_flag(sub)
    sub.add_argument("--out", default="references.bib",
                     help="target .bib path (default: references.bib)")

    sub = command("export-csljson", "Export top-level items as CSL JSON "
                  "(structured; each item carries its citation-key)",
                  cmd_export_csljson)
    sub.add_argument("--collection", help="restrict to one collection key")
    sub.add_argument("--limit", type=_positive_int,
                     help="export at most this many items (default: all)")
    sub.add_argument("--out", help="write to this file (prints a JSON summary) "
                                   "instead of stdout")

    sub = command("citations", "Render a formatted citation for every "
                  "top-level item", cmd_citations)
    sub.add_argument("--style", default="apa",
                     help="CSL style id or name (default: apa)")

    sub = command("children", "List notes/attachments attached to an item",
                  cmd_children)
    sub.add_argument("item_key", help="Zotero item key, e.g. PXW99EKT")

    sub = command("fulltext", "Print the indexed full text of an attachment "
                  "(privacy-sensitive)", cmd_fulltext)
    sub.add_argument("attachment_key", help="Zotero attachment item key")
    sub.add_argument("--out", help="save to this file (prints a JSON summary) "
                                   "instead of stdout")

    sub = command("file-url", "Print the local viewer URL of an attachment "
                  "(privacy-sensitive)", cmd_file_url)
    sub.add_argument("attachment_key", help="Zotero attachment item key")

    sub = command("annotations", "List PDF annotation items (highlights, "
                  "notes) with text, color, page, and the parent item",
                  cmd_annotations)
    scope = sub.add_mutually_exclusive_group()
    scope.add_argument("--item", metavar="KEY",
                       help="annotations under one regular item (its "
                            "attachments are walked)")
    scope.add_argument("--collection", metavar="KEY",
                       help="annotations within one collection")
    sub.add_argument("--type", metavar="T",
                     help="filter by annotationType, e.g. highlight, note, "
                          "image, ink, underline (client-side, exact word)")
    sub.add_argument("--tag",
                     help="server-side tag filter (annotation colors are "
                          "stored as tags, e.g. '#ffd400')")
    sub.add_argument("--limit", type=_positive_int,
                     help="fetch at most this many annotations (item scope "
                          "walks attachments; limit applies to library/ "
                          "collection scope)")

    sub = command("cite", "Insert a citation into a LaTeX or Markdown draft",
                  cmd_cite)
    source = sub.add_mutually_exclusive_group(required=True)
    source.add_argument("--item-key", help="cite this Zotero item key")
    source.add_argument("--query", help="search text; cite the first match")
    target = sub.add_mutually_exclusive_group(required=True)
    target.add_argument("--tex", help="LaTeX file to edit (inserts \\cite{...})")
    target.add_argument("--markdown", help="Markdown file to edit (inserts [@key])")
    sub.add_argument("--bib", default="references.bib",
                     help=".bib file kept in sync (default: references.bib)")
    sub.add_argument("--marker",
                     help="replace the first occurrence of this marker with "
                          "the citation; omit to append at the end")
    sub.add_argument("--no-bbt", dest="no_bbt", action="store_true",
                     help="skip Better BibTeX and use Zotero's own export key "
                          "even when the plugin is available")

    sub = command("bbt-citekeys", "Resolve Better BibTeX citekeys for item "
                  "keys (read-only; optional --pin is a local API write)",
                  cmd_bbt_citekeys)
    sub.add_argument("--item", action="append", required=True, metavar="KEY",
                     help="Zotero item key; repeat for several items")
    sub.add_argument("--pin", action="store_true",
                     help="also pin each key (writes a 'Citation Key: <key>' "
                          "line to the item's Extra field; requires --yes)")
    add_yes_flag(sub, "citekey pinning")

    command("selected-target", "Show the library/collection "
           "currently selected in Zotero", cmd_selected_target)

    for name, help_text, func in (
            ("import-bibtex", "Import BibTeX records into the selected "
             "library/collection (--yes required)", cmd_import_bibtex),
            ("import-ris", "Import RIS records into the selected "
             "library/collection (--yes required)", cmd_import_ris)):
        sub = command(name, help_text, func)
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--file", help="read records from this file")
        source.add_argument("--text", help="records passed inline as text")
        sub.add_argument("--session", help="connector session id "
                                           "(default: auto-generated)")
        sub.add_argument("--yes", action="store_true",
                         help="confirm the write; without this flag the "
                              "command refuses to touch the library")

    sub = command("authorize", "Obtain a local-API write key — an Allow/"
                  "Always-Allow dialog pops up in the Zotero window and "
                  "waits for your click", cmd_authorize)
    sub.add_argument("--app-name", default=AUTH_APP_NAME,
                     help="application name shown in the Zotero "
                          "authorization dialog (default: %(default)s)")

    sub = command("item-create", "Create one item in the local library "
                  "(local API write; --yes required)", cmd_item_create)
    payload_source = sub.add_mutually_exclusive_group()
    payload_source.add_argument(
        "--fields", help='item fields as JSON, e.g. \'{"title": "...", '
                         '"creators": [...]}\'')
    payload_source.add_argument(
        "--from-csljson",
        help="build the item from a CSL-JSON file ('-' reads stdin); "
             "known fields are mapped, unknown ones reported")
    sub.add_argument("--type",
                     help="Zotero itemType, e.g. journalArticle (may also "
                          "live inside --fields or the CSL JSON)")
    sub.add_argument("--collection", help="collection key to file the item under")
    sub.add_argument("--tags", help="comma-separated tags to attach")
    add_yes_flag(sub, "item creation")

    sub = command("item-update", "Patch specific fields of one item "
                  "(local API write; --yes required)", cmd_item_update)
    sub.add_argument("--item", required=True, help="Zotero item key, e.g. PXW99EKT")
    sub.add_argument("--fields", required=True,
                     help='partial fields JSON, e.g. \'{"abstractNote": "..."}\' '
                          "(tags/collections lists are replaced wholesale)")
    add_yes_flag(sub, "item update")

    sub = command("item-delete", "Delete one item — always moves it to the "
                  "Zotero trash (there is no permanent-delete endpoint; "
                  "--yes required)", cmd_item_delete)
    sub.add_argument("--item", required=True, help="Zotero item key")
    add_yes_flag(sub, "item deletion")

    sub = command("collection-create", "Create a collection "
                  "(local API write; --yes required)", cmd_collection_create)
    sub.add_argument("--name", required=True, help="new collection name")
    sub.add_argument("--parent", help="parent collection key (omit for top level)")
    add_yes_flag(sub, "collection creation")

    sub = command("collection-update", "Rename and/or re-parent a collection "
                  "(local API write; --yes required)", cmd_collection_update)
    sub.add_argument("--collection", required=True, help="collection key")
    sub.add_argument("--name", help="new collection name")
    parent_group = sub.add_mutually_exclusive_group()
    parent_group.add_argument("--parent", help="new parent collection key")
    parent_group.add_argument("--no-parent", dest="no_parent", action="store_true",
                              help="move the collection to the top level")
    add_yes_flag(sub, "collection update")

    sub = command("collection-delete", "Delete a collection — it goes to the "
                  "Zotero trash and the items inside are kept "
                  "(--yes required)", cmd_collection_delete)
    sub.add_argument("--collection", required=True, help="collection key")
    add_yes_flag(sub, "collection deletion")

    sub = command("tag-delete", "Remove one tag from one item "
                  "(local API write; --yes required)", cmd_tag_delete)
    sub.add_argument("--item", required=True, help="Zotero item key")
    sub.add_argument("--tag", required=True, help="tag name to remove")
    add_yes_flag(sub, "tag removal")

    sub = command("set-fulltext", "Overwrite an attachment's full-text index "
                  "with external text (e.g. OCR), so q= search covers it "
                  "(local API write; --yes required)", cmd_set_fulltext)
    sub.add_argument("--item", required=True,
                     help="Zotero attachment item key (the PDF/EPUB item, "
                          "same key `fulltext` reads)")
    text_source = sub.add_mutually_exclusive_group(required=True)
    text_source.add_argument("--text-file", help="read the text from this file")
    text_source.add_argument("--text", help="text passed inline")
    sub.add_argument("--pages", metavar="N[/M]",
                     help='indexedPages and optionally totalPages, e.g. "5" '
                          "or \"5/12\"")
    add_yes_flag(sub, "full-text index update")

    sub = command("web-detect", "Ask the connector which translators match a "
                  "web page (read-only, no authorization needed)",
                  cmd_web_detect)
    sub.add_argument("--uri", required=True, help="page URL")
    html_source = sub.add_mutually_exclusive_group(required=True)
    html_source.add_argument("--html-file", help="read the page HTML from this file")
    html_source.add_argument("--html", help="page HTML passed inline")
    sub.add_argument("--cookie", help="optional cookie header for the page")

    sub = command("web-save", "Save a web page into Zotero via the connector "
                  "(detect -> saveItems -> updateSession; --yes required)",
                  cmd_web_save)
    sub.add_argument("--uri", required=True, help="page URL")
    html_source = sub.add_mutually_exclusive_group(required=True)
    html_source.add_argument("--html-file", help="read the page HTML from this file")
    html_source.add_argument("--html", help="page HTML passed inline")
    items_source = sub.add_mutually_exclusive_group()
    items_source.add_argument("--items",
                              help="connector-format items JSON (object or "
                                   "array); omit to synthesize a webpage item "
                                   "from the page <title>")
    items_source.add_argument("--items-file",
                              help="file holding connector-format items JSON")
    sub.add_argument("--collection",
                     help="save target: connector target id (e.g. C23), "
                          "exact collection name, or collection key when the "
                          "target tree exposes one")
    sub.add_argument("--tags", help="comma-separated tags for the saved item(s)")
    sub.add_argument("--session",
                     help="connector session id (default: auto-generated)")
    add_yes_flag(sub, "web save")

    return parser


def _json_error(kind, message):
    # Redact common credential headers and URL userinfo without loading auth.
    message = re.sub(r"(?i)(https?://)[^/@\s]+:[^/@\s]+@", r"\1[redacted]@", str(message))
    message = re.sub(
        r'(?i)((?:authorization|zotero-api-key|api[_-]?key|cookie|token)["\']?\s*[:=]\s*)(?:Bearer\s+)?(?:"[^"\n]*"|\'[^\'\n]*\'|[^\s,;}]+)',
        r'\1[redacted]', message)
    print(json.dumps({"ok": False, "error": {"type": kind, "message": message}},
                     ensure_ascii=False), file=sys.stderr)


def _argparse_error_detail(usage_text: str) -> str:
    """The ``prog: error: ...`` line argparse printed, or a generic fallback."""
    for line in reversed(usage_text.strip().splitlines()):
        if ": error: " in line:
            return line.split(": error: ", 1)[1].strip()
    return "Invalid arguments"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    usage = io.StringIO()
    try:
        # argparse's prose never reaches stderr unasked: it is replayed only
        # for a non-JSON usage error below.
        with contextlib.redirect_stderr(usage):
            args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if not exc.code:
            return 0  # --help: argparse already printed to stdout
        if "--json" in argv:
            # The parser rejected the line before args.json could be read.
            _json_error("usage_error", "%s; run the command with --help"
                        % _argparse_error_detail(usage.getvalue()))
            return 2
        sys.stderr.write(usage.getvalue())
        raise
    json_mode = bool(getattr(args, "json", False))
    override = getattr(args, "auth_file", None)
    if override:
        os.environ[AUTH_FILE_ENV] = override
    diagnostics = io.StringIO()

    def finish(code: int, message, kind: str = "command_failed") -> int:
        if not json_mode:
            return code
        # Planned-change blocks and [warning] lines are part of the result;
        # they stay on stderr above the JSON error, never dropped.
        sys.stderr.write(diagnostics.getvalue())
        if code:
            _json_error(kind, message)
        return code

    try:
        with contextlib.redirect_stderr(diagnostics) if json_mode else contextlib.nullcontext():
            code = args.func(args) or 0
    except SystemExit as exc:
        if not json_mode:
            raise
        if exc.code is None:
            code, message = 0, None  # bare SystemExit: success, as the interpreter reads it
        elif isinstance(exc.code, int):
            code, message = exc.code, "Command failed; inspect any partial result before retrying"
        else:
            code, message = 1, str(exc.code)
        return finish(code, message)
    except (OSError, ValueError) as exc:
        if not json_mode:
            raise SystemExit(str(exc))
        return finish(1, exc)
    except Exception as exc:  # noqa: BLE001 - the JSON stream must stay JSON
        if not json_mode:
            raise
        return finish(1, "%s: %s" % (type(exc).__name__, exc))
    return finish(code, "Inspect the partial result on stdout; an accepted write "
                "must not be retried automatically", "partial_result")


if __name__ == "__main__":
    try:
        code = main()
        sys.stdout.flush()
        sys.exit(code)
    except BrokenPipeError:
        # E.g. `zotero.py inventory | head`. Redirect the remaining buffered
        # output to devnull so interpreter shutdown does not warn again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(1)
