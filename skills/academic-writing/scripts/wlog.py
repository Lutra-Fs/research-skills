#!/usr/bin/env python3
"""Append-only writing log for one assignment folder.

  wlog.py gate <stage> <STATE> "<note>"   record a stage gate
  wlog.py build <file> --words N (--rendered | --no-render REASON)   freeze a rendered build (computes sha256)
  wlog.py note "<decision>: <basis>"      record a decision or assumption
  wlog.py wait [--block] "<what the author must do>"   --block: later stages build on the answer
  wlog.py answer <wN> "<the author's answer>"   close a wait; N is its position in the log
  wlog.py mode <auto|cowrite|defer> "<why>"   set how often to stop for the author
  wlog.py status                          current gates, build, stale verdicts

Run from the assignment folder, or pass --dir. Entries are only ever appended.
"""
import argparse, datetime, hashlib, pathlib, re, sys

STAGES = ["brief", "plan", "draft", "check", "review", "feedback"]
LEGACY_STAGE_MAP = {"question": "plan", "evidence": "plan", "argue": "plan"}
STATES = ["PASS", "PASS WITH LIMITATION", "BLOCKED", "NOT APPLICABLE"]
MODES = ["auto", "cowrite", "defer"]
LOG = "writing-log.md"


def append(folder, kind, body):
    body = " ".join(body.split())
    path = folder / LOG
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    try:
        with path.open("a", encoding="utf-8") as f:
            if path.stat().st_size == 0:
                f.write("# Writing log\n\nAppend-only. Add entries with wlog.py; never rewrite earlier ones.\n")
            f.write(f"\n- {stamp} | {kind} | {body}\n")
    except OSError as exc:
        sys.exit(f"cannot write to {path}: {exc.strerror or exc}")
    print(f"logged: {kind} | {body}")


def entries(folder):
    path = folder / LOG
    if not path.exists():
        return []
    rows = []
    # A stray non-UTF-8 byte must not hide the rest of an append-only audit log.
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"- (\S+ \S+ \S+) \| ([^|]+) \| (.*)", line)
        if m:
            rows.append((m.group(1), m.group(2).strip(), m.group(3)))
    return rows


def current_hash(rows):
    for _, kind, body in reversed(rows):
        if kind == "build":
            m = re.search(r"sha256=(\w+)", body)
            return m.group(1) if m else None
    return None


def build_file(rows):
    """Path and sha256 of the latest build entry, or (None, None)."""
    for _, kind, body in reversed(rows):
        if kind == "build":
            path = re.match(r"(.*?) \| words=", body)
            digest = re.search(r"sha256=(\w+)", body)
            return (path.group(1) if path else None), (digest.group(1) if digest else None)
    return None, None


def status(folder):
    rows = entries(folder)
    if not rows:
        print("no log yet: start at brief")
        return
    build = current_hash(rows)
    modes = [b for _, k, b in rows if k == "mode"]
    print(f"mode      {modes[-1] if modes else 'unset (set it at the end of brief)'}")
    latest = {}
    for i, (stamp, kind, body) in enumerate(rows):
        if kind.startswith("gate "):
            raw_stage = kind[5:]
            if raw_stage == "build":
                continue  # legacy build gate superseded by build entry + gate check
            stage = LEGACY_STAGE_MAP.get(raw_stage, raw_stage)
            if stage in STAGES:
                latest[stage] = (stamp, body, i)
    # a build file edited after its build entry makes check and review stale
    path, digest = build_file(rows)
    edited = False
    if path and digest:
        f = pathlib.Path(path).expanduser()
        f = f if f.is_absolute() else folder / f
        if not f.exists():
            print(f"warning   build file not found: {path}")
        else:
            try:
                changed = hashlib.sha256(f.read_bytes()).hexdigest() != digest
            except OSError as exc:
                print(f"warning   build file unreadable: {path} ({type(exc).__name__})")
            else:
                if changed:
                    edited = True
                    print(f"warning   {f.name} changed since the last build: rerun wlog.py build and check")
    nxt = None
    for n, stage in enumerate(STAGES):
        if stage not in latest:
            print(f"{stage:9} -")
            nxt = nxt or stage
            continue
        stamp, body, pos = latest[stage]
        m = re.search(r"\| on=(\w+)$", body)
        stale = stage in ("check", "review") and not body.startswith("NOT APPLICABLE") and ((build and m and m.group(1) != build[:12]) or edited)
        upstream = next((u for u in STAGES[:n] if u in latest and latest[u][2] > pos), None)
        flag = "STALE (build changed) " if stale else f"STALE (after {upstream}) " if upstream else ""
        print(f"{stage:9} {flag}{body}  [{stamp}]")
        if stale or upstream or body.startswith("BLOCKED"):
            nxt = nxt or stage
    print(f"build     {build or '-'}")
    print(f"next      {nxt or 'all gates recorded'}")
    waits = [b for _, k, b in rows if k == "wait"]
    answered = {b.split(" | ", 1)[0] for _, k, b in rows if k == "answer"}
    open_waits = [(f"w{i}", w) for i, w in enumerate(waits, 1) if f"w{i}" not in answered]
    if open_waits:
        print("waiting on the author:")
        for wid, w in open_waits:
            print(f"  {wid}: {w}")
        if any(w.startswith("[block]") for _, w in open_waits):
            print("stop      a blocking wait is open: ask the author before the next stage")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", default=".")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gate"); g.add_argument("stage", choices=STAGES); g.add_argument("state", choices=STATES); g.add_argument("note")
    b = sub.add_parser("build"); b.add_argument("file"); b.add_argument("--words", type=int, required=True)
    bg = b.add_mutually_exclusive_group(required=True)
    bg.add_argument("--rendered", action="store_true", help="the rendered file was opened and inspected")
    bg.add_argument("--no-render", metavar="REASON", help="the file could not be inspected; the reason is logged as a limitation")
    n = sub.add_parser("note"); n.add_argument("text")
    w = sub.add_parser("wait"); w.add_argument("text"); w.add_argument("--block", action="store_true")
    r = sub.add_parser("answer"); r.add_argument("wid"); r.add_argument("text")
    m = sub.add_parser("mode"); m.add_argument("name", choices=MODES); m.add_argument("why")
    sub.add_parser("status")
    a = p.parse_args()
    folder = pathlib.Path(a.dir).expanduser()
    if not folder.is_dir():
        sys.exit(f"folder not found: {folder} (run from the assignment folder or pass --dir)")
    if a.cmd == "status":
        return status(folder)
    if a.cmd == "gate":
        body = f"{a.state} | {a.note}"
        if a.stage in ("check", "review") and a.state != "NOT APPLICABLE":
            h = current_hash(entries(folder))
            if not h:
                sys.exit("no build recorded: run `wlog.py build <file> --words N` first")
            body += f" | on={h[:12]}"
        return append(folder, f"gate {a.stage}", body)
    if a.cmd == "build":
        f = pathlib.Path(a.file).expanduser()
        target = f if f.is_absolute() else folder / f
        if not target.is_file():
            sys.exit(f"build file not found: {target}")
        try:
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError as exc:
            sys.exit(f"cannot read build file {target}: {exc.strerror or exc}")
        render_flag = "rendered" if a.rendered else f"no-render={a.no_render}"
        return append(folder, "build", f"{f} | words={a.words} | sha256={digest} | {render_flag}")
    if a.cmd == "answer":
        n = sum(1 for _, k, _ in entries(folder) if k == "wait")
        if not re.fullmatch(r"w[1-9]\d*", a.wid) or int(a.wid[1:]) > n:
            sys.exit(f"no such wait: {a.wid} (log has {n})")
        return append(folder, "answer", f"{a.wid} | {a.text}")
    if a.cmd == "mode":
        return append(folder, "mode", f"{a.name} | {a.why}")
    if a.cmd == "wait" and a.block:
        return append(folder, "wait", f"[block] {a.text}")
    append(folder, a.cmd, a.text)


if __name__ == "__main__":
    main()
