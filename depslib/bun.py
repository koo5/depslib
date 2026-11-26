"""bun, aged by `minimumReleaseAge` in bunfig.toml (relative, so nothing to advance).

`bun update <name>` has two traps this guards against: a name that is NOT a direct
dependency gets ADDED to package.json as one, and a direct dependency gets its range
rewritten to the resolved version.
"""

import json
import re
import sys

from .core import Command


class BunUpdate(Command):
	"""`package_dir` (relative to the root) holds package.json and bun.lock."""

	def __init__(self, package_dir, name="frontend", help="bun update within ranges; declared ranges restored afterwards",
	             example_dep=None, examples=None):
		super().__init__(name, help, examples=examples)
		self.package_dir = package_dir
		if examples is None:
			self.examples = [("", f"bun update in {package_dir} (all, within ranges); ranges restored after")] + (
				[(example_dep, "same, one direct dep (non-direct names are refused)")] if example_dep else [])

	def lockfiles(self, project):
		return [f"{self.package_dir}/bun.lock"]

	def cooloff_status(self, project):
		bunfig = project.root / self.package_dir / "bunfig.toml"
		m = re.search(r"minimumReleaseAge\s*=\s*(\d+)", bunfig.read_text()) if bunfig.exists() else None
		return (self.name, f"minimumReleaseAge = {m.group(1)} ({int(m.group(1)) // 86400} days) in {self.package_dir}/bunfig.toml"
		        if m else f"NO minimumReleaseAge in {self.package_dir}/bunfig.toml: bun resolves without a cooloff")

	def add_arguments(self, p):
		p.add_argument("packages", nargs="*", help="direct dependencies only; empty = all")

	def __call__(self, project, args):
		project.need("bun")
		d = project.root / self.package_dir
		pkg_json = d / "package.json"
		before = pkg_json.read_bytes()
		declared = json.loads(before)
		direct = set(declared.get("dependencies", {})) | set(declared.get("devDependencies", {}))
		bad = [p for p in args.packages if p not in direct]
		if bad:
			sys.exit(f"{self.name}: not direct dependencies (bun update would ADD them): {' '.join(bad)}\n"
			         "         for a transitive CVE floor, add it to package.json \"overrides\" and run bun install")
		project.run(["bun", "update", *args.packages], cwd=d)
		if not project.dry_run and pkg_json.read_bytes() != before:
			# bun rewrote the updated deps' ranges to the resolved versions. The
			# lock keeps the resolution; the declared range is ours to decide.
			pkg_json.write_bytes(before)
			print("package.json ranges restored (bun had rewritten them); re-syncing lock")
			project.run(["bun", "install"], cwd=d)
		project.run(["git", "diff", "--stat", "--", f"{self.package_dir}/package.json", f"{self.package_dir}/bun.lock"],
		            check=False)
