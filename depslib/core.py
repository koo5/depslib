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
		self.commands = []  # set by main(): audit and cooloff ask the others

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

	def need(self, tool):
		"""Exit with a message if `tool` isn't on PATH, rather than a traceback when it's run.
		Not under --dry-run, which only prints the commands."""
		if not self.dry_run:
			need(tool)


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
	function `fn(project, args)` (and an optional `arguments(parser)`).

	`examples`: [(args, comment)], shown in --help as `scripts/deps.py NAME ARGS  # comment`.
	Each driver has defaults; passing `examples` replaces them. `refresh_all`: the command
	takes --all, so --help's generic --days / -n examples use it."""

	refresh_all = False

	def __init__(self, name, help, fn=None, arguments=None, examples=None):
		self.name, self.help, self._fn, self._arguments = name, help, fn, arguments
		self.examples = list(examples) if examples is not None else []

	def add_arguments(self, p):
		if self._arguments:
			self._arguments(p)

	def __call__(self, project, args):
		return self._fn(project, args)

	def lockfiles(self, project):
		"""The lockfiles this command maintains (paths relative to the root), for `audit`."""
		return []

	def cooloff_status(self, project):
		"""(label, how this command's toolchain is aged right now), for `cooloff`; None: nothing to say."""
		return None


class Cooloff(Command):
	"""The window, then each other command's cooloff_status(), then `notes` (label, text)."""

	def __init__(self, notes=(), name="cooloff", help="show the cooloff window vs. today", examples=None):
		super().__init__(name, help, examples=examples)
		self.notes = list(notes)
		if examples is None:
			self.examples = [("", "show the window vs. today")]

	def __call__(self, project, args):
		rows = [("window", f"{project.days} days -> cutoff {cutoff(project.days)}")]
		rows += [s for c in project.commands if (s := c.cooloff_status(project))]
		rows += self.notes
		width = max(len(label) for label, _ in rows) + 2
		for label, text in rows:
			print(f"{label + ':':{width}}{text}")


USAGE_COLUMN = 51  # where the `# comment` of an example line starts


def example_lines(project, name, examples):
	out = []
	for args, comment in examples:
		cmd = f"    {project.script} {name}" + (f" {args}" if args else "")
		out.append(f"{cmd:{USAGE_COLUMN - 1}} # {comment}" if comment else cmd)
	return out


def usage(project, commands):
	"""The usage block: every command's examples, then --days and -n on the first command that
	takes --all."""
	lines = [l for c in commands for l in example_lines(project, c.name, c.examples)]
	refresh = next((c for c in commands if c.refresh_all), None)
	if refresh:
		lines += example_lines(project, f"--days 30 {refresh.name}", [("--all", "wider window for this run")])
		lines += example_lines(project, f"-n {refresh.name}", [("--all", "print the commands, run nothing")])
	return "Usage:\n" + "\n".join(lines)


def main(project, description, commands, argv=None):
	ap = argparse.ArgumentParser(description=description, epilog=usage(project, commands),
	                             formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("--days", type=int, default=project.cooloff_days,
	                help=f"cooloff window (default {project.cooloff_days})")
	ap.add_argument("-n", "--dry-run", action="store_true", help="print commands, change nothing")
	sub = ap.add_subparsers(dest="cmd", required=True)
	project.commands = list(commands)
	for c in commands:
		p = sub.add_parser(c.name, help=c.help, formatter_class=argparse.RawDescriptionHelpFormatter,
		                   epilog=("Examples:\n" + "\n".join(example_lines(project, c.name, c.examples))) if c.examples else None)
		c.add_arguments(p)
		p.set_defaults(fn=c)
	args = ap.parse_args(argv)
	project.days, project.dry_run = args.days, args.dry_run
	args.fn(project, args)


def script(file, doc, commands, cooloff_days=14, argv=None):
	"""The whole of a project's scripts/deps.py after its declarations:
	`script(__file__, __doc__, [...commands])`. The root is the directory above the script's,
	the description is the docstring's first paragraph."""
	path = Path(file).resolve()
	root = path.parent.parent
	project = Project(root, script=str(path.relative_to(root)), cooloff_days=cooloff_days)
	main(project, doc.split("\n\n")[0], commands, argv=argv)
