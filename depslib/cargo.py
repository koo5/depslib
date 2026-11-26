"""cargo, which has no cooloff at all.

One `cargo update -p X --precise Y` per crate (cargo rejects several --precise in one call),
printing the crates.io publish date so the age can be checked by eye.
"""

import datetime as dt
import json
import sys
import urllib.request

from .core import Command


def crate_published(name, version, user_agent):
	try:
		req = urllib.request.Request(f"https://crates.io/api/v1/crates/{name}/versions",
		                             headers={"User-Agent": user_agent})
		for v in json.load(urllib.request.urlopen(req, timeout=15))["versions"]:
			if v["num"] == version:
				return v["created_at"][:10]
	except Exception:
		pass
	return None


class CargoPrecise(Command):
	"""`crate_dir` (relative to the root) holds Cargo.toml and Cargo.lock. crates.io asks API
	clients for a User-Agent naming them: `user_agent`."""

	def __init__(self, crate_dir, user_agent, name="cargo", help="cargo update -p X --precise Y, one crate per call",
	             examples=None):
		super().__init__(name, help, examples=examples)
		self.crate_dir, self.user_agent = crate_dir, user_agent
		if examples is None:
			self.examples = [("tauri==2.11.1 rand@0.8.5==0.8.6", "one cargo update --precise per crate, crates.io date printed")]

	def lockfiles(self, project):
		return [f"{self.crate_dir}/Cargo.lock"]

	def cooloff_status(self, project):
		return (self.name, f"no cooloff support; check crates.io dates by hand (deps.py {self.name} prints them)")

	def add_arguments(self, p):
		p.add_argument("specs", nargs="*", help="crate==version, or crate@oldver==version for multi-version crates")

	def __call__(self, project, args):
		n = self.name
		if not args.specs:
			sys.exit(f"{n}: give crate specs: tauri==2.11.1 rand@0.8.5==0.8.6 ...")
		project.need("cargo")
		limit = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=project.days)
		for spec in args.specs:
			if "==" not in spec:
				sys.exit(f"{n}: {spec}: need crate==version (cargo has no cooloff; pick the version yourself)")
			pkg, version = spec.split("==", 1)
			published = crate_published(pkg.split("@")[0], version, self.user_agent)
			if published:
				age = "YOUNGER than the cooloff window" if dt.date.fromisoformat(published) > limit else "ok"
				print(f"{pkg} {version}: published {published} ({age})")
			else:
				# not "ok": the age is unknown, so check it on crates.io before relying on it
				print(f"{pkg} {version}: publish date unknown (crates.io lookup failed, or no such version)")
			project.run(["cargo", "update", "-p", pkg, "--precise", version], cwd=project.root / self.crate_dir)
		project.run(["git", "diff", "--stat", "--", f"{self.crate_dir}/Cargo.lock"], check=False)
