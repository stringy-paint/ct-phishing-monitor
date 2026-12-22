"""Regresi untuk kohor temporal, pelabelan, dan hasil eksperimen revisi."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import dns.message
import dns.rcode
import dns.rrset
import httpx
import pytest
from sqlalchemy import select

from src.cohort import METHODS, make_cohort, write_csv, write_json
from src.db import Certificate, Domain, ProtectionCheck, Score, Verification, create_session_factory, save_score
from src.experiment import _load_labels, calibrate, evaluate
from src.llm.base import LLMVerdict
from src.protection import build_policy, confirm_blocks, summarize_timeline, timeline
from src.scorers import run_llm
from src.verify.passive import _observe_http

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
BOUNDS = tuple(START + timedelta(days=days) for days in (0, 10, 20, 40))
IDENTITIES = {"rule": ["", "", ""], "embedding": ["", "fixture", ""], "llm": ["local", "fixture", "v1"]}


def _domain(session, name, stamp, scores):
    certificate = Certificate(
        log_id="fixture", entry_index=0, seen_at=stamp, not_before=stamp - timedelta(minutes=1),
        issuer="fixture", serial_hash=name,
    )
    session.add(certificate)
    session.flush()
    domain = Domain(domain=name, certificate_id=certificate.id, first_seen_at=stamp, ct_logged_at=stamp)
    session.add(domain)
    session.flush()
    for method, score in scores.items():
        provider, model, prompt = IDENTITIES[method]
        save_score(session, domain_id=domain.id, scorer=method, score=score, duration_ms=2, details={},
                   provider=provider, model_id=model, prompt_version=prompt)
    return domain.id


def test_temporal_experiment_on_double_labeled_cohort(tmp_path):
    sf = create_session_factory("sqlite:///:memory:")
    with sf() as session:
        for phase, offset in enumerate((1, 11, 21)):
            for index in range(8):
                name = ("fake" if index % 2 else "legit") + f"{phase}{index}-example.com"
                scores = dict.fromkeys(METHODS, 82 if index % 2 else 12)
                if phase > 0 and index in (2, 3):
                    scores["rule"] = 45
                _domain(session, name, START + timedelta(days=offset), scores)
        _domain(session, "portal.fake01-example.com", START + timedelta(days=22), dict.fromkeys(METHODS, 100))
        _domain(session, "untested.example.net", START + timedelta(days=22), {"rule": 50, "embedding": 50})
        session.commit()
        cohort = make_cohort(session, IDENTITIES, {}, BOUNDS, size=16, seed=42)
    cohort.update(pilot=True, targets_sha256="fixture")
    assert cohort["coverage"]["test"]["group_overlap"] == 1
    assert cohort["coverage"]["test"]["missing_scores"] == 1
    assert len(cohort["rows"]) == 16
    write_json(tmp_path / "cohort.json", cohort)
    labels = [dict(id=r["id"], label="phishing" if r["fqdn"].startswith("fake") else "bukan")
              for r in cohort["rows"]]
    write_csv(tmp_path / "pelabel-1.csv", ("id", "label"), labels)
    changed = [dict(row) for row in labels]
    changed[-1]["label"] = "tidak_pasti"
    write_csv(tmp_path / "pelabel-2.csv", ("id", "label"), changed)
    with pytest.raises(ValueError, match="selisih label"):
        _load_labels(tmp_path)
    write_csv(tmp_path / "adjudikasi.csv", ("id", "label"), [labels[-1]])
    resolved = _load_labels(tmp_path)
    frozen = calibrate(resolved, min_precision=1, min_hits=1)
    comparison = tmp_path / "compare.csv"
    write_csv(comparison, ("id", "score"), (
        dict(id=r["id"], score=r["scores"]["llm"])
        for r in resolved["rows"] if r["phase"] == "test"
    ))
    report = evaluate(resolved, resolved, frozen, tmp_path / "eval", comparison, 50, False)
    assert len(report["methods"]) == 4
    assert {m["n"] for m in report["methods"]} == {8}
    assert report["cascade"]["llm_reduction_pct"] > 0
    assert report["domainlynx_paired"]["predicted"] == 8
    assert "example.com" not in (tmp_path / "eval" / "dataset-staging.csv").read_text()


def test_policy_logs_only_confirmed_dns_blocks_and_preserves_timeline(tmp_path, monkeypatch):
    sf = create_session_factory("sqlite:///:memory:")
    frozen = dict(identities=IDENTITIES, cascade=dict(low=35, high=90, llm_alert=50, llm_block=95))
    with sf() as session:
        domain_id = _domain(session, "lookalike.lab.test", START, {"rule": 95})
        _domain(session, "alert.lab.test", START, {"rule": 42, "llm": 75})
        _domain(session, "pending.lab.test", START, {"rule": 42})
        _domain(session, "www.official.lab.test", START, {"rule": 99})
        session.add(Verification(
            domain_id=domain_id, checked_at=START + timedelta(minutes=5), dns_resolves=True,
            http_status=200, login_form=True, final_url="https://lookalike.lab.test/",
        ))
        session.commit()
        directory = tmp_path / "policy"
        actions = build_policy(session, frozen, START, directory, ["official.lab.test"])
        assert {r["action"] for r in actions} == {"block", "alert", "pending"}
        assert (directory / "phishing-edl.txt").read_text() == "lookalike.lab.test\n"
        assert "lookalike.lab.test IN CNAME ." in (directory / "phishing.rpz").read_text()
        assert _confirm_with_mock_dns(session, directory, monkeypatch) == [0, 1, 0]
        check = session.scalar(select(ProtectionCheck))
        assert check.domain_id == domain_id
        rows = timeline(session, START, START + timedelta(days=1), tmp_path / "timeline.csv")
        target = next(row for row in rows if row["id"] == domain_id)
        assert target["ct_to_go_live_min"] == 5
        assert target["first_block_confirmed_at"] and target["protection_window_min"] < 0
        summary = summarize_timeline(rows)
        assert summary["block_confirmed"] == summary["observed_go_live"] == 1
        assert summary["block_before_go_live_pct"] == 0.0


def _confirm_with_mock_dns(session, directory, monkeypatch):
    control, protected = ("127.0.0.1", 1552), ("127.0.0.1", 1553)

    def reply(name, rdtype, endpoint):
        response = dns.message.make_response(dns.message.make_query(name, rdtype))
        if endpoint == protected or not control_resolves:
            response.set_rcode(dns.rcode.NXDOMAIN)
        else:
            response.answer.append(dns.rrset.from_text(name, 60, "IN", "A", "192.0.2.10"))
        return response

    monkeypatch.setattr("src.protection._query", reply)
    control_resolves = False
    no_control = confirm_blocks(session, directory, protected, control)
    control_resolves = True
    first = confirm_blocks(session, directory, protected, control)
    again = confirm_blocks(session, directory, protected, control)
    return [no_control, first, again]


async def test_go_live_uses_static_form_on_same_hostname():
    def responder(request):
        if request.url.host == "other.lab.test":
            return httpx.Response(302, headers={"location": "https://lookalike.lab.test/"})
        return httpx.Response(
            200, text='<form><input type="password" name="password"></form>',
            headers={"content-type": "text/html"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(responder), follow_redirects=True) as client:
        assert (await _observe_http(client, "lookalike.lab.test"))[-1] is True
        assert (await _observe_http(client, "xn--mnchen-3ya.lab.test"))[-1] is True
        assert (await _observe_http(client, "other.lab.test"))[-1] is None


async def test_cascade_runner_only_calls_llm_for_grey_zone(tmp_path, monkeypatch):
    sf = create_session_factory("sqlite:///:memory:")
    with sf() as session:
        _domain(session, "ignored.lab.test", START, {"rule": 10})
        expected = _domain(session, "grey.lab.test", START, {"rule": 65})
        _domain(session, "blocked.lab.test", START, {"rule": 90})
        _domain(session, "not_scored.lab.test", START, {})
        session.commit()

    async def healthy():
        return True

    async def score(provider, targets, candidates, **kwargs):
        assert candidates == [("grey.lab.test", None)]
        verdict = LLMVerdict(
            skor=72, institusi_tertuju=None, alasan="fixture", provider="local",
            model_id="fixture", prompt_version="v1", latency_ms=2,
            prompt_tokens=None, completion_tokens=None, domain="grey.lab.test",
        )
        return [verdict], SimpleNamespace(dinilai=1, dari_cache=0, belum_dinilai=0, latensi=[2])

    config = tmp_path / "config.json"
    write_json(config, dict(identities=IDENTITIES, cascade=dict(low=35, high=90, llm_alert=50, llm_block=95)))
    monkeypatch.setattr(run_llm, "create_session_factory", lambda _: sf)
    monkeypatch.setattr(run_llm, "load_targets", lambda _: [])
    monkeypatch.setattr(run_llm, "score_candidates", score)
    monkeypatch.setattr(run_llm, "buat_provider", lambda **_: SimpleNamespace(
        name="local", model_id="fixture", health_check=healthy,
    ))
    args = SimpleNamespace(
        cascade=config, provider="local", model="fixture", prompt_version="v1",
        base_url="http://127.0.0.1:11434/v1", api_key=None, all=False, domain=None, limit=None,
    )
    await run_llm.main_async(args)
    with sf() as session:
        assert list(session.scalars(select(Score.domain_id).where(Score.scorer == "llm"))) == [expected]
