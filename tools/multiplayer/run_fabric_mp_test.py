#!/usr/bin/env python3
"""
Backwards-compatible entrypoint for the portable 1.21.11 multiplayer EMI regression runner.

Defaults to --loader fabric so existing Fabric invocations continue to work unchanged,
while also supporting --loader neoforge via the shared runner in run_mp_test.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_mp_test import main


if __name__ == "__main__":
    raise SystemExit(main(default_loader="fabric"))
