#!/usr/bin/env python3
"""
Data quality checks for an OHLCV file before trusting any analysis.

Checks: parseable rows, duplicates, non-monotonic time, gaps (when --tf is given),
impossible OHLC (high < max(open, close) or low > min(open, close)), negative/zero
prices, negative or all-zero volume, missing required columns.

Usage
  python3 validate_data.py data/BTCUSDT.csv --tf 1h
  python3 validate_data.py data.json --json
Exit code 0 = clean (or warnings only), 1 = errors found.
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
from mtf import tf_minutes  # noqa: E402


def to_dt(s):
    s = str(s).strip()
    if s.isdigit():
        v = int(s)
        if v > 1e12:
            v //= 1000
        return v
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            from datetime import datetime
            return int(datetime.strptime(s[:len(fmt) + 2 if "%z" in fmt else len(fmt)], fmt).timestamp())
        except ValueError:
            continue
    return None


def validate(path, tf=None):
    issues = []
    try:
        t, o, h, l, c, v = scan.load_any(path)
    except Exception as e:  # noqa: BLE001
        return {"file": path, "errors": ["cannot parse: %s" % e], "warnings": [], "rows": 0}
    n = len(c)
    if n == 0:
        issues.append("no rows parsed")
    for i in range(n):
        if h[i] < max(o[i], c[i]) or l[i] > min(o[i], c[i]) or h[i] < l[i]:
            issues.append("bad OHLC at bar %d (time %s)" % (i, t[i]))
            if len(issues) > 20:
                break
    for i in range(n):
        if min(o[i], h[i], l[i], c[i]) <= 0:
            issues.append("non-positive price at bar %d" % i); break
        if v[i] < 0:
            issues.append("negative volume at bar %d" % i); break
    warnings = []
    if all(x == 0 for x in v):
        warnings.append("volume is zero on every bar — indicator volume checks will be blind")
    # duplicates / order / gaps via timestamps
    ts = [to_dt(x) for x in t]
    if all(x is not None for x in ts):
        dup = sum(1 for i in range(1, n) if ts[i] == ts[i - 1])
        if dup:
            issues.append("%d duplicate timestamps" % dup)
        back = sum(1 for i in range(1, n) if ts[i] < ts[i - 1])
        if back:
            issues.append("%d non-monotonic timestamps (time goes backwards)" % back)
        if tf:
            step = tf_minutes(tf) * 60
            gaps = [i for i in range(1, n) if ts[i] - ts[i - 1] > step * 1.5]
            if gaps:
                warnings.append("%d gap(s) larger than the timeframe (e.g. bar %d)" % (len(gaps), gaps[0]))
    else:
        warnings.append("time column is not machine-readable — gap checks skipped")
    return {"file": path, "rows": n, "errors": issues[:25], "warnings": warnings,
            "ok": len(issues) == 0}


def main():
    ap = argparse.ArgumentParser(description="Validate an OHLCV file")
    ap.add_argument("file"); ap.add_argument("--tf", help="timeframe for gap checks, e.g. 1h")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = validate(a.file, a.tf)
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print("VALIDATE  %s   rows=%d   %s" % (os.path.basename(a.file), r["rows"], "OK" if r["ok"] else "ERRORS"))
        for e in r["errors"]:
            print("  ✗ " + e)
        for w in r["warnings"]:
            print("  ! " + w)
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
