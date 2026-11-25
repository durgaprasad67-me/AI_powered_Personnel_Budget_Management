#!/usr/bin/env python3
"""
FinSight AI - User ID Scoping Migration Script (Backend scripts wrapper)
"""
import sys
from pathlib import Path

# Run root migration script
root_script = Path(__file__).resolve().parent.parent.parent / "scripts" / "migrate_add_user_id.py"
if not root_script.exists():
    root_script = Path(__file__).resolve().parent / "migrate_add_user_id.py"

with open(root_script, "r", encoding="utf-8") as f:
    code = compile(f.read(), str(root_script), "exec")
    exec(code)
