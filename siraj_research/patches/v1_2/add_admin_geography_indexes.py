"""Create the geography indexes (kept so the Patch Log of existing sites stays valid).

The index list lives in ``setup.install`` and is applied after every install
and migrate, because ``install-app`` marks patches as done without running them.
"""

from siraj_research.setup.install import ensure_indexes as execute
