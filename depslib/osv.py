"""osv-scanner over lockfiles (`audit`) and docker images (`images`).

osv-scanner is the snap build: its recursive walk dies on $HOME dotfiles, so lockfiles are
always passed explicitly; it also cannot see the docker CLI, so images are `docker save`d to
a tarball under $HOME (not /tmp, which a snap sees as its own private one) and scanned with
--archive.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .core import Command


class Audit(Command):
	"""osv-scanner over every lockfile that exists: those the other commands maintain (their
	lockfiles()), then `extra` (paths relative to the root) for lockfiles no command maintains.

	`config`: an osv-scanner.toml (relative to the root) of accepted/deferred findings, each
	with an ignoreUntil date so they resurface by themselves. It's passed when it exists;
	--all-vulns leaves it out and shows them too."""

	def __init__(self, extra=(), name="audit", help="osv-scanner over every lockfile present", config=None,
	             examples=None):
		super().__init__(name, help, examples=examples)
		self.extra, self.config = list(extra), config
		if examples is None:
			self.examples = [("", "osv-scanner over every lockfile present")] + (
				[("--all-vulns", f"... ignoring {config} (the dated accept-list)")] if config else [])

	def all_lockfiles(self, project):
		seen = []
		for path in [lf for c in project.commands for lf in c.lockfiles(project)] + self.extra:
			if path not in seen:
				seen.append(path)
		return seen

	def add_arguments(self, p):
		p.add_argument("--json", action="store_true")
		if self.config:
			p.add_argument("--all-vulns", action="store_true",
			               help=f"skip {self.config}, show the accepted/deferred findings too")

	def __call__(self, project, args):
		project.need("osv-scanner")
		cmd = ["osv-scanner", "scan", "source"]
		if self.config and (project.root / self.config).exists() and not args.all_vulns:
			cmd += ["--config", self.config]
		for path in self.all_lockfiles(project):
			if (project.root / path).exists():
				cmd += ["-L", path]
		if args.json:
			cmd += ["--format", "json"]
		# exit 1 = vulnerabilities found, which is the answer, not an error
		sys.exit(project.run(cmd, check=False))


def running_images(label=None, none_running="images: no running containers; name the images explicitly"):
	"""{image id: configured ref} of the running containers (only those with `label`, if given).

	Saved by image id, not by the name `docker ps` shows: an image pulled by digest has no
	local tag, so that name can't be `docker save`d. The id is also exactly the image the
	container runs, even if its tag has since moved."""
	cmd = ["docker", "ps", "-q"] + (["--filter", f"label={label}"] if label else [])
	ids = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split()
	if not ids:
		sys.exit(none_running)
	images = {}
	for c in json.loads(subprocess.run(["docker", "inspect", *ids], capture_output=True, text=True, check=True).stdout):
		images.setdefault(c["Image"], c["Config"]["Image"])
	return images


class Images(Command):
	"""osv-scanner over docker images: the given refs or ids, or else the images of the running
	containers (those with `label`, if given).

	Exit code: the worst of osv-scanner's (1 = vulnerabilities found), or 2 if an image couldn't
	be exported: a scan that skipped an image must not exit 0."""

	def __init__(self, label=None, name="images",
	             help="osv-scanner over docker images (default: every image running on this host)",
	             images_help="image refs or ids; empty = the exact images of all running containers",
	             none_running="images: no running containers; name the images explicitly",
	             output_dir_alias=False, running="every image running on this host",
	             example_image="caddy:2-alpine", examples=None):
		super().__init__(name, help, examples=examples)
		self.label, self.images_help, self.none_running = label, images_help, none_running
		self.output_dir_alias = output_dir_alias  # also accept --output-dir, for projects used to that name
		if examples is None:
			self.examples = [
				("", f"osv-scanner over {running}"),
				(example_image, "... or the given images (OS packages + bundled deps)"),
				("--output-dir DIR", "... one osv-scanner JSON report per image into DIR (alias --json-dir)")
				if output_dir_alias else ("--json-dir DIR", "... one osv-scanner JSON report per image into DIR"),
			]

	def add_arguments(self, p):
		p.add_argument("images", nargs="*", help=self.images_help)
		p.add_argument("--json-dir", *(["--output-dir"] if self.output_dir_alias else []), dest="json_dir",
		               metavar="DIR", help="write one osv-scanner JSON report per image into DIR")

	def __call__(self, project, args):
		project.need("osv-scanner")
		images = {i: i for i in args.images} or running_images(self.label, self.none_running)
		# progress goes to stderr, like run()'s commands: stdout is the scanner's report
		print("images: " + " ".join(sorted(images.values())), file=sys.stderr)
		if args.json_dir and not project.dry_run:
			Path(args.json_dir).mkdir(parents=True, exist_ok=True)
		worst = 0
		# under $HOME: the strictly confined snap sees neither /tmp (its own private one) nor
		# other host directories outside $HOME ("no such file or directory")
		work = Path(tempfile.mkdtemp(prefix="osv-images-", dir=Path.home()))
		try:
			for image, ref in sorted(images.items(), key=lambda kv: kv[1]):
				# the short digest keeps two digests of the same image apart (e.g. current vs. candidate)
				name, _, digest = ref.partition("@")
				label = re.sub(r"[^A-Za-z0-9_.-]", "_", name + (f"@{digest.split(':')[-1][:12]}" if digest else ""))
				tar = work / (label + ".tar")
				print(f"\n##### {ref}", file=sys.stderr, flush=True)
				if project.run(["docker", "save", image, "-o", str(tar)], check=False):
					print("(image export failed -- check Docker's error above)", file=sys.stderr)
					worst = max(worst, 2)
					continue
				cmd = ["osv-scanner", "scan", "image", "--archive", str(tar)]
				if args.json_dir:
					# written by this process, not by osv-scanner's --output-file: the snap can't
					# write outside $HOME either
					rc = project.run(cmd + ["--format", "json"], check=False,
					                 stdout_to=Path(args.json_dir) / (label + ".json"))
				else:
					rc = project.run(cmd, check=False)
				worst = max(worst, rc)
				tar.unlink(missing_ok=True)
		finally:
			shutil.rmtree(work, ignore_errors=True)
		sys.exit(worst)
