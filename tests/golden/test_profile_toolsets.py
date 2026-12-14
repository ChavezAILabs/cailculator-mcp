"""
Profiles select tool sets (newsroom spec v2, Phase 1; 3.0.0 profiles).

A profile whose manifest has a "tools" list limits the session to those tools plus
get_version and list_domain_profiles, in tools/list and at call time. The session's
active profile is CAILCULATOR_PROFILE, or the plan's default. Both shipped profiles
(algebra, journalism) have a tools list. In-process and fast.
"""

import ast
import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from runner import SRC_DIR  # noqa: F401  (puts src/ on sys.path)
from cailculator_mcp import plans, server as server_mod
from cailculator_mcp.config import Settings
from cailculator_mcp.profiles import manager
from cailculator_mcp.tools import TOOLS_DEFINITIONS

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "src" / "cailculator_mcp"
from cailculator_mcp.newsroom.tools import TOOL_NAMES as NEWSROOM_TOOLS

ALL_TOOLS = {t["name"] for t in TOOLS_DEFINITIONS}
ALGEBRA_TOOLS = {"compute_high_dimensional", "verify_bilateral_oracle", "search_zero_divisors"}
MATH_TOOLS = ALGEBRA_TOOLS | plans.ALWAYS_VISIBLE_TOOLS
MATH_DEFINITIONS = [t for t in TOOLS_DEFINITIONS if t["name"] in MATH_TOOLS]
TEST_PROFILE = "toolset_test"
TEST_PLAN = "toolset_plan"
TEST_TOOLS = {"search_zero_divisors"}
EXPECTED_VISIBLE = TEST_TOOLS | plans.ALWAYS_VISIBLE_TOOLS


@pytest.fixture
def toolset_profile(tmp_path, monkeypatch):
    """A copy of the shipped profiles plus one profile with a tools list, in a plan."""
    profiles = tmp_path / "profiles"
    shutil.copytree(manager.PROFILES_DIR, profiles,
                    ignore=shutil.ignore_patterns("__pycache__"))
    (profiles / TEST_PROFILE).mkdir()
    (profiles / TEST_PROFILE / "manifest.json").write_text(json.dumps({
        "name": TEST_PROFILE, "version": "0.0.1", "tier": "Experimental",
        "tools": sorted(TEST_TOOLS)}), encoding="utf-8")
    monkeypatch.setattr(manager, "PROFILES_DIR", str(profiles))
    monkeypatch.setitem(plans.PLAN_PROFILES, TEST_PLAN, [TEST_PROFILE, "algebra"])
    return profiles


def _server(monkeypatch, plan, profile="", api_key="key"):
    class FakeAuth:
        @staticmethod
        async def validate_api_key(key):
            return (True, "", plan) if plan else (False, "invalid", None)

    monkeypatch.setattr(server_mod, "get_auth", lambda: FakeAuth)
    srv = server_mod.MCPServer()
    srv._settings = Settings(api_key=api_key, profile=profile, _env_file=None)
    return srv


def _listed(srv):
    resp = asyncio.run(srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
    return resp


def _call(srv, tool, args=None):
    resp = asyncio.run(srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                           "params": {"name": tool, "arguments": args or {}}}))
    result = resp["result"]
    return result, json.loads(result["content"][-1]["text"])


# --- Manifests ------------------------------------------------------------------

def test_every_profile_has_a_tools_list():
    for manifest in (PACKAGE / "profiles").glob("*/manifest.json"):
        assert "tools" in json.loads(manifest.read_text(encoding="utf-8")), manifest
    assert plans.profile_tools("journalism") == NEWSROOM_TOOLS | plans.ALWAYS_VISIBLE_TOOLS
    assert plans.profile_tools("algebra") == MATH_TOOLS


def test_exclusive_tools_are_the_newsroom_tools():
    assert plans.EXCLUSIVE_TOOLS == NEWSROOM_TOOLS


def test_algebra_gets_no_newsroom_tools():
    """D6: no newsroom tool is visible or callable in the algebra profile."""
    visible = {t for t in ALL_TOOLS if plans.tool_visible(t, "algebra")}
    assert visible == MATH_TOOLS
    with pytest.raises(PermissionError, match="not available in the algebra profile"):
        plans.check_tool_allowed("load_dataset", "algebra", "commercial")


def test_journalism_lists_only_newsroom_tools():
    """D2 and D9: a journalism session sees the newsroom tools, no math."""
    visible = {t for t in ALL_TOOLS if plans.tool_visible(t, "journalism")}
    assert visible == NEWSROOM_TOOLS | plans.ALWAYS_VISIBLE_TOOLS
    assert not visible & ALGEBRA_TOOLS


def test_retired_tools_are_not_listed():
    from cailculator_mcp.tools import RETIRED_TOOLS
    assert not set(RETIRED_TOOLS) & ALL_TOOLS


def test_tools_lists_name_real_tools():
    for manifest in (PACKAGE / "profiles").glob("*/manifest.json"):
        tools = json.loads(manifest.read_text(encoding="utf-8")).get("tools")
        if tools is not None:
            assert set(tools) <= ALL_TOOLS, (manifest, set(tools) - ALL_TOOLS)


def test_profile_tools(toolset_profile):
    assert plans.profile_tools(TEST_PROFILE) == EXPECTED_VISIBLE
    assert plans.profile_tools(None) is None
    with pytest.raises(ValueError, match="Unknown profile"):
        plans.profile_tools("no_such_profile")


# --- Active profile resolution ----------------------------------------------------

@pytest.mark.parametrize("plan", [p for p in plans.PLAN_PROFILES if p != "developer"])
def test_unset_profile_is_plan_default(plan):
    assert plans.resolve_active_profile(plan, None) == plans.default_profile(plan)
    assert plans.resolve_active_profile(plan, "  ") == plans.default_profile(plan)


def test_journalist_default_is_journalism():
    """D2: a journalist-plan session defaults to the newsroom profile."""
    assert plans.resolve_active_profile("journalist", None) == "journalism"


def test_requested_profile_in_plan(toolset_profile):
    assert plans.resolve_active_profile(TEST_PLAN, TEST_PROFILE) == TEST_PROFILE
    assert plans.resolve_active_profile("commercial", "journalism") == "journalism"


@pytest.mark.parametrize("plan,profile", [("individual", "journalism"),
                                          ("academic", "journalism"),
                                          ("journalist", "algebra")])
def test_requested_profile_outside_plan_refused(plan, profile):
    """D6: math plans cannot select the newsroom profile. Same message as apply_plan."""
    with pytest.raises(PermissionError) as exc:
        plans.resolve_active_profile(plan, profile)
    assert str(exc.value).startswith(f"The {profile} profile is not included in the {plan} plan")
    assert plans.UPGRADE_URL in str(exc.value)


def test_unknown_profile_is_not_an_upgrade_prompt():
    with pytest.raises(ValueError, match="Unknown profile: no_such_profile"):
        plans.resolve_active_profile("individual", "no_such_profile")


def test_no_plan_passes_requested_through():
    assert plans.resolve_active_profile(None, None) is None
    assert plans.resolve_active_profile(None, "journalism") == "journalism"
    with pytest.raises(ValueError):
        plans.resolve_active_profile(None, "no_such_profile")


# --- tools/list ------------------------------------------------------------------

def test_list_filtered_by_tools_list(toolset_profile, monkeypatch):
    srv = _server(monkeypatch, TEST_PLAN, profile=TEST_PROFILE)
    names = {t["name"] for t in _listed(srv)["result"]["tools"]}
    assert names == EXPECTED_VISIBLE


def test_list_default_profile_from_plan(toolset_profile, monkeypatch):
    monkeypatch.setitem(plans.DEFAULT_PROFILE, TEST_PLAN, TEST_PROFILE)
    srv = _server(monkeypatch, TEST_PLAN)
    assert {t["name"] for t in _listed(srv)["result"]["tools"]} == EXPECTED_VISIBLE


@pytest.mark.parametrize("plan", ["individual", "academic", "commercial", "enterprise", "developer"])
def test_algebra_plans_list_algebra_tools(plan, monkeypatch):
    srv = _server(monkeypatch, plan)
    assert _listed(srv)["result"]["tools"] == MATH_DEFINITIONS


def test_journalist_session_lists_newsroom_tools(monkeypatch):
    names = {t["name"] for t in _listed(_server(monkeypatch, "journalist"))["result"]["tools"]}
    assert names == NEWSROOM_TOOLS | plans.ALWAYS_VISIBLE_TOOLS
    names = {t["name"] for t in _listed(_server(monkeypatch, "commercial", profile="journalism"))
             ["result"]["tools"]}
    assert names == NEWSROOM_TOOLS | plans.ALWAYS_VISIBLE_TOOLS  # CAILCULATOR_PROFILE switches the view
    resp = _listed(_server(monkeypatch, "journalist", profile="algebra"))
    assert resp["error"]["code"] == -32001  # newsroom only: no algebra in the journalist plan


def test_retired_profile_session_refused(monkeypatch):
    resp = _listed(_server(monkeypatch, "commercial", profile="quant_equity"))
    assert resp["error"]["code"] == -32001 and "retired in CAILculator 3.0.0" in resp["error"]["message"]


def test_list_refuses_profile_outside_plan(monkeypatch):
    srv = _server(monkeypatch, "individual", profile="journalism")
    resp = _listed(srv)
    assert "result" not in resp
    assert resp["error"]["code"] == -32001
    assert "The journalism profile is not included in the individual plan" in resp["error"]["message"]


@pytest.mark.parametrize("plan,key", [(None, ""), ("individual", "key")])
def test_list_and_call_refuse_unknown_profile(plan, key, monkeypatch):
    srv = _server(monkeypatch, plan, profile="no_such_profile", api_key=key)
    resp = _listed(srv)
    assert resp["error"]["code"] == -32001 and "Unknown profile" in resp["error"]["message"]
    if key:
        result, body = _call(srv, "get_version")
        assert result["isError"] is True and "Unknown profile" in body["error"]


def test_list_without_valid_key_follows_requested_profile(toolset_profile, monkeypatch):
    srv = _server(monkeypatch, None, profile=TEST_PROFILE, api_key="")
    assert {t["name"] for t in _listed(srv)["result"]["tools"]} == EXPECTED_VISIBLE
    srv = _server(monkeypatch, None, profile=TEST_PROFILE)  # key present but invalid
    assert {t["name"] for t in _listed(srv)["result"]["tools"]} == EXPECTED_VISIBLE
    srv = _server(monkeypatch, None, api_key="")
    assert _listed(srv)["result"]["tools"] == TOOLS_DEFINITIONS  # plan unknown: calls are refused later


# --- tools/call ------------------------------------------------------------------

def test_call_outside_tools_list_rejected(toolset_profile, monkeypatch):
    srv = _server(monkeypatch, TEST_PLAN, profile=TEST_PROFILE)
    _, body = _call(srv, "compute_high_dimensional", {"operation": "multiply", "a": [1.0]})
    assert body["success"] is False
    assert f"The compute_high_dimensional tool is not available in the {TEST_PROFILE} profile" \
        in body["error"]
    assert "CAILCULATOR_PROFILE" in body["error"] and "algebra" in body["error"]
    assert body["provenance"]["plan"] == TEST_PLAN


@pytest.mark.parametrize("tool", sorted(plans.ALWAYS_VISIBLE_TOOLS))
def test_always_visible_tools_callable(tool, toolset_profile, monkeypatch):
    srv = _server(monkeypatch, TEST_PLAN, profile=TEST_PROFILE)
    _, body = _call(srv, tool)
    assert body.get("success", True) is not False, body


def test_listed_tool_callable(toolset_profile, monkeypatch):
    srv = _server(monkeypatch, TEST_PLAN, profile=TEST_PROFILE)
    _, body = _call(srv, "search_zero_divisors", {"dimension": 16, "max_results": 1})
    assert body["success"] is True and body["count"] == 336


def test_call_refuses_profile_outside_plan(monkeypatch):
    srv = _server(monkeypatch, "individual", profile="journalism")
    result, body = _call(srv, "get_version")
    assert result["isError"] is True
    assert "The journalism profile is not included in the individual plan" in body["error"]


# --- Newsroom import boundary (spec 4.3) -------------------------------------------

FORBIDDEN = ("hypercomplex", "clifford", "cailculator_mcp.core", "cailculator_mcp.zdtp",
             "cailculator_mcp.e8", "cailculator_mcp.hypercomplex")


def _forbidden(module: str) -> bool:
    return any(module == f or module.startswith(f + ".") for f in FORBIDDEN)


def test_newsroom_source_has_no_math_imports():
    root = PACKAGE / "newsroom"
    files = list(root.rglob("*.py"))
    assert files, "newsroom package missing"
    for path in files:
        package = ".".join(("cailculator_mcp",) + path.relative_to(PACKAGE).parent.parts)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package.split(".")[: len(package.split(".")) - node.level + 1]
                    mod = ".".join(base + ([node.module] if node.module else []))
                else:
                    mod = node.module or ""
                names = [mod] + [f"{mod}.{a.name}" for a in node.names]
            else:
                continue
            bad = [n for n in names if _forbidden(n)]
            assert not bad, f"{path.relative_to(REPO)}:{node.lineno} imports {bad}"


def test_newsroom_import_loads_no_math_modules():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import cailculator_mcp.newsroom.tools; "
            "import cailculator_mcp.newsroom.stats; print('\\n'.join(sys.modules))")
    out = subprocess.run([sys.executable, "-c", code, str(REPO / "src")],
                         capture_output=True, text=True, check=True).stdout.split()
    loaded = [m for m in out if _forbidden(m)]
    assert not loaded, loaded
