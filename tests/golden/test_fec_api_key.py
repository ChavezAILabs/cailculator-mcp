"""F42: a wrong or unreadable FEC API key fails at once with a plain message, and the key file is
read whatever Windows saved it as. No network: urlopen and sleep are replaced."""
import io
import json
import urllib.error

import pytest

from cailculator_mcp.newsroom.adapters import fec_api

KEY = "a" * 40


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.delenv("FEC_API_KEY", raising=False)
    monkeypatch.setattr(fec_api.Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


@pytest.fixture
def calls(monkeypatch):
    """Replace urlopen with a queue of responses; records each URL and every sleep."""
    log = {"urls": [], "sleeps": [], "queue": []}

    def urlopen(url, timeout=None):
        log["urls"].append(url)
        r = log["queue"].pop(0) if log["queue"] else {"results": []}
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(json.dumps(r).encode())

    monkeypatch.setattr(fec_api.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(fec_api.time, "sleep", lambda s: log["sleeps"].append(s))
    return log


def http_error(code, body=None, reason="Error"):
    fp = io.BytesIO(json.dumps(body).encode()) if body is not None else io.BytesIO(b"")
    return urllib.error.HTTPError(f"https://api.open.fec.gov/v1/x/?api_key={KEY}", code, reason, {}, fp)


# --- where the key comes from -------------------------------------------------------------------

def test_variable_wins_over_file(home, monkeypatch):
    (home / ".fec_api_key").write_text("b" * 40)
    monkeypatch.setenv("FEC_API_KEY", f"  {KEY}\n")
    assert fec_api.api_key_source() == (KEY, "the FEC_API_KEY environment variable")


@pytest.mark.parametrize("data", [
    (KEY + "\r\n").encode("utf-8"),
    b"\xef\xbb\xbf" + KEY.encode(),                       # UTF-8 with BOM (some editors)
    b"\xff\xfe" + (KEY + "\r\n").encode("utf-16-le"),     # Windows PowerShell 5.1 `>` and Out-File
    b"\xfe\xff" + (KEY + "\n").encode("utf-16-be"),
], ids=["utf8", "utf8-bom", "utf16-le", "utf16-be"])
def test_key_file_encodings(home, data):
    (home / ".fec_api_key").write_bytes(data)
    key, source = fec_api.api_key_source()
    assert key == KEY and source.startswith("the key file ")


def test_empty_variable_and_empty_file_fall_back_to_demo_key(home, monkeypatch):
    monkeypatch.setenv("FEC_API_KEY", "  ")
    (home / ".fec_api_key").write_text("\n")
    key, source = fec_api.api_key_source()
    assert key == "DEMO_KEY" and "is empty" in source


def test_no_key_at_all(home):
    assert fec_api.api_key_source() == ("DEMO_KEY", "DEMO_KEY (FEC_API_KEY is not set or is empty, and there is no ~/.fec_api_key file)")


# --- refusals fail at once; rate limits and outages are retried ----------------------------------

def test_rejected_key_fails_on_first_try_and_names_the_source(home, calls):
    (home / ".fec_api_key").write_text(KEY)
    calls["queue"] = [http_error(403, {"error": {"code": "API_KEY_INVALID", "message": "An invalid api_key was supplied."}})]
    with pytest.raises(fec_api.FECKeyError) as e:
        fec_api.http_get("/committee/C00000000/", {})
    msg = str(e.value)
    assert len(calls["urls"]) == 1 and calls["sleeps"] == []
    assert "API_KEY_INVALID" in msg and "the key file" in msg and ".fec_api_key" in msg
    assert KEY not in msg and e.value.__cause__ is None and e.value.__suppress_context__


def test_rejected_demo_key_points_to_the_guide(home, calls):
    calls["queue"] = [http_error(403)]
    with pytest.raises(fec_api.FECKeyError, match="refused DEMO_KEY .*Getting an FEC API key"):
        fec_api.http_get("/x/", {})
    assert calls["sleeps"] == []


def test_bad_request_fails_at_once_without_the_key(home, monkeypatch, calls):
    monkeypatch.setenv("FEC_API_KEY", KEY)
    calls["queue"] = [http_error(404, reason="Not Found")]
    with pytest.raises(RuntimeError, match="refused the request for /schedule_a/ \\(404 Not Found") as e:
        fec_api.http_get("/schedule_a/", {})
    assert not isinstance(e.value, fec_api.FECKeyError)
    assert len(calls["urls"]) == 1 and KEY not in str(e.value)


@pytest.mark.parametrize("err", [http_error(429, {"error": {"code": "OVER_RATE_LIMIT"}}),
                                 http_error(503), urllib.error.URLError("timed out"),
                                 ValueError("cut-off response")])
def test_rate_limits_and_outages_are_retried(home, monkeypatch, calls, err):
    monkeypatch.setenv("FEC_API_KEY", KEY)
    calls["queue"] = [err, err, {"results": [1]}]
    assert fec_api.http_get("/x/", {}) == {"results": [1]}
    assert calls["sleeps"] == [10, 20]


def test_rate_limit_gives_up_after_eight_tries_with_a_plain_message(home, calls):
    calls["queue"] = [http_error(429, reason="Too Many Requests") for _ in range(8)]
    with pytest.raises(RuntimeError, match="after 8 tries .*rate limit; DEMO_KEY allows only 30 requests an hour"):
        fec_api.http_get("/x/", {})
    assert len(calls["urls"]) == 8 and len(calls["sleeps"]) == 7
