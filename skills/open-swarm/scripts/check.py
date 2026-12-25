#!/usr/bin/env python3
"""Mechanical stage checker for an open-swarm run directory.

Usage: check.py <run-dir> [--promote]

state.json records the stage the coordinator claims to have reached. This script
verifies every stage up to that claim from the files on disk. With --promote and a
fully passing `reviewed` claim, it is the only thing that writes state "done".

It proves the process left the required artifacts in the required shape. It does
not prove any claim is true; that is the independent reviewer's job.
"""
import json
import re
import sys
from pathlib import Path

STAGES = ["planned", "collected", "frozen", "drafted", "reviewed", "done"]
REPORT_MODES = {"research_summary", "single_writer", "multi_writer"}
EVIDENCE_MODES = {"replay", "refresh", "fresh"}
RECEIPT_STATUS = {"complete", "partial", "failed", "timed_out"}
RETRIEVAL = {"healthy", "degraded", "blocked"}
KEY = r"P[A-Za-z0-9]*-S\d+"
CITE_RE = re.compile(rf"\[({KEY})\]")
KEY_RE = re.compile(KEY)
REGISTRY_RE = re.compile(rf"^[-*]\s*\[?({KEY})\]?\s*[—–:-]", re.M)
HEADING_RE = re.compile(rf"^#+\s*Source\s*\[?({KEY})\]?", re.M)


def defined_keys(text):
    """A key is defined by a '- Source:' line, a registry line, or a Source heading."""
    keys = set(REGISTRY_RE.findall(text)) | set(HEADING_RE.findall(text))
    for line in text.splitlines():
        if line.startswith("- Source:"):
            keys.update(KEY_RE.findall(line))
    return keys


def first_line(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            return line.strip()
    return ""


def decision(path):
    m = re.match(r"Decision:\s*(\w+)", first_line(path))
    return m.group(1) if m else None


def registered(key, registry):
    """Exact token match: P1-S1 must not be satisfied by P1-S10."""
    return re.search(rf"(?<![A-Za-z0-9_-]){re.escape(key)}(?![A-Za-z0-9_-])", registry) is not None


def has_section(text, heading):
    return re.search(rf"^##\s+{re.escape(heading)}\s*$", text, re.M) is not None


def check_planned(run, st, err):
    for name in ("request.md", "plan.md", "gate.md"):
        if not (run / name).is_file():
            err.append(f"planned: missing {name}")
    gate = run / "gate.md"
    if gate.is_file() and decision(gate) != "PASS":
        err.append("planned: gate.md must start with 'Decision: PASS'")
    if not st.get("receipts", {}).get("gate"):
        err.append("planned: receipts.gate missing")
    if st.get("evidence_mode") not in EVIDENCE_MODES:
        err.append(f"planned: evidence_mode must be one of {sorted(EVIDENCE_MODES)}")
    for k in ("search_budget", "search_used"):
        if not isinstance(st.get(k), int) or st[k] < 0:
            err.append(f"planned: {k} must be a non-negative integer")
    if st.get("evidence_mode") == "replay" and (st.get("search_budget") or st.get("search_used")):
        err.append("planned: replay mode requires search_budget and search_used of 0")


def check_collected(run, st, err):
    workers = st.get("workers") or []
    if len(workers) < 2:
        err.append("collected: fan-out needs at least two workers in state.json")
    total = int(st.get("coordinator_queries", 0))
    for w in workers:
        wid = w.get("id", "?")
        path = run / w.get("file", "")
        if not path.is_file():
            err.append(f"collected: {wid} evidence file missing")
            continue
        if not w.get("receipt"):
            err.append(f"collected: {wid} has no execution receipt")
        text = path.read_text(encoding="utf-8")
        if not has_section(text, "Worker receipt"):
            err.append(f"collected: {wid} lacks '## Worker receipt' footer")
            continue
        footer = text.split("## Worker receipt", 1)[1]
        status = re.search(r"Status:\s*(\w+)", footer)
        used = re.search(r"Search queries used:\s*(\d+)", footer)
        health = re.search(r"Retrieval health:\s*(\w+)", footer)
        if not status or status.group(1) not in RECEIPT_STATUS:
            err.append(f"collected: {wid} receipt Status invalid")
        if not health or health.group(1) not in RETRIEVAL:
            err.append(f"collected: {wid} receipt Retrieval health invalid")
        if not used:
            err.append(f"collected: {wid} receipt Search queries used invalid")
        else:
            total += int(used.group(1))
            if int(used.group(1)) != w.get("queries", -1):
                err.append(f"collected: {wid} queries differ between state.json and receipt")
    if total != st.get("search_used"):
        err.append(f"collected: query total {total} != search_used {st.get('search_used')}")
    if st.get("search_used", 0) > st.get("search_budget", 0):
        err.append("collected: search_used exceeds search_budget")


def check_frozen(run, st, err):
    pack = run / "evidence-pack.md"
    if not pack.is_file():
        err.append("frozen: missing evidence-pack.md")
        return
    text = pack.read_text(encoding="utf-8")
    for h in ("Source registry", "Conflicts", "Gaps"):
        if not has_section(text, h):
            err.append(f"frozen: evidence-pack.md lacks '## {h}'")
    defined = set()
    for w in st.get("workers") or []:
        p = run / w.get("file", "")
        if p.is_file():
            defined |= defined_keys(p.read_text(encoding="utf-8"))
    registry = text.split("## Source registry", 1)[-1] if has_section(text, "Source registry") else ""
    missing = sorted(k for k in defined if not registered(k, registry))
    if missing:
        err.append(f"frozen: sources defined in evidence but absent from registry: {missing[:8]}")
    st["_defined"] = defined


def final_text(run, err):
    final = run / "final.md"
    if not final.is_file():
        err.append("drafted: missing final.md")
        return ""
    return final.read_text(encoding="utf-8")


def check_drafted(run, st, err):
    mode = st.get("report_mode")
    if mode not in REPORT_MODES:
        err.append(f"drafted: report_mode must be one of {sorted(REPORT_MODES)}")
        return
    text = final_text(run, err)
    if mode != "research_summary" and not (run / "outline.md").is_file():
        err.append("drafted: missing outline.md")
    if mode == "multi_writer":
        writers = st.get("writers") or []
        if len(writers) < 3:
            err.append("drafted: multi_writer needs at least three chapter writers")
        for w in writers:
            if not (run / w.get("file", "")).is_file():
                err.append(f"drafted: chapter file missing: {w.get('file')}")
            if not w.get("receipt"):
                err.append(f"drafted: writer {w.get('file')} has no execution receipt")
    elif st.get("writers"):
        err.append("drafted: writers recorded but report_mode is not multi_writer")
    if re.search(r"\[\^\d+\^?\]", text):
        err.append("drafted: final.md still has footnote-style citation markers; renumber or convert them")
    defined = st.get("_defined", set())
    dangling = sorted({k for k in CITE_RE.findall(text) if k not in defined})
    if dangling:
        err.append(f"drafted: citations without an evidence definition: {dangling[:8]}")
    if st.get("high_stakes"):
        audit = run / "decision-audit.md"
        if not audit.is_file():
            err.append("drafted: high_stakes run needs decision-audit.md")
        elif decision(audit) != "PASS":
            err.append("drafted: decision-audit.md must start with 'Decision: PASS'")
        else:
            body = audit.read_text(encoding="utf-8")
            if not has_section(body, "Load-bearing propositions"):
                err.append("drafted: decision-audit.md lacks '## Load-bearing propositions'")


def check_reviewed(run, st, err):
    review = run / "review.md"
    receipts = st.get("receipts", {})
    if not review.is_file():
        err.append("reviewed: missing review.md")
        return
    d = decision(review)
    if d not in ("PASS", "FIX"):
        err.append("reviewed: review.md must start with 'Decision: PASS' or 'Decision: FIX'")
    if not receipts.get("reviewer"):
        err.append("reviewed: receipts.reviewer missing")
    if d == "FIX":
        recheck = run / "review-recheck.md"
        if not recheck.is_file() or decision(recheck) != "PASS":
            err.append("reviewed: FIX needs review-recheck.md starting with 'Decision: PASS'")
        if not receipts.get("recheck"):
            err.append("reviewed: receipts.recheck missing")
    ids = [w.get("receipt") for w in st.get("workers") or []]
    ids += [w.get("receipt") for w in st.get("writers") or []]
    ids += [receipts.get(k) for k in ("gate", "reviewer", "recheck") if receipts.get(k)]
    ids = [i for i in ids if i]
    if len(ids) != len(set(ids)):
        err.append("reviewed: execution receipts must be distinct across gate, workers, writers and reviewers")


CHECKS = {
    "planned": check_planned,
    "collected": check_collected,
    "frozen": check_frozen,
    "drafted": check_drafted,
    "reviewed": check_reviewed,
}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    run = Path(argv[1])
    promote = "--promote" in argv[2:]
    sp = run / "state.json"
    if not sp.is_file():
        print("FAIL: state.json missing")
        return 1
    st = json.loads(sp.read_text(encoding="utf-8"))
    claim = st.get("state")
    if claim == "done" and not promote:
        claim = "reviewed"
    if claim not in STAGES:
        print(f"FAIL: state must be one of {STAGES}")
        return 1
    errors = []
    for stage in STAGES[: STAGES.index(claim) + 1]:
        if stage in CHECKS:
            CHECKS[stage](run, st, errors)
    if not isinstance(st.get("runtime_anomalies"), list):
        errors.append("state.json: runtime_anomalies must be a list (empty if none)")
    if errors:
        print("FAIL")
        for e in errors:
            print(" -", e)
        return 1
    if promote and claim == "reviewed":
        st.pop("_defined", None)
        st["state"] = "done"
        st.setdefault("history", []).append("done")
        sp.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("PASS: promoted to done")
    else:
        print(f"PASS through {claim}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
