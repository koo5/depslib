"""The project, its command runner, and the CLI that a project's scripts/deps.py builds.

A project's script declares what it has (lockfiles, locks, its own commands) and calls
`main(project, description, commands)`. Every command gets `(project, args)`.
"""

import argparse
import datetime as dt
import shutil
import subprocess
import sys
from pathlib import Path


class Project:
	"""A repository using depslib.

	root          the repository root; commands run relative to it
	script        the calling script's path relative to root, as written into generated
	              files' headers ("scripts/deps.py")
	cooloff_days  default --days: never resolve a version published within this window
	"""

	def __init__(self, root, script="scripts/deps.py", cooloff_days=14):
		self.root = Path(root).resolve()
		self.script = script
		self.cooloff_days = cooloff_days
		self.dry_run = False  # set by main() from -n/--dry-run
		self.days = cooloff_days  # set by main() from --days

	def run(self, cmd, cwd=None, check=True, stdout_to=None):
		"""Run cmd in cwd (default: root), echoing it to stderr; under --dry-run, only echo.

		stderr, because stdout belongs to the command (e.g. `audit --json` is parsed by
		callers). stdin is /dev/null: nothing here is interactive, and a command that reads
		stdin would otherwise eat a caller's input. `stdout_to`: a file for the command's
		stdout, shown in the echo as `> FILE`, so a dry run shows it too."""
		cwd = Path(cwd) if cwd is not None else self.root
		print(f"$ (cd {cwd.relative_to(self.root) if cwd != self.root else '.'} && {' '.join(cmd)})"
		      + (f" > {stdout_to}" if stdout_to else ""), file=sys.stderr, flush=True)
		if self.dry_run:
			return 0
		if stdout_to is None:
			return subprocess.run(cmd, cwd=cwd, check=check, stdin=subprocess.DEVNULL).returncode
		with open(stdout_to, "wb") as out:
			return subprocess.run(cmd, cwd=cwd, check=check, stdin=subprocess.DEVNULL, stdout=out).returncode


def need(tool):
	if shutil.which(tool) is None:
		sys.exit(f"{tool} not found on PATH")


def cutoff(days):
	"""UTC midnight `days` ago, in the form uv takes for --exclude-newer and stores in uv.lock."""
	d = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=days)
	return f"{d.isoformat()}T00:00:00Z"


def now():
	"""This second, UTC, for --exclude-newer-package PKG=now (exempting PKG from the cooloff)."""
	return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Command:
	"""A subcommand: `name`, `help`, `add_arguments(parser)`, and `__call__(project, args)`.

	For a project's own one-off commands, `Command(name, help, fn, arguments=None)` wraps a
	function `fn(project, args)` (and an optional `arguments(parser)`)."""

	def __init__(self, name, help, fn=None, arguments=None):
		self.name, self.help, self._fn, self._arguments = name, help, fn, arguments

	def add_arguments(self, p):
		if self._arguments:
			self._arguments(p)

	def __call__(self, project, args):
		return self._fn(project, args)


def main(project, description, commands, argv=None):
	ap = argparse.ArgumentParser(description=description)
	ap.add_argument("--days", type=int, default=project.cooloff_days,
	                help=f"cooloff window (default {project.cooloff_days})")
	ap.add_argument("-n", "--dry-run", action="store_true", help="print commands, change nothing")
	sub = ap.add_subparsers(dest="cmd", required=True)
	for c in commands:
		p = sub.add_parser(c.name, help=c.help)
		c.add_arguments(p)
		p.set_defaults(fn=c)
	args = ap.parse_args(argv)
	project.days, project.dry_run = args.days, args.dry_run
	args.fn(project, args)
