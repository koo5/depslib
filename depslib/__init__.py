"""depslib: the shared part of each project's scripts/deps.py (dependency audit and
cooloff-aware, minimal refresh). Standard library only.

Policy it implements:
  - cooloff: never resolve a version published in the last `cooloff_days`
  - minimal-fix: for CVE work move only the vulnerable packages, to the reported fix
    version -- not "everything to latest"

A project vendors this repo as a git submodule at scripts/depslib (pinned by its gitlink,
bumped on purpose) and keeps a short scripts/deps.py with its own lockfiles, locks and
commands:

    sys.path.insert(0, str(Path(__file__).resolve().parent / "depslib"))
    from depslib import Cooloff, osv, script, uvpip
    script(__file__, __doc__, [osv.Audit(extra=[...]), osv.Images(), Cooloff(), uvpip.RequirementsLocks({...})])

`audit` scans every other command's lockfiles() plus its `extra`; `cooloff` prints every
other command's cooloff_status().
"""

from .core import Command, Cooloff, Project, cutoff, main, need, now, script

__all__ = ["Command", "Cooloff", "Project", "cutoff", "main", "need", "now", "script"]
