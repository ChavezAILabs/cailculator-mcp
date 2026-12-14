"""
CAILculator Tools
Tool definitions (TOOLS_DEFINITIONS), routing and implementations.

Two profiles, two tool sets: the algebra profile (zero-divisor computing, 16D to 256D, in
Cayley-Dickson and Clifford algebras) and the journalism profile (the newsroom tools).
Tools retired in 3.0.0 (RETIRED_TOOLS) are not listed; a call to one returns a refusal
that says why.
"""

import logging
from typing import Any, Dict, Optional

# Heavy dependencies (numpy, hypercomplex) are imported lazily inside each tool function
# so that tools/list responds instantly.

from .provenance import report

logger = logging.getLogger(__name__)

ALGEBRA_PROFILE = "algebra"
_FRAMEWORK = {"type": "string", "enum": ["cayley-dickson", "clifford"], "default": "cayley-dickson",
              "description": "cayley-dickson (sedenions to CD256) or clifford (Cl(n,0), n = log2(dimension), "
                             "every generator squaring to +1)."}
_ZERO_RULE = ("zero means |PQ| <= 1e-15 * |P| * |Q| (relative to the inputs' size, so the answer does "
              "not change when P or Q is rescaled)")

# --- Tool Definitions for MCP ---

TOOLS_DEFINITIONS = [
    {
        "name": "compute_high_dimensional",
        "description": (
            "Arithmetic on 16D to 256D elements of a Cayley-Dickson algebra (sedenions, pathions, "
            "chingons, CD128, CD256) or a Clifford algebra Cl(4,0) to Cl(8,0). multiply, add and "
            "conjugate return all N coefficients; norm returns the Euclidean norm of the "
            "coefficients. conjugate is the Cayley-Dickson conjugate, or for Clifford the Clifford "
            "conjugate (reversion composed with grade involution). is_zero_divisor checks PQ = 0 "
            f"and QP = 0, where {_ZERO_RULE}; same rule as verify_bilateral_oracle."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {"type": "string",
                              "enum": ["multiply", "add", "conjugate", "norm", "is_zero_divisor"],
                              "description": "Algebraic operation to perform."},
                "a": {"type": "array", "items": {"type": "number"}, "description": "First operand coefficient vector."},
                "b": {"type": "array", "items": {"type": "number"},
                      "description": "Second operand. Required for multiply, add, is_zero_divisor."},
                "dimension": {"type": "integer", "enum": [16, 32, 64, 128, 256],
                              "description": "Algebra dimension. Inferred from the longer operand if omitted."},
                "framework": _FRAMEWORK,
            },
            "required": ["operation", "a"],
        },
    },
    {
        "name": "verify_bilateral_oracle",
        "description": (
            "Checks whether nonzero P and Q are a bilateral zero divisor pair: PQ = 0 and QP = 0, where "
            f"{_ZERO_RULE}. Reports both product norms, both relative residuals and each one-sided "
            "result, so a one-sided zero divisor (PQ = 0 but QP != 0, common in Clifford algebras) "
            "shows as such. P and Q need 16, 32, 64, 128 or 256 components."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "P": {"type": "array", "items": {"type": "number"}},
                "Q": {"type": "array", "items": {"type": "number"}},
                "framework": _FRAMEWORK,
            },
            "required": ["P", "Q"],
        },
    },
    {
        "name": "search_zero_divisors",
        "description": (
            "Exact search for two-term zero divisors: every pair P = e_i + s e_j, Q = e_k + t e_l "
            "(s, t = +1 or -1) with PQ = 0, in a 16D to 256D Cayley-Dickson or Clifford algebra. Exact: "
            "computed from the basis multiplication table with integer signs, no rounding; the search "
            "criterion is proved complete in Lean. Every response gives both counts: count_pq_zero "
            "(PQ = 0) and count_bilateral (PQ = 0 and QP = 0). A one-sided pair (PQ = 0, QP != 0) is "
            "still a zero divisor; in Cayley-Dickson algebras the two counts coincide, in Clifford "
            "algebras about half the pairs are one-sided. bilateral (default true) chooses which pairs "
            "are listed. Also returns the number of distinct index pairs {i, j} in P among the listed "
            "pairs (for sedenions, the 42 'assessors' of de Marrais's box-kites) and the first "
            "max_results pairs in sorted order. Covers two-term elements only. fix_p restricts P to one "
            "index pair (and optionally one sign) to list what annihilates it. In Clifford algebras the "
            "scalar 1 is basis index 0, so 1 + e1 style elements are included."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "dimension": {"type": "integer", "enum": [16, 32, 64, 128, 256]},
                "framework": _FRAMEWORK,
                "bilateral": {"type": "boolean", "default": True,
                              "description": "Which pairs to list: true, bilateral (PQ = 0 and QP = 0); "
                                             "false, every pair with PQ = 0. Both counts are returned either way."},
                "fix_p": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 3,
                          "description": "[i, j] or [i, j, s] with i < j: only pairs whose P is e_i + s e_j."},
                "max_results": {"type": "integer", "default": 100, "minimum": 0, "maximum": 2000},
            },
            "required": ["dimension"],
        },
    },
    {
        "name": "list_domain_profiles",
        "description": "Lists the profiles (algebra, journalism), what each covers and whether your plan includes it, plus custom-server info.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_version",
        "description": "Returns the current version of the CAILculator MCP server.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

# Newsroom profile tools (plain statistics; no multi-dimensional math). Visible only to
# profiles that list them (plans.EXCLUSIVE_TOOLS).
from .newsroom.tools import TOOL_DEFINITIONS as _NEWSROOM_TOOLS, TOOL_NAMES as _NEWSROOM_NAMES  # noqa: E402

TOOLS_DEFINITIONS.extend(_NEWSROOM_TOOLS)

# Tools retired in 3.0.0. Not listed; a call returns this reason (and provenance).
_FLAWED = ("its output has an exact closed form in which the zero-divisor property does not "
           "appear, so it measured nothing beyond simple statistics of the input")
RETIRED_TOOLS: Dict[str, str] = {
    "chavez_transform": f"the 1D Chavez Transform: {_FLAWED} (docs/chavez_transform.md)",
    "zdtp_transmit": f"the Zero Divisor Transmission Protocol: {_FLAWED} (docs/ZDTP_CLOSED_FORM.md)",
    "analyze_dataset": "it combined pattern checks with the Chavez Transform and ZDTP, both retired: "
                       + _FLAWED,
    "detect_patterns": "its general sequence checks are not zero-divisor computing, and its G2 and E8 "
                       "checks were never validated",
    "map_e8_orbit": "it was experimental and projected only the first 8 components of its input",
    "illustrate": "general plotting is outside the algebra profile (the newsroom profile has its own chart tool)",
}


def retired_message(tool: str) -> str:
    return (f"{tool} was retired in CAILculator 3.0.0: {RETIRED_TOOLS[tool]}. The algebra profile now "
            f"covers zero-divisor computing (compute_high_dimensional, verify_bilateral_oracle, "
            f"search_zero_divisors). See CHANGELOG.md.")


# --- Tool Routing ---

_KNOWN_TOOLS = {t["name"] for t in TOOLS_DEFINITIONS}


async def call_tool(name: str, arguments: Dict[str, Any], plan: Optional[str] = None,
                    profile: Optional[str] = None) -> Dict[str, Any]:
    """Route a tool call and attach the provenance block to its response.

    Provenance and plan gating are applied here, in one place, so every tool
    (including new ones) gets them. ``plan`` is the caller's subscription plan from
    the auth server; None (in-process use, tests) applies no gating. ``profile`` is
    the session's active profile (plans.resolve_active_profile); a profile with a
    ``tools`` list rejects tools outside it. Tool exceptions, denied tools and
    retired tools become {"success": False, "error": ...} responses, which also
    carry provenance.
    """
    from .provenance import collecting, build_provenance
    from .plans import check_tool_allowed, normalize_plan, using_plan

    if name not in _KNOWN_TOOLS and name not in RETIRED_TOOLS:
        raise ValueError(f"Unknown tool: {name}")
    if plan is not None:
        plan = normalize_plan(plan)

    with using_plan(plan), collecting() as record:
        try:
            if name in RETIRED_TOOLS:
                report(algorithm="server.retired_tool/1", inputs={})
                raise PermissionError(retired_message(name))
            check_tool_allowed(name, profile, plan)
            result = await _route(name, arguments)
        except Exception as e:
            if isinstance(e, PermissionError):
                logger.info(f"Tool {name} refused: {e}")
            else:
                logger.error(f"Tool {name} raised: {e}", exc_info=True)
            result = {"success": False, "error": str(e)}
        if not isinstance(result, dict):
            result = {"success": True, "result": result}
        result["provenance"] = build_provenance(name, arguments, record)
    return result


async def _route(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    if name in _NEWSROOM_NAMES:
        from .newsroom.tools import call as newsroom_call
        return await newsroom_call(name, arguments)
    handler = {
        "compute_high_dimensional": compute_high_dimensional,
        "verify_bilateral_oracle": verify_bilateral_oracle,
        "search_zero_divisors": search_zero_divisors,
        "list_domain_profiles": list_domain_profiles,
        "get_version": get_version,
    }.get(name)
    if handler is None:
        raise ValueError(f"Unknown tool: {name}")
    return await handler(arguments)


# --- Tool Implementations ---

def _parse_numeric_data(data: Any, field_name: str = "data", allow_empty: bool = False):
    """Validates and converts `data` into a finite float64 numpy array.

    Raises ValueError (caught by each tool's own try/except) with a clear
    message instead of letting a raw numpy/scipy exception leak through for
    non-numeric elements (e.g. a stray string) or non-finite values (NaN/Inf,
    including numeric-looking strings like "NaN"/"Infinity" that numpy would
    otherwise silently parse into real NaN/Inf).
    """
    import numpy as np

    if data is None or (isinstance(data, (list, tuple)) and len(data) == 0):
        if allow_empty:
            return np.array([], dtype=np.float64)
        raise ValueError(f"'{field_name}' is required and must be a non-empty array of numbers")

    if not isinstance(data, (list, tuple)):
        raise ValueError(f"'{field_name}' must be an array of numbers, got {type(data).__name__}")

    missing = [i for i, v in enumerate(data) if v is None]
    if missing:
        raise ValueError(f"'{field_name}' has missing value(s) (null) at index/indices {missing}")

    try:
        arr = np.asarray(data, dtype=np.float64)
    except (ValueError, TypeError) as e:
        raise ValueError(f"'{field_name}' must contain only numbers: {e}")

    bad = np.where(~np.isfinite(arr))[0]
    if bad.size > 0:
        raise ValueError(
            f"'{field_name}' contains non-finite value(s) (NaN/Inf) at index/indices {bad.tolist()}"
        )

    return arr

# One zero threshold for both zero-divisor tools (Paul, 2026-10-22: "precision to 15 zeros"),
# relative to |P| * |Q| since 3.0.0 (core/bilateral_collapse.py has the measurements).
ZERO_THRESHOLD = 1e-15
_DIMENSIONS = (16, 32, 64, 128, 256)


def _framework(arguments: Dict[str, Any]) -> str:
    fw = arguments.get("framework") or "cayley-dickson"
    if fw not in ("cayley-dickson", "clifford"):
        raise ValueError(f"framework must be 'cayley-dickson' or 'clifford', got {fw!r}")
    return fw


def _signature(fw: str, dim: Any) -> Optional[str]:
    # Clifford products use the positive signature Cl(n,0), n = log2(dimension).
    if fw == "clifford" and isinstance(dim, int) and dim > 0 and dim & (dim - 1) == 0:
        return f"Cl({dim.bit_length() - 1},0)"
    return None


def _tolerance() -> Dict[str, Any]:
    return {"zero_threshold": ZERO_THRESHOLD, "rule": "|PQ| <= zero_threshold * |P| * |Q|"}


async def verify_bilateral_oracle(arguments: Dict[str, Any]) -> Dict[str, Any]:
    from .core.bilateral_collapse import verify_bilateral_collapse
    fw = _framework(arguments)
    report(algorithm=f"bilateral_oracle.{fw}/2", framework=fw, profile=ALGEBRA_PROFILE)
    P = _parse_numeric_data(arguments.get("P"), "P")
    Q = _parse_numeric_data(arguments.get("Q"), "Q")
    dim = int(len(P))
    report(algorithm=f"bilateral_oracle.{fw}/2", framework=fw, dimension=dim, signature=_signature(fw, dim),
           tolerance=_tolerance(), inputs={"P": P, "Q": Q, "framework": fw})
    return {"success": True, **verify_bilateral_collapse(P, Q, precision=ZERO_THRESHOLD, framework=fw)}


def _clifford_conjugate(coeffs):
    """Clifford conjugate: blade of grade k gets sign (-1)^k * (-1)^(k(k-1)/2)."""
    out = []
    for idx, c in enumerate(coeffs):
        k = bin(idx).count("1")
        sign = (-1) ** k * (-1) ** (k * (k - 1) // 2)
        out.append(float(sign * c))
    return out


async def compute_high_dimensional(arguments: Dict[str, Any]) -> Dict[str, Any]:
    import numpy as np
    from .hypercomplex import create_hypercomplex
    from .core.bilateral_collapse import verify_bilateral_collapse

    valid_ops = {"multiply", "add", "conjugate", "norm", "is_zero_divisor"}
    operation = arguments.get("operation")
    fw = _framework(arguments)
    prefix = "cayley_dickson" if fw == "cayley-dickson" else "clifford"
    algo = f"{prefix}.{operation}/" + ("3" if operation == "is_zero_divisor" else "1")
    report(algorithm=algo, framework=fw, profile=ALGEBRA_PROFILE)
    if operation not in valid_ops:
        raise ValueError(f"operation must be one of {sorted(valid_ops)}")

    a_coeffs = [float(v) for v in _parse_numeric_data(arguments.get("a"), "a")]
    b_raw = arguments.get("b")
    b_coeffs = [float(v) for v in _parse_numeric_data(b_raw, "b")] if b_raw not in (None, []) else []

    dimension = arguments.get("dimension")
    longest = max(len(a_coeffs), len(b_coeffs))
    if dimension is None:
        dimension = next((d for d in _DIMENSIONS if d >= longest), None)
        if dimension is None:
            raise ValueError(f"Input length {longest} exceeds the largest dimension, 256")
    dimension = int(dimension)
    if dimension not in _DIMENSIONS:
        raise ValueError(f"dimension must be one of {list(_DIMENSIONS)}, got {dimension}")
    if longest > dimension:
        raise ValueError(f"Operand has {longest} components but dimension is {dimension}; "
                         "refusing to truncate silently")

    def pad(coeffs):
        return (list(coeffs) + [0.0] * dimension)[:dimension]

    uses_b = operation in ("multiply", "add", "is_zero_divisor")
    report(algorithm=algo, framework=fw, dimension=dimension, signature=_signature(fw, dimension),
           tolerance=_tolerance() if operation == "is_zero_divisor" else None,
           inputs={"operation": operation, "dimension": dimension, "framework": fw, "a": pad(a_coeffs),
                   **({"b": pad(b_coeffs)} if uses_b and b_coeffs else {})})

    base = {"success": True, "operation": operation, "dimension": dimension, "framework": fw}

    def coeffs(x):
        c = x.coefficients
        return [float(v) for v in (c() if callable(c) else c)]

    a_elem = create_hypercomplex(dimension, pad(a_coeffs), framework=fw)
    if operation == "conjugate":
        result = (coeffs(a_elem.conjugate()) if fw == "cayley-dickson"
                  else _clifford_conjugate(pad(a_coeffs)))
        return {**base, "result": result}
    if operation == "norm":
        return {**base, "norm": float(np.linalg.norm(pad(a_coeffs)))}
    if not b_coeffs:
        raise ValueError(f"operation '{operation}' requires argument 'b'")
    if operation == "is_zero_divisor":
        r = verify_bilateral_collapse(pad(a_coeffs), pad(b_coeffs), precision=ZERO_THRESHOLD, framework=fw)
        return {**base, **{k: v for k, v in r.items() if k != "dimension"}}
    b_elem = create_hypercomplex(dimension, pad(b_coeffs), framework=fw)
    return {**base, "result": coeffs(a_elem * b_elem if operation == "multiply" else a_elem + b_elem)}


async def search_zero_divisors(arguments: Dict[str, Any]) -> Dict[str, Any]:
    from .core import zero_divisors as zd

    fw = _framework(arguments)
    report(algorithm=f"zero_divisors.search_two_term.{fw}/2", framework=fw, profile=ALGEBRA_PROFILE)
    dim = arguments.get("dimension")
    if isinstance(dim, bool) or not isinstance(dim, int) or dim not in _DIMENSIONS:
        raise ValueError(f"dimension must be one of {list(_DIMENSIONS)}, got {dim!r}")
    bilateral = arguments.get("bilateral", True)
    if not isinstance(bilateral, bool):
        raise ValueError("bilateral must be true or false")
    max_results = arguments.get("max_results", 100)
    if isinstance(max_results, bool) or not isinstance(max_results, int) or not 0 <= max_results <= 2000:
        raise ValueError("max_results must be an integer from 0 to 2000")
    fix_p = arguments.get("fix_p")
    if fix_p is not None:
        if (not isinstance(fix_p, list) or len(fix_p) not in (2, 3)
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in fix_p)
                or not 0 <= fix_p[0] < fix_p[1] < dim or (len(fix_p) == 3 and fix_p[2] not in (1, -1))):
            raise ValueError(f"fix_p must be [i, j] or [i, j, s] with 0 <= i < j < {dim} and s = 1 or -1")
    report(algorithm=f"zero_divisors.search_two_term.{fw}/2", framework=fw, dimension=dim,
           signature=_signature(fw, dim), tolerance={"exact": "integer basis signs; no rounding"},
           inputs={"dimension": dim, "framework": fw, "bilateral": bilateral, "fix_p": fix_p,
                   "max_results": max_results})

    found = zd.search_two_term(fw, dim, bilateral=bilateral, fix_p=fix_p)
    pairs = found["pairs"]
    p_index_pairs = {(int(r[0]), int(r[1])) for r in pairs}
    shown = []
    for i, j, s, k, l, t in pairs[:max_results].tolist():
        shown.append({"P": zd.describe_term(i, j, s, fw, dim), "Q": zd.describe_term(k, l, t, fw, dim),
                      "P_terms": [[i, 1], [j, s]], "Q_terms": [[k, 1], [l, t]]})
    return {
        "success": True,
        "framework": fw,
        "dimension": dim,
        "bilateral": bilateral,
        "form": "P = e_i + s e_j, Q = e_k + t e_l, i < j, k < l, s and t = +1 or -1",
        "count": int(len(pairs)),
        "count_pq_zero": found["count_pq_zero"],
        "count_bilateral": found["count_bilateral"],
        "count_one_sided_only": found["count_pq_zero"] - found["count_bilateral"],
        "distinct_p_index_pairs": len(p_index_pairs),
        "returned": len(shown),
        "truncated": len(pairs) > len(shown),
        "pairs": shown,
        "scope_note": "count is the number of pairs matching this request (bilateral or not). One-sided "
                      "pairs (PQ = 0, QP != 0) are zero divisors too. Two-term zero divisors only; linear "
                      "combinations of Q's that annihilate the same P are also zero divisors and are not "
                      "listed separately.",
    }


async def list_domain_profiles(arguments: Dict[str, Any]) -> Dict[str, Any]:
    from .profiles.manager import ProfileManager
    report(algorithm="profiles.list/2", inputs={})
    from .plans import PLAN_PROFILES, current_plan, default_profile
    pm = ProfileManager()
    profiles = pm.list_profiles()
    plan = current_plan()
    if plan is None:
        return {"success": True, "profiles": profiles}
    included = PLAN_PROFILES[plan]
    for p in profiles:
        if p.get("name") != "custom_request":
            p["included_in_plan"] = p.get("name") in included
    return {"success": True, "plan": plan, "default_profile": default_profile(plan),
            "profiles": profiles}

async def get_version(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Returns the version information for the CAILculator MCP."""
    from . import __version__
    from .provenance import ENGINE_VERSION
    report(algorithm="server.get_version/1", inputs={})
    return {
        "success": True,
        "version": __version__,
        "engine": ENGINE_VERSION,
        "precision": "10^-15",
        "status": "Production Stable"
    }
