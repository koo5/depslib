"""A uv project (pyproject.toml + uv.lock), aged by `exclude-newer` under [tool.uv].

`exclude-newer` is a fixed date, and it MUST be in pyproject.toml, not only on the CLI: uv
stamps it into uv.lock, and a later plain `uv lock`/`uv sync`/`uv add` with a different value
throws the whole lockfile away and re-resolves from scratch. So a refresh means "advance the
date, then upgrade".
"""

import re
import sys
from pathlib import Path

from .core import Command, cutoff, now

EXCLUDE_NEWER_RE = re.compile(r'^(exclude-newer\s*=\s*")([^"]+)(")', re.M)


def current_exclude_newer(pyproject):
	m = EXCLUDE_NEWER_RE.search(Path(pyproject).read_text())
	return m.group(2) if m else None


def set_exclude_newer(pyproject, value, dry_run):
	path = Path(pyproject)
	text = path.read_text()
	if not EXCLUDE_NEWER_RE.search(text):
		sys.exit(f"{path}: no `exclude-newer = ...` line under [tool.uv]; add one first")
	print(f"exclude-newer: {current_exclude_newer(path)} -> {value}")
	if not dry_run:
		path.write_text(EXCLUDE_NEWER_RE.sub(rf"\g<1>{value}\g<3>", text, count=1))


class UvProject(Command):
	"""`project_dir` (relative to the root) holds pyproject.toml and uv.lock."""

	refresh_all = True

	def __init__(self, project_dir, name="backend", help="advance exclude-newer, then uv lock --upgrade[-package]",
	             example="pillow==12.3.0 h2", examples=None):
		super().__init__(name, help, examples=examples)
		self.project_dir, self.example = project_dir, example
		if examples is None:
			pkg = example.split()[0].split("==")[0]
			self.examples = [
				(example, "advance exclude-newer, uv lock --upgrade-package each"),
				("--all", "advance exclude-newer, uv lock --upgrade"),
				(f"{pkg} --young {pkg}", "exempt a package whose fix is younger than the window"),
			]

	def lockfiles(self, project):
		return [f"{self.project_dir}/uv.lock"]

	def cooloff_status(self, project):
		pyproject = project.root / self.project_dir / "pyproject.toml"
		value = current_exclude_newer(pyproject) if pyproject.exists() else None
		return (self.name, f"exclude-newer = {value} in {self.project_dir}/pyproject.toml" if value
		        else f"no exclude-newer in {self.project_dir}/pyproject.toml")

	def add_arguments(self, p):
		p.add_argument("packages", nargs="*", help=f"uv --upgrade-package specs, e.g. {self.example.split()[0]}")
		p.add_argument("--all", action="store_true", help="uv lock --upgrade (everything, still aged)")
		p.add_argument("--young", action="append", default=[], metavar="PKG",
		               help="exempt PKG from the cooloff (its CVE fix is younger than the window)")

	def __call__(self, project, args):
		if not args.packages and not args.all:
			sys.exit(f"{self.name}: give package specs ({self.example} ...) or --all")
		project.need("uv")
		d = project.root / self.project_dir
		set_exclude_newer(d / "pyproject.toml", cutoff(project.days), project.dry_run)
		cmd = ["uv", "lock"]
		if args.all:
			cmd.append("--upgrade")
		for spec in args.packages:
			cmd += ["--upgrade-package", spec]
		stamp = now()
		for pkg in args.young:
			cmd += ["--exclude-newer-package", f"{pkg}={stamp}"]
		project.run(cmd, cwd=d)
		project.run(["git", "diff", "--stat", "--", f"{self.project_dir}/pyproject.toml", f"{self.project_dir}/uv.lock"],
		            check=False)
