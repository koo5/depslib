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

	def test_need_is_skipped_under_dry_run(self):
		p = Project(".")
		p.dry_run = True
		p.need("no-such-tool-xyz")  # no exit
		p.dry_run = False
		with self.assertRaises(SystemExit):
			p.need("no-such-tool-xyz")

	def test_cargo_says_when_the_publish_date_is_unknown(self):
		from depslib import cargo
		saved = cargo.crate_published
		cargo.crate_published = lambda *a: None
		try:
			with tempfile.TemporaryDirectory() as d:
				p = Project(d)
				p.dry_run = True
				args = type("A", (), {"specs": ["tauri==2.11.1"]})()
				with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
					cargo.CargoPrecise(".", user_agent="test")(p, args)
			self.assertIn("tauri 2.11.1: publish date unknown", out.getvalue())
		finally:
			cargo.crate_published = saved

	def test_main_sets_days_and_dry_run(self):
		seen = {}
		cmd = Command("x", "help", lambda project, args: seen.update(days=project.days, dry=project.dry_run))
		main(Project(".", cooloff_days=14), "d", [cmd], argv=["-n", "--days", "30", "x"])
		self.assertEqual(seen, {"days": 30, "dry": True})


class TestAggregation(unittest.TestCase):
	class Fake(Command):
		def __init__(self, name, lockfiles, status):
			super().__init__(name, "help")
			self._l, self._s = lockfiles, status

		def lockfiles(self, project):
			return self._l

		def cooloff_status(self, project):
			return self._s

	def test_audit_gathers_command_lockfiles_then_extra_without_duplicates(self):
		from depslib import osv
		p = Project(".")
		p.commands = [self.Fake("a", ["x/uv.lock"], None), self.Fake("b", ["y/bun.lock", "x/uv.lock"], None)]
		audit = osv.Audit(extra=["z/requirements.txt", "y/bun.lock"])
		self.assertEqual(audit.all_lockfiles(p), ["x/uv.lock", "y/bun.lock", "z/requirements.txt"])

	def test_cooloff_aligns_window_statuses_and_notes(self):
		from depslib import Cooloff
		p = Project(".", cooloff_days=14)
		p.commands = [self.Fake("backend", [], ("backend", "B")), self.Fake("quiet", [], None)]
		with redirect_stdout(io.StringIO()) as out:
			Cooloff(notes=[("npm, nuget", "N")])(p, None)
		lines = out.getvalue().splitlines()
		self.assertEqual([l.split(":", 1)[0] for l in lines], ["window", "backend", "npm, nuget"])
		self.assertEqual({l.index(t) for l, t in zip(lines, ["14 days", "B", "N"])}, {len("npm, nuget:") + 1})

	def test_script_root_is_above_the_scripts_dir(self):
		seen = {}
		cmd = Command("x", "help", lambda project, args: seen.update(root=project.root, script=project.script))
		with tempfile.TemporaryDirectory() as d:
			(Path(d) / "scripts").mkdir()
			from depslib import script
			script(str(Path(d) / "scripts" / "deps.py"), "desc\n\nmore", [cmd], argv=["x"])
			self.assertEqual(seen, {"root": Path(d).resolve(), "script": "scripts/deps.py"})


class TestUsage(unittest.TestCase):
	def test_usage_lines_and_generic_refresh_examples(self):
		from depslib import Cooloff
		from depslib.core import usage
		from depslib.uvproject import UvProject
		p = Project(".")
		text = usage(p, [Cooloff(), UvProject("backend")])
		lines = text.splitlines()
		self.assertEqual(lines[0], "Usage:")
		self.assertEqual(lines[1], f"{'    scripts/deps.py cooloff':50} # show the window vs. today")
		self.assertIn(f"{'    scripts/deps.py backend --all':50} # advance exclude-newer, uv lock --upgrade", lines)
		self.assertEqual(lines[-2:], [f"{'    scripts/deps.py --days 30 backend --all':50} # wider window for this run",
		                              f"{'    scripts/deps.py -n backend --all':50} # print the commands, run nothing"])

	def test_long_example_keeps_one_space_before_comment(self):
		from depslib.core import example_lines
		[line] = example_lines(Project("."), "x", [("a" * 60, "c")])
		self.assertTrue(line.endswith("a # c"))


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

	def compile_commands(self, d, argv):
		"""The `uv pip compile` commands a dry run of `python ARGV` echoes, for the locks a and b under d."""
		err = io.StringIO()
		with redirect_stderr(err):
			main(Project(d), "d", [uvpip.RequirementsLocks({"a": ("3.12", []), "b": ("3.12", [])})],
			     argv=["-n", "python", *argv])
		return [l for l in err.getvalue().splitlines() if "uv pip compile" in l]

	def locks(self, d):
		"""Lock a lists fire but doesn't pin it yet; b doesn't have it. Both pin click."""
		for name, listed in (("a", "click\nfire\n"), ("b", "click\n")):
			(Path(d) / name).mkdir()
			(Path(d) / name / "requirements.in").write_text(listed)
			(Path(d) / name / "requirements.txt").write_text("click==8.4.0 \\\n    --hash=sha256:00\n")

	def test_a_package_listed_but_not_pinned_yet_is_added_where_it_is_listed(self):
		with tempfile.TemporaryDirectory() as d:
			self.locks(d)
			[cmd] = self.compile_commands(d, ["fire"])
			self.assertTrue(cmd.startswith("$ (cd a && "), cmd)
			self.assertIn(" --upgrade-package fire ", cmd)
			self.assertIn("scripts/deps.py python --lock a fire  (exclude-newer ", cmd)
			self.assertEqual(self.compile_commands(d, ["fire", "--lock", "a"]), [cmd])

	def test_a_pinned_package_moves_in_every_lock_that_pins_it(self):
		with tempfile.TemporaryDirectory() as d:
			self.locks(d)
			self.assertEqual(len(self.compile_commands(d, ["click==8.4.1"])), 2)

	def test_a_package_neither_pinned_nor_listed_exits(self):
		with tempfile.TemporaryDirectory() as d:
			self.locks(d)
			for argv in (["flask"], ["fire", "--lock", "b"]):
				with self.assertRaises(SystemExit) as e:
					self.compile_commands(d, argv)
				self.assertIn("none of the locks pins", str(e.exception))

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
