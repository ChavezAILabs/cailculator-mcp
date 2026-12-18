"""
Subscription plan -> domain profile access (access gating, Phase 1).

The auth server's /validate response names the caller's plan (``tier``). The
server resolves the session's active profile from it (CAILCULATOR_PROFILE or the
plan default) and ``tools.call_tool`` refuses tools outside that profile. This runs on the customer's machine, so it states the
rules and stops ordinary use; it is not tamper-proof (Phase 2 moves enforcement
to the auth server).

PLAN_PROFILES must match PLAN_PROFILES in auth_server/main.py, which the welcome
email quotes (checked by tests/golden/test_access.py).
"""

import contextvars
from typing import Any, Dict, Optional

# 3.0.0: two profiles. algebra = zero-divisor computing (16D-256D, Cayley-Dickson and
# Clifford); journalism = the newsroom profile. general_data, quant_equity and developer_v1
# are retired (RETIRED_PROFILES), as are the quant plans (no subscribers).
_ALL = ["algebra", "journalism"]

PLAN_PROFILES: Dict[str, list] = {
    "individual": ["algebra"],
    "academic": ["algebra"],      # the semester plan
    "journalist": ["journalism"],  # newsroom only (Paul, 2026-12-11)
    "commercial": list(_ALL),
    "enterprise": list(_ALL),
    # Not sold: dev keys in a source checkout (see auth.py).
    "developer": list(_ALL),
}

DEFAULT_PROFILE: Dict[str, str] = {
    "journalist": "journalism",
}

# Plan granted when the auth server cannot be reached and offline fallback is on,
# or when it names a plan this package does not know (including the retired quant plans).
FALLBACK_PLAN = "individual"

UPGRADE_URL = "https://cailculator-mcp-production.up.railway.app/"

# Tools every profile lists, whatever its manifest's "tools" list says.
ALWAYS_VISIBLE_TOOLS = frozenset({"get_version", "list_domain_profiles"})

# Tools only a profile that lists them can use (the newsroom tools; decision D6: math
# plans and profiles get none). Must equal newsroom.tools.TOOL_NAMES (tested).
EXCLUSIVE_TOOLS = frozenset({
    "list_sources", "load_dataset", "data_quality", "reconcile", "resolve_entity", "name_watch", "top_donors",
    "donor_overview", "register_plan", "peer_percentile", "concentration", "timing_profile",
    "permutation_test", "confound_check", "methods_note", "sensitivity_check", "chart", "preview_file",
})

# Profiles retired in 3.0.0, with the reason a session that asks for one is given.
RETIRED_PROFILES: Dict[str, str] = {
    "general_data": "it ran analyze_dataset, which was built on the Chavez Transform and ZDTP; both "
                    "have exact closed forms in which the zero-divisor property does not appear",
    "quant_equity": "its premise, that sedenion structure shows leading indicators in price data, "
                    "was not supported by testing",
    "developer_v1": "it was a template for the retired ZDTP tools",
}

_current_plan: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "cailculator_plan", default=None
)


def normalize_plan(plan: Optional[str]) -> str:
    return plan if plan in PLAN_PROFILES else FALLBACK_PLAN


def default_profile(plan: str) -> str:
    return DEFAULT_PROFILE.get(plan, "algebra")


def current_plan() -> Optional[str]:
    """The plan of the call in progress, or None outside a gated call."""
    return _current_plan.get()


class using_plan:
    """Context manager that sets the plan for one tool call (None = ungated)."""

    def __init__(self, plan: Optional[str]):
        self.plan = plan

    def __enter__(self) -> Optional[str]:
        self._token = _current_plan.set(self.plan)
        return self.plan

    def __exit__(self, *exc) -> None:
        _current_plan.reset(self._token)


def _not_included(profile: str, plan: str) -> str:
    return (f"The {profile} profile is not included in the {plan} plan. "
            f"Included: {', '.join(PLAN_PROFILES[plan])}. Upgrade: {UPGRADE_URL}")


def tool_visible(tool: str, profile: Optional[str]) -> bool:
    """Whether the active profile allows ``tool``.

    No active profile (in-process use, plan unknown): every tool. A profile with no
    ``tools`` list: every tool except EXCLUSIVE_TOOLS. A ``tools`` list: those tools
    plus ALWAYS_VISIBLE_TOOLS.
    """
    if profile is None:
        return True
    allowed = profile_tools(profile)
    if allowed is None:
        return tool not in EXCLUSIVE_TOOLS
    return tool in allowed


def profile_tools(profile: Optional[str]) -> Optional[frozenset]:
    """The ``tools`` list of a profile (plus ALWAYS_VISIBLE_TOOLS), or None if it has none.

    None when no profile is active or the profile's manifest has no ``tools`` list;
    see tool_visible for what None allows. Raises ValueError for an unknown profile.
    """
    if profile is None:
        return None
    from .profiles.manager import ProfileManager
    manifest = ProfileManager()._read_manifest(profile)
    if manifest is None:
        raise ValueError(f"Unknown profile: {profile}")
    tools = manifest.get("tools")
    if tools is None:
        return None
    return frozenset(tools) | ALWAYS_VISIBLE_TOOLS


def resolve_active_profile(plan: Optional[str], requested: Optional[str]) -> Optional[str]:
    """The session's active profile: ``requested`` (CAILCULATOR_PROFILE) or the plan's default.

    Raises ValueError for a profile that does not exist, and PermissionError when
    the plan does not include the requested profile.
    With ``plan=None`` (plan unknown, or in-process use) returns ``requested`` as
    given, None meaning no profile restriction.
    """
    requested = (requested or "").strip() or None
    if requested in RETIRED_PROFILES:
        raise ValueError(f"The {requested} profile was retired in CAILculator 3.0.0: "
                         f"{RETIRED_PROFILES[requested]}. Profiles now: {', '.join(_ALL)}.")
    if requested is not None:
        profile_tools(requested)  # unknown profile (e.g. a typo) -> ValueError
    if plan is None:
        return requested
    if requested is None:
        return default_profile(plan)
    if requested not in PLAN_PROFILES[plan]:
        raise PermissionError(_not_included(requested, plan))
    return requested


def check_tool_allowed(tool: str, profile: Optional[str], plan: Optional[str] = None) -> None:
    """Raise PermissionError if the active profile does not allow ``tool``."""
    if tool_visible(tool, profile):
        return
    allowed = profile_tools(profile)
    listed = (f"Tools in this profile: {', '.join(sorted(allowed))}." if allowed is not None
              else f"The {tool} tool belongs to a profile that lists it.")
    message = f"The {tool} tool is not available in the {profile} profile. {listed}"
    others = [p for p in PLAN_PROFILES.get(plan, []) if p != profile]
    if others:
        message += (f" To use other tools, start a session with CAILCULATOR_PROFILE set to "
                    f"another profile in the {plan} plan ({', '.join(others)}), for example "
                    f"as a second server entry in your MCP client config.")
    else:
        message += " To use other tools, start a session with CAILCULATOR_PROFILE set to another profile."
    raise PermissionError(message)
