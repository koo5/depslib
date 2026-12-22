# depslib
audit and manage third-party dependencies

A small library for a project's `scripts/deps.py`: one command-line tool that audits every
lockfile and Docker image with osv-scanner, and refreshes dependencies without ever taking a
version younger than a cooloff window. Standard library only (Python 3.10+).

**Policy:**
- **Cooloff:** never resolve a version published in the last N days (default 14).
- **Minimal fix:** for CVE work, move only the vulnerable packages, to the reported fix
  version, not everything to latest.

## Use

Add this repo as a git submodule at `scripts/depslib`, pinned by its gitlink and bumped on
purpose:

```sh
git submodule add https://github.com/koo5/depslib scripts/depslib
```

Then write a short `scripts/deps.py` that declares what the project has:

```python
#!/usr/bin/env python3
"""Dependency audit + cooloff-aware refresh for every lockfile in the repo.

Usage: `scripts/deps.py --help` lists the commands with examples.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "depslib"))
from depslib import Cooloff, bun, osv, script, uvproject  # noqa: E402

if __name__ == "__main__":
	script(__file__, __doc__, [
		osv.Audit(extra=["docs/requirements.txt"]),   # lockfiles no command below maintains
		osv.Images(),                                  # every image running on this host
		Cooloff(),
		uvproject.UvProject("backend"),               # backend/pyproject.toml + uv.lock
		bun.BunUpdate("web", name="web", example_dep="svelte"),
	])
```

`audit` scans every other command's lockfiles plus the `extra` ones. `cooloff` prints the
window and every other command's status. `--help` lists every command with examples, and
`-n` prints the commands that would run, without running them.

**Tools each module runs** (checked when a command runs, not under `-n`):

| module | commands | needs |
|---|---|---|
| `depslib.core` | `Project` (root, `run()` with `--dry-run`), `main()`, `script()`, `Command`, `Cooloff`, `need`, `cutoff`, `now` | — |
| `depslib.osv` | `Audit` (osv-scanner over lockfiles; optional `osv-scanner.toml` accept-list with `--all-vulns`), `Images` (over docker images, by image id; `--json-dir`, optionally also as `--output-dir`) | `osv-scanner`; `docker` for `Images` |
| `depslib.uvpip` | `RequirementsLocks`: hash-pinned `requirements.txt` locks via `uv pip compile` | `uv` |
| `depslib.uvproject` | `UvProject`: a uv project, advancing `exclude-newer` in `pyproject.toml`, then `uv lock` | `uv`, `git` |
| `depslib.bun` | `BunUpdate`: `bun update` within ranges, refusing non-direct names, restoring the declared ranges | `bun`, `git` |
| `depslib.cargo` | `CargoPrecise`: `cargo update -p X --precise Y`, one crate per call, with crates.io publish dates | `cargo`, `git`, network access to crates.io |

(`git` only for the `git diff --stat` each refresh ends with.)

## How each toolchain is aged

- **uv project** (`uvproject`): `exclude-newer` is a fixed date in `pyproject.toml`. It must
  be there, not only on the CLI: uv stamps it into `uv.lock`, and a later plain
  `uv lock`/`uv sync`/`uv add` with a different value throws the whole lockfile away and
  re-resolves from scratch. So a refresh means "advance the date, then upgrade".
- **requirements.txt** (`uvpip`): a requirements.txt can't store the cooloff, so
  `--exclude-newer <cutoff>` is passed on every run. It overrides any `UV_EXCLUDE_NEWER`, so
  the result doesn't depend on who runs it. The existing pins are the preferences: `X==1.2`
  moves X, and only what X's new version requires. To add a package, list it in
  `requirements.in`, then name it the same way.
- **bun** (`bun`): `minimumReleaseAge` in `bunfig.toml` is relative, so there's nothing to
  advance. `bun update <name>` has two traps, which are guarded against: a name that is NOT a
  direct dependency gets ADDED to package.json, and a direct dependency's range gets
  rewritten to the resolved version.
- **cargo** (`cargo`): no cooloff at all. One `cargo update -p X --precise Y` per crate
  (cargo rejects several `--precise` in one call), printing the crates.io publish date so
  the age can be checked by eye.

**osv-scanner** is assumed to be the snap build. Its recursive walk dies on `$HOME`
dotfiles, so lockfiles are always passed explicitly. It also can't see the docker CLI, so
images are `docker save`d to a tarball under `$HOME` (not `/tmp`, which a snap sees as its
own private one) and scanned with `--archive`. Reports are written by depslib, since the
snap can't write outside `$HOME` either. A non-snap osv-scanner works the same way.

## Tests

`python3 -m unittest discover -s tests`. A project moving onto depslib (or onto a new
version) can check itself by recording its `deps.py -n …` output over a fixed list of
argument lists, before and after: the commands, messages and exit codes should be the same.

## License

AGPL-3.0, see `LICENSE`.
