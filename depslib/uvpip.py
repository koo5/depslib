"""Hash-pinned requirements.txt locks, made with `uv pip compile`, aged and minimal.

Each lock is a directory with requirements.in and the generated requirements.txt. A
requirements.txt can't store the cooloff the way uv.lock stores exclude-newer, so
`--exclude-newer <cutoff>` is passed explicitly on every run (it overrides any
UV_EXCLUDE_NEWER in the environment, so the result doesn't depend on who runs it). The
existing pins are the preferences: `X==1.2` moves X (and only what X's new version
requires), and leaves the rest. To add a package, list it in requirements.in and name it
the same way: it and what it requires are added, and the rest is left.
"""

import os
import re
import sys

from .core import Command, cutoff, now

# PEP 508 distribution name at the start of a requirement / --upgrade-package spec.
NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


def normalize(name):
	"""PEP 503 normalized name."""
	return re.sub(r"[-_.]+", "-", name).lower()


def pinned_names(requirements):
	"""Normalized names of the packages a requirements file names: those a generated
	requirements.txt pins, or those a requirements.in lists."""
	names = set()
	for line in requirements.read_text().splitlines():
		if line[:1].isspace() or line.startswith(("#", "-")) or not line.strip():
			continue  # continuation lines (--hash, # via), comments, options
		m = NAME_RE.match(line)
		if m:
			names.add(normalize(m.group(0)))
	return names


class RequirementsLocks(Command):
	"""`locks`: {dir relative to the root: (python version it's resolved for, packages to
	leave out of the output)}.

	Given package specs, it re-locks only the locks that pin one of them, or whose
	requirements.in lists one (so that a package just listed there is added), moving only those.
	The generated header names this command and its cutoff, so the file says how to
	reproduce it."""

	refresh_all = True

	def __init__(self, locks, name="python",
	             help="uv pip compile the requirements.txt locks, aged, moving only what's asked",
	             example="urllib3==2.6.3 h2", examples=None):
		super().__init__(name, help, examples=examples)
		self.locks, self.example = dict(locks), example
		if examples is None:
			spec = example.split()[0]
			pkg = NAME_RE.match(spec).group(0)
			self.examples = [
				(spec, f"every lock that pins {pkg}: move it, nothing else"),
				(f"{pkg} --lock {next(iter(self.locks))}", "only that lock"),
				("--all", "every package in every lock, still aged"),
				(f"{pkg} --young {pkg}", "exempt a package whose fix is younger than the window"),
			]

	def lockfiles(self, project):
		return [f"{d}/requirements.txt" for d in self.locks]

	def cooloff_status(self, project):
		env = os.environ.get("UV_EXCLUDE_NEWER")
		return (self.name, f"--exclude-newer {cutoff(project.days)} passed on every run"
		        + (f" (UV_EXCLUDE_NEWER={env} in the environment is overridden)" if env else ""))

	def add_arguments(self, p):
		p.add_argument("packages", nargs="*", help=f"uv --upgrade-package specs, e.g. {self.example.split()[0]}")
		p.add_argument("--all", action="store_true", help="upgrade everything (still aged)")
		p.add_argument("--lock", action="append", default=[], metavar="DIR",
		               help="only this lock dir (repeatable); default: every lock that pins the package, "
		                    "or whose requirements.in lists it")
		p.add_argument("--young", action="append", default=[], metavar="PKG",
		               help="exempt PKG from the cooloff (its CVE fix is younger than the window)")

	def __call__(self, project, args):
		n = self.name
		if not args.packages and not args.all:
			sys.exit(f"{n}: give package specs ({self.example} ...) or --all")
		project.need("uv")
		unknown = [d for d in args.lock if d not in self.locks]
		if unknown:
			sys.exit(f"{n}: not a known lock dir: {' '.join(unknown)} (known: {' '.join(self.locks)})")
		specs = {}
		for spec in args.packages:
			m = NAME_RE.match(spec)
			if not m:
				sys.exit(f"{n}: can't read a package name from {spec!r}")
			specs[spec] = normalize(m.group(0))
		limit = cutoff(project.days)
		stamp = now()
		touched = []
		for d in (args.lock or self.locks):
			python_version, no_emit = self.locks[d]
			lock = project.root / d / "requirements.txt"
			if args.all:
				upgrade = ["--upgrade"]
			else:
				# requirements.in too: a package listed there that the lock doesn't pin yet is added.
				have = pinned_names(lock) | pinned_names(lock.with_name("requirements.in"))
				# -P for a package in neither would add nothing; skip the lock rather than
				# re-resolving it for no reason.
				upgrade = [a for spec, name in specs.items() if name in have for a in ("--upgrade-package", spec)]
				if not upgrade:
					continue
			what = "--all" if args.all else " ".join(spec for spec, name in specs.items() if name in have)
			# --quiet: uv would also echo the whole lockfile to stdout
			cmd = ["uv", "pip", "compile", "--quiet", "--no-python-downloads", "--generate-hashes",
			       "--python-version", python_version, "--exclude-newer", limit,
			       "--custom-compile-command", f"{project.script} {n} --lock {d} {what}  (exclude-newer {limit})",
			       *upgrade]
			for pkg in no_emit:
				cmd += ["--no-emit-package", pkg]
			for pkg in args.young:
				cmd += ["--exclude-newer-package", f"{pkg}={stamp}"]
			cmd += ["requirements.in", "-o", "requirements.txt"]
			project.run(cmd, cwd=project.root / d)
			touched.append(f"{d}/requirements.txt")
		if not touched:
			sys.exit(f"{n}: none of the locks pins, and none of their requirements.in lists, "
			         + " ".join(sorted(set(specs.values()))))
		project.run(["git", "diff", "--stat", "--", *touched], check=False)
