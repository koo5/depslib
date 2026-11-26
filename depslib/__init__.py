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
    from depslib import Project, main, osv, uvpip
    project = Project(root=Path(__file__).resolve().parent.parent)
    main(project, __doc__.split("\\n\\n")[0], [osv.Audit([...]), osv.Images(), uvpip.RequirementsLocks({...})])
"""

from .core import Command, Project, cutoff, main, need, now

__all__ = ["Command", "Project", "cutoff", "main", "need", "now"]
