"""
Access gating: which profiles each plan may use (3.0.0 plan table).

In-process only (the plan is injected; the spawned server always runs as the dev
``developer`` plan). Fast: nothing here runs the math.
"""

import ast
import asyncio
from pathlib import Path

import pytest

from runner import SRC_DIR  # noqa: F401  (puts src/ on sys.path)
from cailculator_mcp import plans
from cailculator_mcp.tools import call_tool

REPO = Path(__file__).resolve().parents[2]
SOLD_PLANS = [p for p in plans.PLAN_PROFILES if p != "developer"]
ALL_PROFILES = ["algebra", "journalism"]


def _call(tool, args, plan):
    return asyncio.run(call_tool(tool, args, plan=plan))


def test_plan_table_matches_auth_server():
    """The welcome email quotes auth_server's table; the package enforces this one."""
    tree = ast.parse((REPO / "auth_server" / "main.py").read_text(encoding="utf-8"))
    server_table = next(
        ast.literal_eval(node.value) for node in tree.body
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "PLAN_PROFILES" for t in node.targets))
    assert {k: sorted(v) for k, v in server_table.items()} == \
        {k: sorted(plans.PLAN_PROFILES[k]) for k in SOLD_PLANS}


def test_every_plan_profile_exists():
    profiles_dir = REPO / "src" / "cailculator_mcp" / "profiles"
    for plan, included in plans.PLAN_PROFILES.items():
        for p in included:
            assert (profiles_dir / p / "manifest.json").exists(), (plan, p)
        assert plans.default_profile(plan) in included, plan


@pytest.mark.parametrize("plan", SOLD_PLANS)
@pytest.mark.parametrize("profile", ALL_PROFILES)
def test_allowed_or_denied(profile, plan):
    if profile in plans.PLAN_PROFILES[plan]:
        assert plans.resolve_active_profile(plan, profile) == profile
        return
    with pytest.raises(PermissionError) as exc:
        plans.resolve_active_profile(plan, profile)
    assert f"The {profile} profile is not included in the {plan} plan" in str(exc.value)
    assert plans.UPGRADE_URL in str(exc.value)


@pytest.mark.parametrize("plan", SOLD_PLANS)
@pytest.mark.parametrize("profile", sorted(plans.RETIRED_PROFILES))
def test_retired_profiles_refused_with_reason(profile, plan):
    with pytest.raises(ValueError, match=f"The {profile} profile was retired in CAILculator 3.0.0"):
        plans.resolve_active_profile(plan, profile)


def test_plans_and_defaults():
    """3.0.0: journalist is newsroom only; individual and academic are algebra; commercial,
    enterprise and developer get both. The quant plans are gone."""
    assert plans.PLAN_PROFILES["journalist"] == ["journalism"]
    for plan in ("individual", "academic"):
        assert plans.PLAN_PROFILES[plan] == ["algebra"]
    for plan in ("commercial", "enterprise", "developer"):
        assert sorted(plans.PLAN_PROFILES[plan]) == ALL_PROFILES
    assert not any(p.startswith("quant") for p in plans.PLAN_PROFILES)
    assert plans.default_profile("journalist") == "journalism"
    for plan in ("individual", "academic", "commercial", "enterprise", "developer"):
        assert plans.default_profile(plan) == "algebra"


@pytest.mark.parametrize("plan", ["quant_elite", "quant_explorer", "no_such_plan"])
def test_unknown_or_retired_plan_falls_back_to_lowest(plan):
    result = _call("get_version", {}, plan)
    assert result["provenance"]["plan"] == plans.FALLBACK_PLAN


@pytest.mark.parametrize("plan", SOLD_PLANS)
def test_list_domain_profiles_marks_plan(plan):
    result = _call("list_domain_profiles", {}, plan)
    assert result["plan"] == plan
    assert result["default_profile"] == plans.default_profile(plan)
    marked = {p["name"]: p["included_in_plan"] for p in result["profiles"]
              if p["name"] != "custom_request"}
    assert marked == {p: p in plans.PLAN_PROFILES[plan] for p in ALL_PROFILES}
    assert result["provenance"]["plan"] == plan


def test_dev_key_rejected_outside_source_checkout(monkeypatch):
    from cailculator_mcp import auth
    monkeypatch.setattr(auth.settings, "enable_dev_mode", True)
    monkeypatch.setattr(auth, "is_source_checkout", lambda: False)
    ok, error, plan = asyncio.run(auth.validate_api_key("dev_anything"))
    assert (ok, plan) == (False, None) and "installed package" in error
    monkeypatch.setattr(auth, "is_source_checkout", lambda: True)
    assert asyncio.run(auth.validate_api_key("dev_anything")) == (True, "", "developer")


def test_offline_fallback_grants_only_lowest_plan(monkeypatch):
    import httpx
    from cailculator_mcp import auth

    class Down:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): raise httpx.ConnectError("down")

    monkeypatch.setattr(auth.httpx, "AsyncClient", Down)
    monkeypatch.setattr(auth.settings, "enable_offline_fallback", True)
    assert asyncio.run(auth.validate_api_key("cail_live_x")) == (True, "", plans.FALLBACK_PLAN)
    monkeypatch.setattr(auth.settings, "enable_offline_fallback", False)
    ok, _, plan = asyncio.run(auth.validate_api_key("cail_live_x"))
    assert (ok, plan) == (False, None)
