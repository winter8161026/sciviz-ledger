#!/usr/bin/env python3
"""Text-only entry point for SciViz Ledger."""
from __future__ import annotations

import sys
from pathlib import Path

# A Skill installation is often read-only; do not try to own/write bytecode
# caches beside the audited text files.
sys.dont_write_bytecode = True

# Make the sibling package importable when this file is invoked by absolute path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sciviz.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
