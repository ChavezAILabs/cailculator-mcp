"""
Session state for the newsroom tools: loaded datasets (in memory only), the plan
registry and the audit log (on disk, in the workspace).

Workspace: CAILCULATOR_NEWSROOM_DIR, default ~/.cailculator/newsroom. It holds
``plans/<hash>.json`` and ``log.jsonl``. Dataset rows are never written there; a
dataset is identified by the hash of its file and declared schema, so reloading the
same file gives the same ID.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .records import Record


@dataclass
class Dataset:
    id: str
    name: str
    source: str                      # file path, or the adapter's description of the source
    adapter: str
    adapter_version: str
    content_hash: str                # sha256 of the source bytes
    schema: Dict[str, Any]
    records: List[Record]            # rows kept after data quality
    quality: Dict[str, Any]
    private: bool = False
    summary: Optional[Dict[str, float]] = None       # published figures, from reconcile
    summary_total: Optional[float] = None
    reconciliation: Optional[Dict[str, Any]] = None
    split_value: Optional[str] = None                # the split_by value, for datasets from a split load
    period: Optional[Tuple[date, date]] = None       # the load's period, when it had one
    report_check: Optional[Dict[str, Any]] = None    # reports found and located gaps (F-REC-2)
    refunds: List[Record] = field(default_factory=list)  # contribution refunds (FEC Schedule B), apart from records
    refund_check: Optional[Dict[str, Any]] = None    # refunds loaded, reconciled and matched to donors


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Session:
    workspace: Path
    clock: Callable[[], str] = _utc_now
    datasets: Dict[str, Dataset] = field(default_factory=dict)
    seq: int = 0
    quiet: bool = False   # sensitivity_check reruns: one log entry for the whole check

    def __post_init__(self) -> None:
        (self.workspace / "plans").mkdir(parents=True, exist_ok=True)
        log = self.workspace / "log.jsonl"
        if log.exists():
            lines = [l for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.seq = len(lines)

    # --- datasets ------------------------------------------------------------
    def dataset(self, dataset_id: str) -> Dataset:
        if dataset_id not in self.datasets:
            loaded = ", ".join(sorted(self.datasets)) or "none"
            raise KeyError(f"No dataset {dataset_id!r} in this session (loaded: {loaded}). "
                           f"Datasets are kept in memory only; load the file again with load_dataset.")
        return self.datasets[dataset_id]

    # --- plans ---------------------------------------------------------------
    def plan_path(self, plan_hash: str) -> Path:
        return self.workspace / "plans" / f"{plan_hash.replace(':', '_')}.json"

    def load_plan(self, plan_hash: str) -> Dict[str, Any]:
        p = self.plan_path(plan_hash)
        if not p.exists():
            raise KeyError(f"No registered plan {plan_hash!r} in workspace {self.workspace}")
        return json.loads(p.read_text(encoding="utf-8"))

    # --- audit log -----------------------------------------------------------
    def log(self, entry: Dict[str, Any]) -> int:
        if self.quiet:
            return self.seq
        self.seq += 1
        full = {"seq": self.seq, "time_utc": self.clock(), **entry}
        with (self.workspace / "log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(full, sort_keys=True, default=str) + "\n")
        return self.seq

    def read_log(self) -> List[Dict[str, Any]]:
        p = self.workspace / "log.jsonl"
        if not p.exists():
            return []
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


_SESSION: Optional[Session] = None


def default_workspace() -> Path:
    env = os.environ.get("CAILCULATOR_NEWSROOM_DIR")
    return Path(env) if env else Path.home() / ".cailculator" / "newsroom"


def get_session() -> Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = Session(default_workspace())
    return _SESSION


def reset_session(workspace: Optional[Path] = None, clock: Optional[Callable[[], str]] = None) -> Session:
    """Start a fresh session (tests, or a new workspace)."""
    global _SESSION
    _SESSION = Session(Path(workspace) if workspace else default_workspace(), clock or _utc_now)
    return _SESSION
