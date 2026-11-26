# depslib
audit and manage third-party dependencies

The shared part of each project's `scripts/deps.py`. Standard library only (Python 3.10+).

**Policy:**
- **Cooloff:** never resolve a version published in the last N days (default 14).
- **Minimal fix:** for CVE work, move only the vulnerable packages, to the reported fix
  version, not everything to latest.

**Use:** a project adds this repo as a git submodule at `scripts/depslib`, pinned by its
gitlink and bumped on purpose. It keeps a short `scripts/deps.py` that declares what it has
(its lockfiles, its locks, its own commands) and calls `depslib.main()`.
`accounts-assessor`'s `scripts/deps.py` is an example.

| module | commands |
|---|---|
| `depslib.core` | `Project` (root, `run()` with `--dry-run`), `main()`, `Command`, `need`, `cutoff`, `now` |
| `depslib.osv` | `Audit` (osv-scanner over lockfiles), `Images` (over docker images, by image id) |
| `depslib.uvpip` | `RequirementsLocks`: hash-pinned `requirements.txt` locks via `uv pip compile` |

Still to come, as each project migrates:
- hillview's uv project lock (`exclude-newer` in `pyproject.toml`), bun and cargo drivers;
- upstream's `osv-scanner.toml` (accepted findings with `ignoreUntil`), and its
  `--output-dir` as an alias of `--json-dir`.

**Tests:** `python3 -m unittest discover -s tests`. A project's migration is checked by
running its `deps.py -n …` before and after over the same argument lists: the commands,
messages and exit codes must be the same.
