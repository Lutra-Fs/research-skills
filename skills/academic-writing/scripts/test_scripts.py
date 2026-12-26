"""Offline regression tests for the academic-writing helper scripts.

Runs with no pdftotext, LaTeX toolchain, or network: PDF extraction is mocked at
``read_pdf`` so these exercise argument parsing, line merging, encoding, and the
exit contracts of ``latex_to_txt.py``, ``wlog.py`` and ``convert_legacy_tex.py``.

    python3 -B -m unittest discover -s "<ACADEMIC_WRITING_ROOT>/scripts" -p "test_*.py"
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling scripts, no package

import convert_legacy_tex  # noqa: E402
import latex_to_txt  # noqa: E402
import wlog  # noqa: E402


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class LatexToTxtCliTests(TempDirCase):
    """Drive main() with a fake extracted PDF text and a real (empty) PDF path."""

    TEXT = (
        "Part A: Task\n"
        "body text continues\n"
        "References\n"
        "Smith 2020.\n"
    )

    def setUp(self) -> None:
        super().setUp()
        self.pdf = self.dir / "draft.pdf"
        self.pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
        self.out = self.dir / "draft.clean.txt"

    def convert(self, argv, text=TEXT):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["latex_to_txt.py", *argv]), \
             patch.object(latex_to_txt, "read_pdf", return_value=text) as read, \
             redirect_stdout(out), redirect_stderr(err):
            code = latex_to_txt.main()
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(read.call_count, 1)
        return read.call_args.args[0], self.out.read_text(encoding="utf-8")

    def test_sections_before_positional_pdf_does_not_swallow_it(self):
        # nargs="*" used to eat draft.pdf as a second prefix and auto-find nothing.
        pdf, text = self.convert(["--sections", "Part A:", str(self.pdf), str(self.out)])
        self.assertEqual(pdf, self.pdf)
        self.assertIn("Part A: Task", text)
        # "References" is no longer a header with a custom list, so it merges into the paragraph.
        self.assertIn("body text continues References Smith 2020.", text)

    def test_sections_repeatable_and_comma_separated(self):
        _, repeated = self.convert(["--sections", "Part A:", "--sections", "Part B:,References", str(self.pdf), str(self.out)])
        _, comma = self.convert(["--sections", "Part A:, Part B: ,References", str(self.pdf), str(self.out)])
        _, default = self.convert([str(self.pdf), str(self.out)])
        self.assertIn("\n\nReferences\n\n", repeated)
        self.assertEqual(repeated, comma)
        self.assertEqual(repeated, default)  # the custom list here equals the built-ins' effect

    def test_sections_after_positionals_and_split_output(self):
        pdf, _ = self.convert([str(self.pdf), str(self.out), "--sections", "Part A:,References"])
        self.assertEqual(pdf, self.pdf)
        body_path = self.pdf.with_name("draft.clean.body.txt")
        full_path = self.pdf.with_name("draft.clean.full.txt")
        out = io.StringIO()
        with patch.object(sys, "argv", ["latex_to_txt.py", str(self.pdf), "--split", "--sections", "Part A:,References"]), \
             patch.object(latex_to_txt, "read_pdf", return_value=self.TEXT), redirect_stdout(out):
            latex_to_txt.main()
        self.assertTrue(body_path.is_file() and full_path.is_file())
        self.assertIn("References", full_path.read_text(encoding="utf-8"))
        self.assertNotIn("References", body_path.read_text(encoding="utf-8"))

    def test_explicit_empty_sections_replaces_builtins(self):
        self.assertEqual(latex_to_txt.section_markers(None), latex_to_txt.DEFAULT_SECTION_MARKERS)
        self.assertEqual(latex_to_txt.section_markers([""]), [])
        self.assertEqual(latex_to_txt.section_markers([" Part A: ", "Part B:,,"]), ["Part A:", "Part B:"])

    def test_hyphen_join_only_for_split_words(self):
        merge = latex_to_txt.merge_broken_lines
        self.assertEqual(merge("the state-of-\nthe-art review"), "the state-of-the-art review")
        self.assertEqual(merge("a well-\nknown result"), "a well-known result")
        self.assertEqual(merge("the list -\nsecond item"), "the list - second item")  # spaced dash keeps its space
        self.assertEqual(merge("bullet -\nitem"), "bullet - item")  # a bare dash is not a split word
        self.assertEqual(merge("soft\u00ad\nhyphen"), "softhyphen")
        self.assertEqual(merge("trailing dash -\n"), "trailing dash -")

    def test_utf8_round_trip_and_unchanged_shortcut(self):
        text = "Part A: Tâche\n\ncafé naïve — 中文 “quoted”\nReferences\nMüller 2020.\n"
        pdf, written = self.convert([str(self.pdf), str(self.out)], text=text)
        self.assertIn("café naïve — 中文 “quoted”", written)
        self.assertEqual(written, self.out.read_text(encoding="utf-8"))
        out = io.StringIO()
        with patch.object(sys, "argv", ["latex_to_txt.py", str(self.pdf), str(self.out)]), \
             patch.object(latex_to_txt, "read_pdf", return_value=text), redirect_stdout(out):
            latex_to_txt.main()
        self.assertIn("unchanged", out.getvalue())  # read_text/write_text agree on utf-8

    def test_read_pdf_relaying_stderr_and_missing_binary(self):
        with patch.object(latex_to_txt.subprocess, "run", side_effect=FileNotFoundError()):
            with self.assertRaises(SystemExit) as caught:
                latex_to_txt.read_pdf(self.pdf)
            self.assertIn("pdftotext not found", str(caught.exception.code))
        failure = subprocess.CompletedProcess([], 20, "", "Syntax Error: PDF file is corrupted\n  more\n")
        with patch.object(latex_to_txt.subprocess, "run", return_value=failure) as run:
            with self.assertRaises(SystemExit) as caught:
                latex_to_txt.read_pdf(self.pdf)
        message = str(caught.exception.code)
        self.assertIn("(exit 20)", message)
        self.assertIn("Syntax Error: PDF file is corrupted more", message)  # stderr, whitespace-collapsed
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
        self.assertEqual(run.call_args.kwargs["errors"], "replace")
        self.assertNotIn("stderr", run.call_args.kwargs)
        ok = subprocess.CompletedProcess([], 0, "extracted", "")
        with patch.object(latex_to_txt.subprocess, "run", return_value=ok):
            self.assertEqual(latex_to_txt.read_pdf(self.pdf), "extracted")

    def test_find_pdf_reports_missing_and_ambiguous(self):
        with self.assertRaises(SystemExit):
            latex_to_txt.find_pdf(str(self.dir / "nope.pdf"))
        (self.dir / "b.pdf").write_bytes(b"x")
        with patch.object(Path, "cwd", return_value=self.dir), self.assertRaises(SystemExit):
            latex_to_txt.find_pdf(None)


class WlogTests(TempDirCase):
    def wlog_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["wlog.py", "--dir", str(self.dir), *argv]), \
             redirect_stdout(out), redirect_stderr(err):
            wlog.main()
        return out.getvalue()

    def test_missing_dir_exits_cleanly(self):
        missing = self.dir / "nowhere"
        for argv in (["--dir", str(missing), "status"], ["--dir", str(missing), "gate", "brief", "PASS", "x"],
                     ["--dir", str(missing), "build", "f.pdf", "--words", "1", "--rendered"]):
            with self.subTest(argv=argv):
                err = io.StringIO()
                with patch.object(sys, "argv", ["wlog.py", *argv]), redirect_stdout(io.StringIO()), redirect_stderr(err), \
                     self.assertRaises(SystemExit) as caught:
                    wlog.main()
                self.assertEqual(caught.exception.code, f"folder not found: {missing} (run from the assignment folder or pass --dir)")
                self.assertEqual(err.getvalue(), "")  # sys.exit(str) prints nothing itself

    def test_missing_build_file_exits_cleanly(self):
        with self.assertRaises(SystemExit) as caught:
            self.wlog_main("build", "missing.pdf", "--words", "10", "--rendered")
        self.assertEqual(caught.exception.code, f"build file not found: {self.dir / 'missing.pdf'}")
        self.assertFalse((self.dir / wlog.LOG).exists())  # nothing logged for a failed build

    def test_log_roundtrip_and_status(self):
        draft = self.dir / "draft.md"
        draft.write_text("# Draft\n\nHello — café\n", encoding="utf-8")
        self.wlog_main("gate", "brief", "PASS", "scope ok")
        self.wlog_main("mode", "auto", "brief delegates analysis")
        self.wlog_main("build", "draft.md", "--words", "2", "--rendered")
        self.wlog_main("wait", "--block", "thesis?")
        self.wlog_main("gate", "check", "PASS", "matrix verified")
        status = self.wlog_main("status")
        digest = hashlib.sha256(draft.read_bytes()).hexdigest()
        self.assertIn(f"mode      auto", status)
        self.assertIn("brief     PASS | scope ok", status)
        self.assertIn(f"build     {digest}", status)
        self.assertIn(f"check     PASS | matrix verified | on={digest[:12]}", status)
        self.assertIn("next      plan", status)
        self.assertIn("w1: [block] thesis?", status)
        self.assertIn("stop      a blocking wait is open", status)
        self.wlog_main("answer", "w1", "Yes: X")
        self.assertNotIn("waiting on the author", self.wlog_main("status"))
        with self.assertRaises(SystemExit) as caught:
            self.wlog_main("answer", "w2", "no such wait")
        self.assertEqual(caught.exception.code, "no such wait: w2 (log has 1)")
        # Append-only ledger: the header is written once and every entry survives.
        log = (self.dir / wlog.LOG).read_text(encoding="utf-8")
        self.assertEqual(log.count("# Writing log"), 1)
        self.assertEqual(len(wlog.entries(self.dir)), 6)
        # Editing the build file makes check stale.
        draft.write_text("# Draft\n\nHello — café edited\n", encoding="utf-8")
        self.assertIn("STALE (build changed)", self.wlog_main("status"))

    def test_status_degrades_when_build_file_unreadable(self):
        draft = self.dir / "draft.md"
        draft.write_text("x", encoding="utf-8")
        self.wlog_main("build", "draft.md", "--words", "1", "--no-render", "no viewer")
        self.wlog_main("gate", "check", "PASS", "ok")
        with patch.object(Path, "read_bytes", side_effect=PermissionError("EACCES")):
            status = self.wlog_main("status")  # no traceback
        self.assertIn(f"warning   build file unreadable: draft.md (PermissionError)", status)
        self.assertNotIn("STALE (build changed)", status)

    def test_non_utf8_log_byte_does_not_hide_entries(self):
        with (self.dir / wlog.LOG).open("ab") as f:
            f.write(b"- 2026-01-01 10:00 +1100 | note | caf\xe9 raw byte\n")
            f.write("- 2026-01-01 10:01 +1100 | gate brief | PASS | later\n".encode("utf-8"))
        rows = wlog.entries(self.dir)
        self.assertEqual([k for _, k, _ in rows], ["note", "gate brief"])
        self.assertIn("caf\ufffd", rows[0][2])

    def test_unwritable_log_exits_cleanly(self):
        with patch.object(Path, "open", side_effect=PermissionError("EACCES")):
            with self.assertRaises(SystemExit) as caught:
                self.wlog_main("note", "decision: basis")
        self.assertEqual(caught.exception.code, f"cannot write to {self.dir / wlog.LOG}: EACCES")


class ConvertLegacyTexTests(TempDirCase):
    def test_help_exits_zero_and_positionals_unchanged(self):
        for argv in (["--help"], ["-h"]):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with patch.object(sys, "argv", ["convert_legacy_tex.py", *argv]), redirect_stdout(out), \
                     self.assertRaises(SystemExit) as caught:
                    convert_legacy_tex.main()
                self.assertEqual(caught.exception.code, 0)
                self.assertIn("usage:", out.getvalue())
                self.assertIn("tex [output]", out.getvalue())  # positional contract unchanged
        tex = self.dir / "input.tex"
        tex.write_text("\\documentclass{article}\n\\begin{document}\nHi — café \\& wörld. 100\\%\n\\end{document}\n", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["convert_legacy_tex.py", str(tex)]), redirect_stdout(out), redirect_stderr(err):
            code = convert_legacy_tex.main()
        self.assertEqual(code, 0)
        default_out = self.dir / "input.clean.txt"
        self.assertTrue(default_out.is_file())
        body = default_out.read_text(encoding="utf-8")
        self.assertTrue(body.startswith(convert_legacy_tex.LOSSY_NOTICE))
        self.assertIn("Hi — café & wörld. 100%", body)
        self.assertIn("Written:", out.getvalue())
        # Explicit output path, as the legacy CLI accepted.
        explicit = self.dir / "explicit.txt"
        with patch.object(sys, "argv", ["convert_legacy_tex.py", str(tex), str(explicit)]), redirect_stdout(io.StringIO()):
            convert_legacy_tex.main()
        self.assertTrue(explicit.is_file())

    def test_missing_and_non_utf8_input_exit_cleanly(self):
        err = io.StringIO()
        with patch.object(sys, "argv", ["convert_legacy_tex.py", str(self.dir / "nope.tex")]), redirect_stderr(err), \
             self.assertRaises(SystemExit) as caught:
            convert_legacy_tex.main()
        self.assertTrue(str(caught.exception.code).startswith("cannot read"))
        latin = self.dir / "latin1.tex"
        latin.write_bytes(b"caf\xe9 \\section{Intro}\n")
        with patch.object(sys, "argv", ["convert_legacy_tex.py", str(latin)]), redirect_stderr(io.StringIO()), \
             self.assertRaises(SystemExit) as caught:
            convert_legacy_tex.main()
        self.assertIn("not valid UTF-8", str(caught.exception.code))
        self.assertIn("iconv", str(caught.exception.code))
        self.assertFalse((self.dir / "latin1.clean.txt").exists())
        with patch.object(sys, "argv", ["convert_legacy_tex.py"]), redirect_stderr(io.StringIO()), \
             self.assertRaises(SystemExit) as caught:
            convert_legacy_tex.main()
        self.assertEqual(caught.exception.code, 2)  # argparse usage error, exit 2 by convention


if __name__ == "__main__":
    unittest.main()
