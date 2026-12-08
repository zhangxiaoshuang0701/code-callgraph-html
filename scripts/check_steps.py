#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check that every implementation step is explained in enough detail.

Usage: python check_steps.py <spec.json>

Rule: each step's `d` must be at least 60 characters (80+ recommended) and should
cover what / why / parameters / boundary. One-sentence steps are rejected.
"""
import json
import sys
from pathlib import Path

MIN = 60
REC = 80

def main():
    if len(sys.argv) < 2:
        print("usage: check_steps.py spec.json")
        return 2
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    total = 0
    short = []
    below_rec = 0
    for f in spec["functions"]:
        for i, s in enumerate(f.get("steps", [])):
            total += 1
            n = len(s.get("d", ""))
            if n < MIN:
                short.append((f["id"], i + 1, n, s.get("d", "")))
            elif n < REC:
                below_rec += 1
    print(f"steps={total} below_min({MIN})={len(short)} below_rec({REC})={below_rec}")
    for fid, idx, n, text in short:
        print(f"  SHORT {fid} step{idx}: {n} chars | {text[:40]}")
    return 1 if short else 0

if __name__ == "__main__":
    sys.exit(main())
