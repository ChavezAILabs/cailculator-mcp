"""
Profile Manager - CAILculator v2.0
Dynamic Domain Orchestrator

Responsible for:
- Discovering and listing available profiles
- Loading specific profile logic (terminology, mapping)
- Managing the 'Custom Profile' request pipeline
"""

import os
import json
import logging
from typing import Dict, List, Any, Optional

from .gates import load_gate_record, resolve_tier

logger = logging.getLogger(__name__)

# Where profiles live; tests point this at a temporary copy.
PROFILES_DIR = os.path.dirname(os.path.abspath(__file__))

class ProfileManager:
    """
    Manages the lifecycle and orchestration of domain profiles.
    """

    _PROFILE_METADATA = {
        "algebra":    {"tier": "Academic",   "scope": "Zero-divisor computing, 16D to 256D, in Cayley-Dickson and Clifford algebras."},
        "journalism": {"tier": "Journalist", "scope": "Newsroom: plain, reproducible checks on public and private records, reporting how unusual a result is, never why."},
    }

    def __init__(self, profiles_dir: Optional[str] = None):
        if profiles_dir is None:
            profiles_dir = PROFILES_DIR
        self.profiles_dir = profiles_dir
        self.active_profile: Optional[Dict] = None
        self.active_name: str = "algebra"  # Default

    def list_profiles(self) -> List[Dict[str, Any]]:
        """
        A directory is a profile if it has a manifest.json OR a coefficient_mapping.py
        / terminology.py module. Manifest data wins when present; otherwise a built-in
        descriptor is used. Always appends the commercial 'custom_request' lead entry.
        """
        profiles = []
        for entry in sorted(os.listdir(self.profiles_dir)):
            full_path = os.path.join(self.profiles_dir, entry)
            if not os.path.isdir(full_path) or entry.startswith("__"):
                continue
            manifest_path = os.path.join(full_path, "manifest.json")
            is_profile = (
                os.path.exists(manifest_path)
                or os.path.exists(os.path.join(full_path, "coefficient_mapping.py"))
                or os.path.exists(os.path.join(full_path, "terminology.py"))
            )
            if not is_profile:
                continue
            if os.path.exists(manifest_path):
                try:
                    with open(manifest_path, "r", encoding="utf-8") as f:
                        manifest = json.load(f)
                    status = resolve_tier(manifest, load_gate_record(full_path))
                    profiles.append({**manifest, **status})
                    continue
                except Exception as e:
                    logger.error(f"Failed to load manifest for {entry}: {e}")
            meta = self._PROFILE_METADATA.get(entry, {})
            profiles.append({
                "name": entry,
                "tier": meta.get("tier", "Individual"),
                "scope": meta.get("scope", f"{entry} domain profile."),
            })

        profiles.append({
            "name": "custom_request",
            "tier": "Commercial",
            "scope": "A custom MCP server built for one organization's data and questions, "
                     "the way the newsroom profile was built for reporters.",
            "contact": "paul@chavezailabs.com",
            "note": "Commercial and Enterprise plans: contact us to scope a custom server.",
        })
        return profiles

    def _read_manifest(self, name: str) -> Optional[Dict[str, Any]]:
        if not name or os.path.basename(name) != name:
            return None
        manifest_path = os.path.join(self.profiles_dir, name, "manifest.json")
        if not os.path.exists(manifest_path):
            return None
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def describe(self, name: str) -> Dict[str, Any]:
        """Name, version, and effective tier of a profile, for response provenance."""
        try:
            manifest = self._read_manifest(name)
        except Exception as e:
            logger.error(f"Failed to read manifest for {name}: {e}")
            manifest = None
        if manifest is None:
            return {"name": name, "version": None, "tier": None, "found": False}
        status = resolve_tier(manifest, load_gate_record(os.path.join(self.profiles_dir, name)))
        described = {
            "name": name,
            "version": manifest.get("version"),
            "tier": status["tier"],
            "gate_status": status["gate_status"],
        }
        if status["tier"] == "Experimental":
            described["gates_failed"] = status["gates_failed"]
            if status.get("tier_reason"):
                described["notice"] = status["tier_reason"]
        return described

    def output_policy(self, name: str) -> Dict[str, Any]:
        """The profile's declared output policy (e.g. {"verdicts": "measured_only"})."""
        try:
            manifest = self._read_manifest(name) or {}
        except Exception:
            manifest = {}
        return manifest.get("output_policy", {})
