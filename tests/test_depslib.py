"""Unit tests (stdlib unittest): python3 -m unittest discover -s tests (from the repo root)."""

import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from depslib import Command, Project, cutoff, main, now  # noqa: E402
from depslib import uvpip, uvproject  # noqa: E402


class TestCore(unittest.TestCase):
	def test_cutoff_and_now_formats(self):
		self.assertRegex(cutoff(14), r"^\d{4}-\d\d-\d\dT00:00:00Z$")
		self.assertRegex(now(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

	def test_dry_run_echoes_and_runs_nothing(self):
		with tempfile.TemporaryDirectory() as d:
			p = Project(d)
			p.dry_run = True
			err = io.StringIO()
			with redirect_stderr(err):
				rc = p.run(["false"], cwd=Path(d) / ".")
			self.assertEqual(rc, 0)
			self.assertEqual(err.getvalue(), "$ (cd . && false)\n")

	def test_stdout_to_is_echoed_and_written(self):
		with tempfile.TemporaryDirectory() as d:
			p = Project(d)
			target = Path(d) / "out.txt"
			err = io.StringIO()
			with redirect_stderr(err):
				p.dry_run = True
				p.run(["echo", "hi"], stdout_to=target)
				self.assertFalse(target.exists())
				p.dry_run = False
				p.run(["echo", "hi"], stdout_to=target)
			self.assertEqual(err.getvalue(), f"$ (cd . && echo hi) > {target}\n" * 2)
			self.assertEqual(target.read_text(), "hi\n")

	def test_main_sets_days_and_dry_run(self):
		seen = {}
		cmd = Command("x", "help", lambda project, args: seen.update(days=project.days, dry=project.dry_run))
		main(Project(".", cooloff_days=14), "d", [cmd], argv=["-n", "--days", "30", "x"])
		self.assertEqual(seen, {"days": 30, "dry": True})


class TestUvpip(unittest.TestCase):
	def test_normalize(self):
		self.assertEqual(uvpip.normalize("Typing_Extensions"), "typing-extensions")
		self.assertEqual(uvpip.normalize("zope.interface"), "zope-interface")

	def test_pinned_names_skips_hashes_comments_and_options(self):
		with tempfile.TemporaryDirectory() as d:
			f = Path(d) / "requirements.txt"
			f.write_text("# header\n--index-url x\nanyio==4.14.2 \\\n    --hash=sha256:00\n"
			             "    # via httpx\nTyping_Extensions==4.15.0 \\\n    --hash=sha256:11\n\n")
			self.assertEqual(uvpip.pinned_names(f), {"anyio", "typing-extensions"})

	def test_name_re(self):
		self.assertEqual(uvpip.NAME_RE.match("urllib3==2.6.3").group(0), "urllib3")
		self.assertIsNone(uvpip.NAME_RE.match("!!!"))


class TestUvproject(unittest.TestCase):
	PYPROJECT = '[project]\nname = "x"\n\n[tool.uv]\nexclude-newer = "2026-08-11T00:00:00Z"\n'

	def test_current_and_set(self):
		with tempfile.TemporaryDirectory() as d:
			f = Path(d) / "pyproject.toml"
			f.write_text(self.PYPROJECT)
			self.assertEqual(uvproject.current_exclude_newer(f), "2026-08-11T00:00:00Z")
			with redirect_stdout(io.StringIO()) as out:
				uvproject.set_exclude_newer(f, "2026-11-12T00:00:00Z", dry_run=True)
			self.assertEqual(out.getvalue(), "exclude-newer: 2026-08-11T00:00:00Z -> 2026-11-12T00:00:00Z\n")
			self.assertEqual(f.read_text(), self.PYPROJECT)  # dry run: unchanged
			with redirect_stdout(io.StringIO()):
				uvproject.set_exclude_newer(f, "2026-11-12T00:00:00Z", dry_run=False)
			self.assertEqual(f.read_text(), self.PYPROJECT.replace("2026-08-11", "2026-11-12"))

	def test_missing_line_exits(self):
		with tempfile.TemporaryDirectory() as d:
			f = Path(d) / "pyproject.toml"
			f.write_text('[project]\nname = "x"\n')
			with self.assertRaises(SystemExit):
				uvproject.set_exclude_newer(f, "2026-11-12T00:00:00Z", dry_run=True)


if __name__ == "__main__":
	unittest.main()
