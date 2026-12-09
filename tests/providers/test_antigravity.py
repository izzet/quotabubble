from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest

from quotabubble.app.runtime import PollingRuntime
from quotabubble.providers import antigravity
from quotabubble.providers.antigravity import (
    AntigravityProvider,
    _scan_client_ids,
    _scan_client_secrets,
)
from quotabubble.providers.base import Provider, ProviderStatus, UsageSnapshot

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _reader(blob: bytes | None) -> Callable[[str], bytes | None]:
    return lambda target: blob


def _credentials() -> bytes:
    return json.dumps({"token": {"access_token": "test-token"}}).encode("utf-8")


def _client(handler: Callable[[httpx2.Request], httpx2.Response]) -> httpx2.Client:
    return httpx2.Client(transport=httpx2.MockTransport(handler))


def _summary_handler(
    summary: str, models: str, tier_name: str | None = "Antigravity"
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("loadCodeAssist"):
            body: dict[str, object] = {"cloudaicompanionProject": "proj-1"}
            if tier_name:
                body["currentTier"] = {"name": tier_name}
            return httpx2.Response(200, text=json.dumps(body))
        if path.endswith("retrieveUserQuotaSummary"):
            return httpx2.Response(200, text=summary)
        if path.endswith("fetchAvailableModels"):
            return httpx2.Response(200, text=models)
        return httpx2.Response(404)

    return handler


def test_implements_provider_protocol() -> None:
    assert isinstance(AntigravityProvider(credential_reader=_reader(None)), Provider)


def test_detect_reflects_credential_presence() -> None:
    present = AntigravityProvider(credential_reader=_reader(_credentials()))
    absent = AntigravityProvider(credential_reader=_reader(None))

    assert present.detect() is True
    assert absent.detect() is False


def test_missing_credentials_reports_no_credentials() -> None:
    provider = AntigravityProvider(credential_reader=_reader(None))

    assert provider.fetch().status is ProviderStatus.NO_CREDENTIALS


def test_summary_prefers_the_gemini_group() -> None:
    summary = (FIXTURES / "antigravity_quota_summary.json").read_text(encoding="utf-8")
    models = (FIXTURES / "antigravity_models.json").read_text(encoding="utf-8")
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_summary_handler(summary, models)),
    )

    snapshot = provider.fetch()

    assert snapshot.status is ProviderStatus.OK
    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]
    assert [round(window.used_pct, 1) for window in snapshot.windows] == [40.0, 75.0]
    assert snapshot.plan == "Antigravity"


def test_shows_a_non_redundant_tier_name() -> None:
    summary = (FIXTURES / "antigravity_quota_summary.json").read_text(encoding="utf-8")
    models = (FIXTURES / "antigravity_models.json").read_text(encoding="utf-8")
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(
            _summary_handler(summary, models, tier_name="Gemini Code Assist Standard")
        ),
    )

    snapshot = provider.fetch()

    assert snapshot.plan == "Gemini Code Assist Standard"


def test_falls_back_to_model_quota_when_summary_is_empty() -> None:
    models = (FIXTURES / "antigravity_models.json").read_text(encoding="utf-8")
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_summary_handler(json.dumps({"groups": []}), models)),
    )

    snapshot = provider.fetch()

    assert [window.label for window in snapshot.windows] == ["5h"]
    assert round(snapshot.windows[0].used_pct, 1) == 80.0


def _summary_status_handler(
    summary_response: Callable[[httpx2.Request], httpx2.Response], models: str
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("loadCodeAssist"):
            return httpx2.Response(200, json={"cloudaicompanionProject": "proj-1"})
        if path.endswith("retrieveUserQuotaSummary"):
            return summary_response(request)
        if path.endswith("fetchAvailableModels"):
            return httpx2.Response(200, text=models)
        return httpx2.Response(404)

    return handler


def _models() -> str:
    return (FIXTURES / "antigravity_models.json").read_text(encoding="utf-8")


def _summary() -> str:
    return (FIXTURES / "antigravity_quota_summary.json").read_text(encoding="utf-8")


def _no_gemini_summary() -> str:
    return (FIXTURES / "antigravity_quota_summary_no_gemini.json").read_text(encoding="utf-8")


def _gemini_models(remaining: float = 0.982) -> str:
    return json.dumps(
        {
            "models": {
                "gemini-3-flash": {
                    "quotaInfo": {
                        "remainingFraction": remaining,
                        "resetTime": "2026-12-09T01:51:48Z",
                    }
                },
                "claude-sonnet-5-5-low": {
                    "quotaInfo": {
                        "remainingFraction": 1,
                        "resetTime": "2026-12-09T03:25:52Z",
                    }
                },
            }
        }
    )


def _tier_handler(
    load: dict[str, object],
    summary: str,
    models: Callable[[httpx2.Request], httpx2.Response],
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("loadCodeAssist"):
            return httpx2.Response(200, json={"cloudaicompanionProject": "proj-1", **load})
        if path.endswith("retrieveUserQuotaSummary"):
            return httpx2.Response(200, text=summary)
        if path.endswith("fetchAvailableModels"):
            return models(request)
        return httpx2.Response(404)

    return handler


def _fetch_with(
    load: dict[str, object],
    summary: str,
    models: Callable[[httpx2.Request], httpx2.Response],
) -> UsageSnapshot:
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_tier_handler(load, summary, models)),
    )
    return provider.fetch()


def _models_response(text: str) -> Callable[[httpx2.Request], httpx2.Response]:
    return lambda request: httpx2.Response(200, text=text)


_CLI_AGENT = re.compile(r"antigravity/cli/[0-9]+[.][0-9]+[.][0-9]+")
_REAL_DISCOVER_AGY_VERSION = antigravity._discover_agy_version


@pytest.fixture(autouse=True)
def _installed_agy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests off the real `agy`: pretend a fixed version is installed."""
    monkeypatch.setattr(antigravity, "_discover_agy_version", lambda: "1.5.26")


@pytest.fixture
def real_discovery() -> Callable[[], str | None]:
    _REAL_DISCOVER_AGY_VERSION.cache_clear()
    yield _REAL_DISCOVER_AGY_VERSION
    _REAL_DISCOVER_AGY_VERSION.cache_clear()


def _recording_handler(
    agents: list[str],
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        agents.append(request.headers["user-agent"])
        return _tier_handler({}, _summary(), _models_response(_models()))(request)

    return handler


def test_requests_identify_as_the_installed_agy() -> None:
    agents: list[str] = []

    AntigravityProvider(
        credential_reader=_reader(_credentials()),
        agy_version_provider=lambda: "1.7.3",
        client=_client(_recording_handler(agents)),
    ).fetch()

    assert agents
    assert set(agents) == {"antigravity/cli/1.7.3"}


def test_default_identity_uses_the_discovered_agy_version() -> None:
    agents: list[str] = []

    AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_recording_handler(agents)),
    ).fetch()

    assert set(agents) == {"antigravity/cli/1.5.26"}


def test_gemini_weekly_comes_from_the_summary_for_an_agy_identity() -> None:
    """The reported bug: with a bare agent the summary has no Gemini group."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("retrieveUserQuotaSummary") and not _CLI_AGENT.fullmatch(
            request.headers["user-agent"]
        ):
            return httpx2.Response(200, text=_no_gemini_summary())
        return _tier_handler({}, _summary(), _models_response(_models()))(request)

    snapshot = AntigravityProvider(
        credential_reader=_reader(_credentials()), client=_client(handler)
    ).fetch()

    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]
    assert [round(window.used_pct, 1) for window in snapshot.windows] == [40.0, 75.0]
    assert all(window.resets_at is not None for window in snapshot.windows)


def test_without_agy_it_uses_a_bare_agent_and_the_model_quota() -> None:
    agents: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        agents.append(request.headers["user-agent"])
        return _tier_handler(
            {}, _no_gemini_summary(), _models_response(_gemini_models())
        )(request)

    snapshot = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        agy_version_provider=lambda: None,
        client=_client(handler),
    ).fetch()

    assert set(agents) == {antigravity.FALLBACK_USER_AGENT}
    assert snapshot.status is ProviderStatus.OK
    assert round(snapshot.windows[0].used_pct, 1) == 1.8


def _completed(stdout: str, returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["agy"], returncode, stdout=stdout, stderr="")


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        ("1.5.26" + chr(10), "1.5.26"),
        ("agy version 1.5.26 (build 7)" + chr(10), "1.5.26"),
        ("v2.0.1", "2.0.1"),
        ("unknown", None),
        ("", None),
        ("1.5", None),
    ],
)
def test_agy_version_is_read_from_its_output(
    monkeypatch: pytest.MonkeyPatch, stdout: str, expected: str | None
) -> None:
    monkeypatch.setattr(antigravity.subprocess, "run", lambda *a, **k: _completed(stdout))

    assert antigravity._agy_version(Path("agy")) == expected


def test_agy_version_ignores_a_failing_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        antigravity.subprocess, "run", lambda *a, **k: _completed("1.5.26", returncode=1)
    )

    assert antigravity._agy_version(Path("agy")) is None


@pytest.mark.parametrize(
    "error",
    [OSError("not found"), subprocess.TimeoutExpired(["agy"], 5)],
    ids=["os-error", "timeout"],
)
def test_agy_version_is_none_when_it_cannot_run(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise error

    monkeypatch.setattr(antigravity.subprocess, "run", fail)

    assert antigravity._agy_version(Path("agy")) is None


def test_agy_version_runs_quietly_and_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen["args"] = args
        seen.update(kwargs)
        return _completed("1.5.26")

    monkeypatch.setattr(antigravity.subprocess, "run", run)

    antigravity._agy_version(Path("agy"))

    assert seen["args"] == ["agy", "--version"]
    assert seen["timeout"] == antigravity.AGY_VERSION_TIMEOUT_SECONDS
    assert seen["stdin"] is subprocess.DEVNULL
    assert seen["env"]["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true"  # type: ignore[index]


def test_discovery_uses_the_first_agy_that_reports_a_version(
    monkeypatch: pytest.MonkeyPatch, real_discovery: Callable[[], str | None]
) -> None:
    versions = {Path("first"): None, Path("second"): "1.5.26", Path("third"): "9.9.9"}
    monkeypatch.setattr(antigravity, "_agy_paths", lambda: list(versions))
    monkeypatch.setattr(antigravity, "_agy_version", lambda path: versions[path])

    assert real_discovery() == "1.5.26"


def test_discovery_is_none_without_an_agy(
    monkeypatch: pytest.MonkeyPatch, real_discovery: Callable[[], str | None]
) -> None:
    monkeypatch.setattr(antigravity, "_agy_paths", lambda: [])

    assert real_discovery() is None


def test_discovery_runs_agy_once_per_process(
    monkeypatch: pytest.MonkeyPatch, real_discovery: Callable[[], str | None]
) -> None:
    calls: list[Path] = []

    def version(path: Path) -> str:
        calls.append(path)
        return "1.5.26"

    monkeypatch.setattr(antigravity, "_agy_paths", lambda: [Path("agy")])
    monkeypatch.setattr(antigravity, "_agy_version", version)

    assert real_discovery() == "1.5.26"
    assert real_discovery() == "1.5.26"
    assert calls == [Path("agy")]


def test_paid_tier_name_is_the_plan() -> None:
    snapshot = _fetch_with(
        {
            "currentTier": {"id": "free-tier", "name": "Antigravity"},
            "paidTier": {"id": "g1-pro-tier", "name": "Google AI Pro"},
        },
        _summary(),
        _models_response(_models()),
    )

    assert snapshot.plan == "Google AI Pro"


@pytest.mark.parametrize(
    "paid_tier",
    [None, {}, {"name": ""}, {"name": "   "}],
    ids=["absent", "empty", "blank", "whitespace"],
)
def test_plan_falls_back_to_the_current_tier_without_a_paid_name(
    paid_tier: dict[str, object] | None,
) -> None:
    load: dict[str, object] = {"currentTier": {"name": "Gemini Code Assist Standard"}}
    if paid_tier is not None:
        load["paidTier"] = paid_tier

    snapshot = _fetch_with(load, _summary(), _models_response(_models()))

    assert snapshot.plan == "Gemini Code Assist Standard"


def test_free_account_shows_the_current_tier_name() -> None:
    snapshot = _fetch_with(
        {"currentTier": {"id": "free-tier", "name": "Antigravity"}},
        _summary(),
        _models_response(_models()),
    )

    assert snapshot.plan == "Antigravity"


def test_no_tier_information_leaves_the_plan_empty() -> None:
    snapshot = _fetch_with({}, _summary(), _models_response(_models()))

    assert snapshot.plan is None


def test_gemini_usage_from_models_when_summary_has_no_gemini_group() -> None:
    """The reported bug: Gemini usage and reset were invisible behind a Claude-only group."""
    snapshot = _fetch_with(
        {}, _no_gemini_summary(), _models_response(_gemini_models())
    )

    assert snapshot.status is ProviderStatus.OK
    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]
    session, weekly = snapshot.windows
    assert round(session.used_pct, 1) == 1.8
    assert session.resets_at is not None
    assert round(weekly.used_pct, 1) == 10.0


def test_summary_window_wins_when_it_is_busier_than_the_models() -> None:
    summary = json.dumps(
        {
            "groups": [
                {
                    "displayName": "Claude and GPT models",
                    "buckets": [{"window": "5h", "remainingFraction": 0.3}],
                }
            ]
        }
    )

    snapshot = _fetch_with({}, summary, _models_response(_gemini_models()))

    assert [round(window.used_pct, 1) for window in snapshot.windows] == [70.0]


def test_models_add_a_5h_window_when_the_summary_has_only_weekly() -> None:
    summary = json.dumps(
        {
            "groups": [
                {
                    "displayName": "Claude and GPT models",
                    "buckets": [{"window": "weekly", "remainingFraction": 0.5}],
                }
            ]
        }
    )

    snapshot = _fetch_with({}, summary, _models_response(_gemini_models()))

    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]


def test_summary_is_kept_when_models_report_no_quota() -> None:
    snapshot = _fetch_with(
        {}, _no_gemini_summary(), _models_response(json.dumps({"models": {}}))
    )

    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]
    assert [round(window.used_pct, 1) for window in snapshot.windows] == [0.0, 10.0]


@pytest.mark.parametrize("status", [400, 404, 500, 503])
def test_summary_is_kept_when_the_models_call_fails(status: int) -> None:
    snapshot = _fetch_with(
        {}, _no_gemini_summary(), lambda request: httpx2.Response(status)
    )

    assert snapshot.status is ProviderStatus.OK
    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]


def test_models_call_rejecting_auth_reports_expired() -> None:
    snapshot = _fetch_with(
        {}, _no_gemini_summary(), lambda request: httpx2.Response(401)
    )

    assert snapshot.status is ProviderStatus.EXPIRED


def _timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("timed out")


@pytest.mark.parametrize(
    "summary_response",
    [
        lambda request: httpx2.Response(500),
        lambda request: httpx2.Response(503),
        lambda request: httpx2.Response(429),
        lambda request: httpx2.Response(408),
        lambda request: httpx2.Response(200, text="<html>bad gateway</html>"),
        _timeout,
    ],
    ids=["500", "503", "429", "408", "garbled-body", "timeout"],
)
def test_transient_summary_failure_is_an_error_not_a_one_window_guess(
    summary_response: Callable[[httpx2.Request], httpx2.Response],
) -> None:
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_summary_status_handler(summary_response, _models())),
    )

    snapshot = provider.fetch()

    assert snapshot.status is ProviderStatus.ERROR
    assert snapshot.windows == []


@pytest.mark.parametrize(
    "summary_response",
    [
        lambda request: httpx2.Response(400),
        lambda request: httpx2.Response(404),
        lambda request: httpx2.Response(200, json={"groups": "unfamiliar shape"}),
    ],
    ids=["400", "404", "unfamiliar-shape"],
)
def test_unusable_summary_still_falls_back_to_model_quota(
    summary_response: Callable[[httpx2.Request], httpx2.Response],
) -> None:
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_summary_status_handler(summary_response, _models())),
    )

    snapshot = provider.fetch()

    assert snapshot.status is ProviderStatus.OK
    assert [window.label for window in snapshot.windows] == ["5h"]


def test_transient_failure_on_one_endpoint_uses_the_next() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("loadCodeAssist"):
            return httpx2.Response(200, json={"cloudaicompanionProject": "proj-1"})
        if request.url.path.endswith("retrieveUserQuotaSummary"):
            if request.url.host == "daily-cloudcode-pa.googleapis.com":
                return httpx2.Response(503)
            return httpx2.Response(200, text=_summary())
        return httpx2.Response(200, text=_models())

    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()), client=_client(handler)
    )

    snapshot = provider.fetch()

    assert snapshot.status is ProviderStatus.OK
    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]


def test_transient_summary_failure_keeps_the_last_good_weekly_window() -> None:
    """The reported bug: one failed summary call dropped the Weekly row."""
    good = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_summary_handler(_summary(), _models())),
    ).fetch()
    assert [window.label for window in good.windows] == ["5h", "Weekly"]

    failing = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(_summary_status_handler(lambda request: httpx2.Response(503), _models())),
    )
    runtime = PollingRuntime(
        [failing], last_good={"antigravity": good}, save_last_good=lambda snapshots: None
    )

    (shown,) = runtime.poll(force=True)

    assert shown.stale is True
    assert [window.label for window in shown.windows] == ["5h", "Weekly"]


def test_auth_error_reports_expired() -> None:
    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()),
        client=_client(lambda request: httpx2.Response(401)),
    )

    assert provider.fetch().status is ProviderStatus.EXPIRED


def test_network_error_reports_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("boom")

    provider = AntigravityProvider(
        credential_reader=_reader(_credentials()), client=_client(handler)
    )

    assert provider.fetch().status is ProviderStatus.ERROR


def test_scan_finds_client_id_and_secret() -> None:
    data = (
        b"junk\x00"
        + b"884354919052-abc.apps.googleusercontent.com"
        + b"\x00GOCSPX-abcdefghijklmnopqrstuvwxyz12\x00"
    )

    assert _scan_client_ids(data) == ["884354919052-abc.apps.googleusercontent.com"]
    assert _scan_client_secrets(data) == ["GOCSPX-abcdefghijklmnopqrstuvwxyz12"]


def test_refreshes_an_expired_token() -> None:
    summary = (FIXTURES / "antigravity_quota_summary.json").read_text(encoding="utf-8")
    models = (FIXTURES / "antigravity_models.json").read_text(encoding="utf-8")

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "oauth2.googleapis.com":
            assert b"grant_type=refresh_token" in request.content
            return httpx2.Response(200, text=json.dumps({"access_token": "fresh"}))
        path = request.url.path
        if path.endswith("loadCodeAssist"):
            return httpx2.Response(
                200,
                text=json.dumps(
                    {
                        "cloudaicompanionProject": "proj-1",
                        "currentTier": {"name": "Antigravity"},
                    }
                ),
            )
        if path.endswith("retrieveUserQuotaSummary"):
            return httpx2.Response(200, text=summary)
        if path.endswith("fetchAvailableModels"):
            return httpx2.Response(200, text=models)
        return httpx2.Response(404)

    expired = json.dumps(
        {
            "token": {
                "access_token": "old",
                "refresh_token": "refresh",
                "expiry": "2000-01-01T00:00:00Z",
            }
        }
    ).encode("utf-8")

    provider = AntigravityProvider(
        credential_reader=_reader(expired),
        oauth_clients_provider=lambda: (("client-id", "client-secret"),),
        client=_client(handler),
    )

    snapshot = provider.fetch()

    assert snapshot.status is ProviderStatus.OK
    assert [window.label for window in snapshot.windows] == ["5h", "Weekly"]


def test_expired_token_without_refresh_reports_expired() -> None:
    expired = json.dumps(
        {"token": {"access_token": "old", "expiry": "2000-01-01T00:00:00Z"}}
    ).encode("utf-8")

    provider = AntigravityProvider(
        credential_reader=_reader(expired),
        client=_client(lambda request: httpx2.Response(401)),
    )

    assert provider.fetch().status is ProviderStatus.EXPIRED
