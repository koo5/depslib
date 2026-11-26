# depslib
audit and manage third-party dependencies

The shared part of each project's `scripts/deps.py`. Standard library only (Python 3.10+).

**Policy:**
- **Cooloff:** never resolve a version published in the last N days (default 14).
- **Minimal fix:** for CVE work, move only the vulnerable packages, to the reported fix
  version, not everything to latest.

**Use:** a project adds this repo as a git submodule at `scripts/depslib`, pinned by its
gitlink and bumped on purpose. It keeps a short `scripts/deps.py` that declares what it has
and ends with `depslib.script(__file__, __doc__, [commands])`. `audit` scans every other
command's lockfiles plus the `extra` ones it's given; `cooloff` prints every other
command's status. `accounts-assessor`'s `scripts/deps.py` is an example.

**How each toolchain is aged:**
- **uv project** (`uvproject`): `exclude-newer` is a fixed date in `pyproject.toml`. It must
  be there, not only on the CLI: uv stamps it into `uv.lock`, and a later plain
  `uv lock`/`uv sync`/`uv add` with a different value throws the whole lockfile away and
  re-resolves from scratch. So a refresh means "advance the date, then upgrade".
- **requirements.txt** (`uvpip`): a requirements.txt can't store the cooloff, so
  `--exclude-newer <cutoff>` is passed on every run. It overrides any `UV_EXCLUDE_NEWER`, so
  the result doesn't depend on who runs it. The existing pins are the preferences: `X==1.2`
  moves X, and only what X's new version requires.
- **bun** (`bun`): `minimumReleaseAge` in `bunfig.toml` is relative, so there's nothing to
  advance. `bun update <name>` has two traps, which are guarded against: a name that is NOT a
  direct dependency gets ADDED to package.json, and a direct dependency's range gets
  rewritten to the resolved version.
- **cargo** (`cargo`): no cooloff at all. One `cargo update -p X --precise Y` per crate
  (cargo rejects several `--precise` in one call), printing the crates.io publish date so
  the age can be checked by eye.

**osv-scanner** is the snap build. Its recursive walk dies on `$HOME` dotfiles, so lockfiles
are always passed explicitly. It also can't see the docker CLI, so images are `docker save`d
to a tarball under `$HOME` (not `/tmp`, which a snap sees as its own private one) and
scanned with `--archive`; reports are written by depslib, since the snap can't write outside
`$HOME` either.

| module | commands |
|---|---|
| `depslib.core` | `Project` (root, `run()` with `--dry-run`), `main()`, `Command`, `need`, `cutoff`, `now` |
| `depslib.osv` | `Audit` (osv-scanner over lockfiles; optional `osv-scanner.toml` accept-list with `--all-vulns`), `Images` (over docker images, by image id; `--json-dir`, optionally also as `--output-dir`) |
| `depslib.uvpip` | `RequirementsLocks`: hash-pinned `requirements.txt` locks via `uv pip compile` |
| `depslib.uvproject` | `UvProject`: a uv project, advancing `exclude-newer` in `pyproject.toml`, then `uv lock` |
| `depslib.bun` | `BunUpdate`: `bun update` within ranges, refusing non-direct names, restoring the declared ranges |
| `depslib.cargo` | `CargoPrecise`: `cargo update -p X --precise Y`, one crate per call, with crates.io publish dates |

**Tests:** `python3 -m unittest discover -s tests`. A project's migration is checked by
running its `deps.py -n …` before and after over the same argument lists: the commands,
messages and exit codes must be the same.
