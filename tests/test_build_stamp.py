"""F30: in a source checkout the build stamp is taken at start, and a checkout that has moved on
since says so instead of describing code that is no longer what runs."""
from cailculator_mcp import provenance as pv


def test_stamp_marks_a_checkout_changed_since_start(monkeypatch):
    monkeypatch.setattr(pv, "build_info", lambda: {"build_commit": "abc1234", "build_commit_source": "git",
                                                   "golden_suite": None})
    monkeypatch.setattr(pv, "_current_stamp", lambda: "def5678")
    s = pv.build_stamp()
    assert s["build_commit"] == "abc1234+changed-since-start" and s["build_commit_now"] == "def5678"
    monkeypatch.setattr(pv, "_current_stamp", lambda: "abc1234")
    assert pv.build_stamp() == {"build_commit": "abc1234", "build_commit_source": "git", "golden_suite": None}


def test_release_stamp_is_fixed(monkeypatch):
    monkeypatch.setattr(pv, "build_info", lambda: {"build_commit": "abc1234", "build_commit_source": "build",
                                                   "golden_suite": 9})
    monkeypatch.setattr(pv, "_current_stamp", lambda: (_ for _ in ()).throw(AssertionError("git asked")))
    assert pv.build_stamp()["build_commit"] == "abc1234"
