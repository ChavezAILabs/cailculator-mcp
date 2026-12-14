"""
Profile gate check. Writes src/cailculator_mcp/profiles/<name>/GATES.json.

    python scripts/check_profile_gates.py                  # all non-Template profiles
    python scripts/check_profile_gates.py algebra          # selected profiles

Each manifest names its gate suite (profiles/gates.py):

  algebra (algebra 1.0.0), tests in tests/golden/test_algebra.py and the golden cases:
    A1 Recomputation  the exact basis tables equal the libraries' products (every basis
                      product at 16D and 32D, dense elements at every dimension), and the
                      Clifford and Cayley-Dickson axioms hold; largest relative error recorded
    A2 Goldens        every documented tool has a golden case under this profile, a negative
                      control exists, and every algebra golden passes
    A3 Known results  Lean-verified Canonical Six found by the search; the sedenion count
                      matches de Marrais (42 assessors); the search equals a brute force at
                      16D and 32D; found pairs are zero divisors in the libraries
    A4 Calibration    the relative zero test finds exact zero divisors at every scale and
                      dimension (no false negatives) and flags no perturbed or random pair
                      (no false positives)
    A5 Determinism and provenance

  newsroom (journalism 4.0.0): N1-N5, see newsroom_gates below.

The 2.x "standard" suite (G1-G5) retired in 3.0.0 with analyze_dataset, which its null
series ran through.
"""

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "golden"))
import runner  # noqa: E402  (also puts src/ on sys.path)

PROFILES_DIR = REPO / "src" / "cailculator_mcp" / "profiles"
FP_CEILING = 0.05


def _quiet():
    logging.disable(logging.CRITICAL)
    import warnings
    warnings.filterwarnings("ignore")


# --- Algebra suite (algebra 1.0.0): A1-A5 ---------------------------------------------

ALGEBRA_TESTS = "tests/golden/test_algebra.py"


def algebra_gates(name, manifest):
    import importlib

    # A1: run the table tests in-process so the largest error can be recorded.
    mod = importlib.import_module("test_algebra")
    mod.MAX_ERR.clear()
    ok, summary = _pytest(ALGEBRA_TESTS, "-k", "tables")
    problems = [] if ok else [f"table tests fail: {summary}"]
    from cailculator_mcp.core import zero_divisors as zd
    for fw in zd.FRAMEWORKS:
        for d in zd.DIMENSIONS:
            mod.test_tables_match_library_on_dense_elements(fw, d)
    worst = max(mod.MAX_ERR.values())
    a1 = {"passed": not problems, "max_relative_error": dict(mod.MAX_ERR),
          "details": problems or [f"{summary}; dense products agree to {worst:.1e} (relative)"]}

    # A2: a golden case per documented tool, a negative control, all algebra goldens pass.
    cases = [c for c in runner.load_cases() if c.get("profile") == name]
    problems = [f"no golden case for {t}" for t in manifest.get("documented_uses", [])
                if not any(c["tool"] == t for c in cases)]
    if not any(c.get("null_control") for c in cases):
        problems.append("no negative-control golden case")
    results = {c["id"]: runner.run_inprocess(c["tool"], c["resolved_args"]) for c in cases}
    for c in cases:
        issues = runner.check_case(c, results[c["id"]])
        if issues:
            problems.append(f"{c['id']} fails: {issues[0]}")
    a2 = {"passed": not problems, "cases": len(cases),
          "details": problems or [f"{len(cases)} algebra golden cases pass"]}

    ok, summary = _pytest(ALGEBRA_TESTS, "-k", "known")
    a3 = {"passed": ok, "details": [summary]}
    ok, summary = _pytest(ALGEBRA_TESTS, "-k", "calibration")
    a4 = {"passed": ok, "details": [summary]}

    # A5: goldens identical on rerun, provenance names the profile; plus the pytest checks.
    problems = []
    for c in cases:
        again = runner.run_inprocess(c["tool"], c["resolved_args"])
        if runner.strip_volatile(again) != runner.strip_volatile(results[c["id"]]):
            problems.append(f"{c['id']}: output differs between two identical runs")
        prof = (results[c["id"]].get("provenance") or {}).get("profile") or {}
        if prof.get("name") != name or prof.get("version") != manifest.get("version") or not prof.get("tier"):
            problems.append(f"{c['id']}: provenance.profile = {prof}")
    ok, summary = _pytest(ALGEBRA_TESTS, "-k", "deterministic or provenance")
    if not ok:
        problems.append(f"determinism/provenance tests fail: {summary}")
    a5 = {"passed": not problems,
          "details": problems or [f"{len(cases)} goldens identical on rerun with profile provenance; {summary}"]}
    return {"A1": a1, "A2": a2, "A3": a3, "A4": a4, "A5": a5}


def _write(name, manifest, suite_name, gates, extra):
    record = {
        "profile": name, "profile_version": manifest.get("version"),
        "requested_tier": manifest.get("tier"), "gate_suite": suite_name,
        "all_passed": all(g["passed"] for g in gates.values()), "gates": gates, **extra,
        "golden_suite": runner.suite_version(), "commit": runner.git_commit(),
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (PROFILES_DIR / name / "GATES.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"{name}: {'PASS' if record['all_passed'] else 'FAIL'}  "
          + "  ".join(f"{k}={'pass' if v['passed'] else 'FAIL'}" for k, v in gates.items()), flush=True)
    for k, v in gates.items():
        if not v["passed"]:
            for d in v["details"]:
                print(f"    {k}: {d}")


# --- Newsroom suite (journalism 4.0.0): N1-N5 ----------------------------------------

NEWSROOM_DIR = REPO / "src" / "cailculator_mcp" / "newsroom"
NEWSROOM_TESTS = ["tests/golden/test_newsroom_goldens.py", "tests/golden/test_newsroom_tools.py",
                  "tests/golden/test_newsroom_adapters.py"]


def _pytest(*args):
    import subprocess
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args], cwd=REPO,
                       capture_output=True, text=True)
    summary = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
    return r.returncode == 0, summary


def newsroom_gates(name, manifest):
    """N1 claims, N2 goldens, N3 nulls, N4 determinism, N5 provenance (newsroom spec v2, section 8)."""
    import asyncio
    import importlib

    # N1: every formula ID in the code is documented, and every documented numeric formula is
    # recomputed by an independent implementation (largest error recorded).
    used = set()
    for path in NEWSROOM_DIR.rglob("*.py"):
        used |= set(re.findall(r"F-[A-Z]+-\d", path.read_text(encoding="utf-8")))
    documented = set(re.findall(r"^\| (F-[A-Z]+-\d) \|", (REPO / "docs" / "FORMULAS.md").read_text(encoding="utf-8"),
                                re.MULTILINE))
    problems = [f"{f} used in code but not documented in docs/FORMULAS.md" for f in sorted(used - documented)]
    formulas = importlib.import_module("test_newsroom_formulas")
    try:
        for fn in [getattr(formulas, n) for n in dir(formulas) if n.startswith("test_")]:
            fn()
    except AssertionError as e:
        problems.append(f"independent recomputation failed: {e}")
    n1 = {"passed": not problems, "formulas_documented": sorted(documented),
          "max_relative_error": dict(sorted(formulas.MAX_ERR.items())),
          "details": problems or [f"{len(used)} formulas documented; recomputation max error "
                                  f"{max(formulas.MAX_ERR.values()):.1e}"]}

    # N2: a test that calls each tool, including a negative control and a reconciliation case;
    # all newsroom goldens pass.
    sources = "\n".join((REPO / t).read_text(encoding="utf-8") for t in NEWSROOM_TESTS)
    missing = [t for t in manifest.get("tools", []) if f'"{t}"' not in sources]
    problems = [f"no test calls {t}" for t in missing]
    for needle, what in (("negative_control", "negative control"), ("reconcil", "reconciliation case")):
        if needle not in sources:
            problems.append(f"no {what}")
    ok, summary = _pytest(*NEWSROOM_TESTS)
    if not ok:
        problems.append(f"newsroom goldens fail: {summary}")
    n2 = {"passed": not problems, "tests": summary, "details": problems or [f"every tool covered; {summary}"]}

    # N3: on >= 200 seeded nulls, every flag that decides anything fires not significantly more
    # than 5% of the time (rate <= 5% + 2 standard errors).
    nulls = importlib.import_module("test_newsroom_nulls")
    nulls.RATES.clear()
    nulls.TRIALS.clear()
    for fn in (nulls.test_rank_test_controls_false_positives_on_real_data,
               nulls.test_rank_test_controls_false_positives_synthetic,
               nulls.test_permutation_test_controls_false_positives,
               nulls.test_permutation_test_unequal_spreads_reported):
        try:
            fn()
        except AssertionError as e:
            problems_n3 = [f"{fn.__name__}: {e}"]
            break
    else:
        problems_n3 = []
    # Held to the 5% ceiling: the exact tests. Reported only: the 90th-percentile line
    # (descriptive, decision D10) and the permutation test under unequal spreads, where it is
    # approximate: about 6-7.5% at the 10-per-group minimum, accepted as disclosed (Paul, 2026-12-11);
    # held only to UNEQUAL_SPREAD_BOUND as a sanity check.
    deciding = {k: v for k, v in nulls.RATES.items() if "percentile line" not in k and "reported" not in k}
    problems_n3 += [f"{k}: {v:.2%} is significantly above 5% ({nulls.TRIALS[k]} nulls)"
                    for k, v in deciding.items() if not nulls.within_ceiling(v, nulls.TRIALS[k], FP_CEILING)]
    if min(nulls.TRIALS.values()) < 200:
        problems_n3.append(f"only {min(nulls.TRIALS.values())} nulls")
    n3 = {"passed": not problems_n3, "null_series_run": min(nulls.TRIALS.values()),
          "trials": dict(nulls.TRIALS),
          "rule": "measured rate <= 5% + 2 standard errors (not significantly above the ceiling)",
          "false_positive_rate": max(deciding.values()) if deciding else None,
          "rates": dict(nulls.RATES),
          "details": problems_n3 or [f"{k}: {v:.2%} ({nulls.TRIALS[k]} nulls; pass at or below "
                                     f"{nulls.threshold(nulls.TRIALS[k]):.2%})" for k, v in deciding.items()]
          + ["90th-percentile line is descriptive only (decision D10): "
             + ", ".join(f"{v:.2%}" for k, v in nulls.RATES.items() if "percentile line" in k)]
          + [f"reported, not held to 5%: {k}: {v:.2%}" for k, v in nulls.RATES.items() if "reported" in k]}

    # N4: same inputs and seed give identical results, methods note and chart image.
    ok, summary = _pytest("tests/golden/test_newsroom_tools.py", "tests/golden/test_newsroom_goldens.py",
                          "-k", "deterministic or charts")
    n4 = {"passed": ok, "details": [summary]}

    # N5: responses carry the profile (name, version, tier) and the newsroom provenance block.
    from cailculator_mcp.tools import call_tool
    res = asyncio.run(call_tool("list_sources", {}, plan="journalist", profile=name))
    prof = (res.get("provenance") or {}).get("profile") or {}
    problems = []
    if prof.get("name") != name or prof.get("version") != manifest.get("version") or not prof.get("tier"):
        problems.append(f"provenance.profile = {prof}")
    ok, summary = _pytest("tests/golden/test_newsroom_tools.py", "-k", "provenance")
    if not ok:
        problems.append(f"newsroom provenance test fails: {summary}")
    n5 = {"passed": not problems, "details": problems or [f"profile {name} {manifest.get('version')} on responses; {summary}"]}
    return {"N1": n1, "N2": n2, "N3": n3, "N4": n4, "N5": n5}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("profiles", nargs="*")
    opts = ap.parse_args()

    _quiet()
    names = opts.profiles or sorted(p.name for p in PROFILES_DIR.iterdir() if (p / "manifest.json").exists())
    for name in names:
        manifest = json.loads((PROFILES_DIR / name / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("tier") == "Template":
            print(f"{name}: Template — gates not applicable, skipped")
            continue
        suite = manifest.get("gate_suite")
        print(f"{name}: checking gates ({suite}) ...", flush=True)
        if suite == "newsroom":
            gates = newsroom_gates(name, manifest)
            _write(name, manifest, suite, gates, {
                "false_positive_rate": gates["N3"]["false_positive_rate"],
                "null_series": gates["N3"]["null_series_run"], "fp_ceiling": FP_CEILING})
        elif suite == "algebra":
            _write(name, manifest, suite, algebra_gates(name, manifest), {})
        else:
            print(f"{name}: unknown gate_suite {suite!r}; nothing written")


if __name__ == "__main__":
    main()
