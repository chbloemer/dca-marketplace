#!/usr/bin/env python3
"""Story gate — what decides a stage. Its usage: `dca_factory/delivery/adapter/incoming/gate/gate_command.py`, wired by
`dca_factory/infrastructure/gate.py`."""
import os, sys
if sys.version_info < (3, 12):                    # the package's syntax needs it; say so before an import fails
    sys.exit(f"dca-factory: needs Python 3.12 or newer — {sys.executable} is {sys.version.split()[0]}")
sys.pycache_prefix = sys.pycache_prefix or os.path.join(os.path.expanduser("~"), ".cache", "dca-factory")  # bytecode, never in the project
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dca_factory.sharedkernel.adapter.outgoing.platform.processes import enter_process  # noqa: E402
from dca_factory.infrastructure.gate import main  # noqa: E402

if __name__ == "__main__":
    enter_process()
    sys.exit(main(sys.argv[1:]))
