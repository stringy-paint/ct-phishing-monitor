"""Kebijakan DNS laboratorium dan garis waktu proteksi dari SQLite."""

from __future__ import annotations

import argparse
import csv
import hashlib
import ipaddress
import json
import re
import statistics
from pathlib import Path
from urllib.parse import urlsplit

import dns.exception
import dns.message
import dns.query
import dns.rcode
import dns.rdatatype
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from src.cascade import Cascade
from src.cohort import scores_for, utc_timestamp, write_csv, write_json
from src.config import get_settings
from src.db import (
    BlacklistHit, Certificate, Domain, ProtectionCheck, Verification,
    as_utc, create_session_factory, utcnow,
)
from src.filter.candidates import load_targets

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_ZONE = "ct-phishing.rpz"
FIELDS = ("id", "fqdn", "rule_score", "llm_score", "action")


def _dns_name(value: str) -> str:
    name = value.rstrip(".").encode("idna").decode("ascii").lower()
    labels = name.split(".")
    if len(name) > 253 or len(labels) < 2 or not all(_LABEL.fullmatch(l) for l in labels):
        raise ValueError("FQDN tidak sah")
    if labels[-1].isdigit():
        raise ValueError("alamat IP bukan nama DNS")
    return name


def _rpz(names, serial: int) -> str:
    header = f"$ORIGIN {_ZONE}.\n$TTL 60\n@ IN SOA localhost. hostmaster.localhost. {serial} 300 60 86400 60\n@ IN NS localhost.\n"
    return header + "".join(f"{name} IN CNAME .\n" for name in sorted(names))


def build_policy(session, frozen, since, output: Path, official) -> list[dict]:
    policy = Cascade(**frozen["cascade"])
    scores = scores_for(session, {key: frozen["identities"][key] for key in ("rule", "llm")})
    official = {_dns_name(name) for name in official}
    rows = []
    domains = session.scalars(select(Domain).where(
        Domain.is_candidate.is_(True), Domain.first_seen_at >= since,
    ).order_by(Domain.domain))
    for domain in domains:
        values = scores.get(domain.id, {})
        if "rule" not in values:
            continue
        try:
            name = _dns_name(domain.domain)
        except (ValueError, UnicodeError):
            continue
        if any(name == family or name.endswith("." + family) for family in official):
            continue
        rule = values["rule"].score
        llm = values["llm"].score if "llm" in values else None
        action = policy.action(rule, llm)
        rows.append(dict(id=domain.id, fqdn=name, rule_score=rule, llm_score=llm, action=action))
    now = utcnow()
    rpz = output / "phishing.rpz"
    active = sorted({r["fqdn"] for r in rows if r["action"] == "block"})
    output.mkdir(parents=True, exist_ok=False)
    rpz.write_text(_rpz(active, int(now.timestamp())), encoding="ascii")
    (output / "phishing-edl.txt").write_text("".join(f"{name}\n" for name in active), encoding="ascii")
    decisions = output / "decisions.csv"
    write_csv(decisions, FIELDS, rows)
    write_json(output / "manifest.json", dict(
        generated_at=now.isoformat(), since=since.isoformat(), zone=_ZONE,
        rpz_sha256=hashlib.sha256(rpz.read_bytes()).hexdigest(),
        decisions_sha256=hashlib.sha256(decisions.read_bytes()).hexdigest(),
    ))
    return rows


def _endpoint(value: str):
    address, separator, port_text = value.rpartition("@")
    if not separator:
        address, port_text = value, "53"
    ip = ipaddress.ip_address(address)
    port = int(port_text)
    if not ip.is_loopback or not 1 <= port <= 65535:
        raise ValueError("Gunakan resolver lab loopback dalam format alamat@port.")
    return str(ip), port


def _query(name, rdtype, endpoint):
    request = dns.message.make_query(name + ".", rdtype)
    return dns.query.tcp(request, endpoint[0], port=endpoint[1], timeout=3)


def confirm_blocks(session, directory: Path, resolver, control) -> int:
    if resolver == control:
        raise ValueError("resolver RPZ dan kontrol harus berbeda")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    decisions = directory / "decisions.csv"
    for key, filename in (("rpz_sha256", directory / "phishing.rpz"), ("decisions_sha256", decisions)):
        if hashlib.sha256(filename.read_bytes()).hexdigest() != manifest[key]:
            raise ValueError(f"Snapshot kebijakan berubah: {filename.name}")
    confirmed = []
    name_port = f"{resolver[0]}@{resolver[1]}"
    with decisions.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["action"] != "block":
                continue
            name = _dns_name(row["fqdn"])
            domain = session.get(Domain, int(row["id"]))
            if domain is None or _dns_name(domain.domain) != name:
                raise ValueError("snapshot kebijakan bukan berasal dari basis data ini")
            try:
                blocked = False
                for rdtype in (dns.rdatatype.A, dns.rdatatype.AAAA):
                    baseline = _query(name, rdtype, control)
                    if baseline.rcode() == dns.rcode.NOERROR and any(
                        rrset.rdtype == rdtype for rrset in baseline.answer
                    ):
                        blocked = _query(name, rdtype, resolver).rcode() == dns.rcode.NXDOMAIN
                        if blocked:
                            break
            except (OSError, dns.exception.DNSException):
                continue
            if blocked:
                confirmed.append(dict(
                    domain_id=domain.id, policy_sha256=manifest["rpz_sha256"],
                    resolver=name_port, checked_at=utcnow(),
                ))
    if not confirmed:
        return 0
    stmt = insert(ProtectionCheck).on_conflict_do_nothing(
        index_elements=["domain_id", "policy_sha256", "resolver"],
    )
    recorded = sum(session.execute(stmt.values(row)).rowcount for row in confirmed)
    session.commit()
    return recorded


def _minutes(later, earlier):
    return round((later - earlier).total_seconds() / 60, 3) if later and earlier else None


def timeline(session, since, until, output: Path):
    q = select(Domain, Certificate.not_before).join(Certificate).where(
        Domain.first_seen_at >= since, Domain.first_seen_at < until,
    ).order_by(Domain.first_seen_at, Domain.id)
    rows = []
    for domain, not_before in session.execute(q):
        first_seen = as_utc(domain.first_seen_at)
        records = list(session.scalars(select(Verification).where(
            Verification.domain_id == domain.id,
        ).order_by(Verification.checked_at)))
        first_dns = next((as_utc(v.checked_at) for v in records if v.dns_resolves), None)
        http = [v for v in records if v.dns_resolves and v.http_status == 200 and
                v.final_url and (urlsplit(v.final_url).hostname or "").lower().rstrip(".")
                == domain.domain.lower().rstrip(".")]
        first_http = as_utc(http[0].checked_at) if http else None
        first_live = next((as_utc(v.checked_at) for v in http if v.login_form), None)
        previous_no_form = max((as_utc(v.checked_at) for v in http if v.login_form is False and
                                first_live and as_utc(v.checked_at) < first_live), default=None)
        blocked = session.scalar(select(ProtectionCheck.checked_at).where(
            ProtectionCheck.domain_id == domain.id,
        ).order_by(ProtectionCheck.checked_at).limit(1))
        blocked = as_utc(blocked)
        hits = list(session.scalars(select(BlacklistHit).where(BlacklistHit.domain_id == domain.id)))
        for hit in hits or [None]:
            bl_time = as_utc(hit.first_listed_at or hit.detected_at) if hit else None
            ct = as_utc(domain.ct_logged_at)
            valid_from = as_utc(not_before)
            rows.append(dict(
                id=domain.id, fqdn=domain.domain, cert_not_before=valid_from, ct_logged_at=ct,
                first_seen_at=first_seen, first_dns_at=first_dns, first_http_200_at=first_http,
                previous_no_login_observed_at=previous_no_form, first_login_form_at=first_live,
                first_block_confirmed_at=blocked, blacklist_source=hit.source if hit else None,
                blacklist_observed_at=as_utc(hit.detected_at) if hit else None,
                blacklist_reference_at=bl_time,
                blacklist_basis=("source_timestamp" if hit.first_listed_at else "poll") if hit else None,
                cert_not_before_to_block_min=_minutes(blocked, valid_from),
                ct_to_block_min=_minutes(blocked, ct),
                observation_to_block_min=_minutes(blocked, first_seen),
                ct_to_go_live_min=_minutes(first_live, ct),
                protection_window_min=_minutes(first_live, blocked),
                block_to_blacklist_min=_minutes(bl_time, blocked),
            ))
    fields = (
        "id", "fqdn", "cert_not_before", "ct_logged_at", "first_seen_at", "first_dns_at",
        "first_http_200_at", "previous_no_login_observed_at", "first_login_form_at",
        "first_block_confirmed_at", "blacklist_source", "blacklist_observed_at",
        "blacklist_reference_at", "blacklist_basis", "cert_not_before_to_block_min",
        "ct_to_block_min", "observation_to_block_min", "ct_to_go_live_min",
        "protection_window_min", "block_to_blacklist_min",
    )
    write_csv(output, fields, rows)
    return rows


def summarize_timeline(rows):
    def distribution(values):
        present = [value for value in values if value is not None]
        if not present:
            return {"n": 0, "median_min": None, "q1_min": None, "q3_min": None}
        quartiles = statistics.quantiles(present, n=4, method="inclusive") if len(present) > 1 else present * 3
        return dict(n=len(present), median_min=statistics.median(present),
                    q1_min=quartiles[0], q3_min=quartiles[2])

    unique = {row["id"]: row for row in rows}
    domains = list(unique.values())
    fields = (
        "cert_not_before_to_block_min", "ct_to_block_min", "observation_to_block_min",
        "ct_to_go_live_min", "protection_window_min",
    )
    measurements = {field: distribution(row[field] for row in domains) for field in fields}
    eligible = [r["protection_window_min"] for r in domains if r["protection_window_min"] is not None]
    blacklist = {}
    for source, basis in sorted({
        (r["blacklist_source"], r["blacklist_basis"]) for r in rows if r["blacklist_source"]
    }):
        blacklist.setdefault(source, {})[basis] = distribution(
            r["block_to_blacklist_min"] for r in rows
            if r["blacklist_source"] == source and r["blacklist_basis"] == basis
        )
    return dict(
        domains=len(domains), block_confirmed=sum(r["first_block_confirmed_at"] is not None for r in domains),
        observed_go_live=sum(r["first_login_form_at"] is not None for r in domains),
        compared_block_and_go_live=len(eligible),
        block_before_go_live_pct=100 * sum(value > 0 for value in eligible) / len(eligible) if eligible else None,
        timing=measurements, block_to_blacklist=blacklist,
    )


def main() -> None:
    p = argparse.ArgumentParser(description="Ekspor kebijakan RPZ/EDL dan pengukuran DNS lab.")
    subs = p.add_subparsers(dest="command", required=True)
    build = subs.add_parser("build")
    build.add_argument("--calibration", type=Path, required=True)
    build.add_argument("--since", type=utc_timestamp, required=True)
    build.add_argument("--out", type=Path, required=True)
    check = subs.add_parser("confirm")
    check.add_argument("--policy", type=Path, required=True)
    check.add_argument("--resolver", type=_endpoint, required=True)
    check.add_argument("--control", type=_endpoint, required=True)
    times = subs.add_parser("timeline")
    times.add_argument("--since", type=utc_timestamp, required=True)
    times.add_argument("--until", type=utc_timestamp, required=True)
    times.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    settings = get_settings()
    with create_session_factory(settings.db_url, create=False)() as session:
        try:
            if args.command == "build":
                frozen = json.loads(args.calibration.read_text(encoding="utf-8"))
                official = [fqdn for t in load_targets(settings.targets_path) for fqdn in t.domain_sah]
                decisions = build_policy(session, frozen, args.since, args.out, official)
                summary = {a: sum(d["action"] == a for d in decisions) for a in ("block", "alert", "pending")}
                print(json.dumps(summary))
            elif args.command == "confirm":
                print(f"Blokir baru dikonfirmasi: {confirm_blocks(session, args.policy, args.resolver, args.control)}")
            else:
                summary = args.out.with_suffix(".json")
                if summary == args.out or args.out.exists() or summary.exists() or args.since >= args.until:
                    raise ValueError("Gunakan berkas keluaran baru dan pastikan since < until.")
                rows = timeline(session, args.since, args.until, args.out)
                write_json(summary, summarize_timeline(rows))
                print(f"Baris garis waktu: {len(rows)}")
        except (OSError, ValueError) as exc:
            p.error(str(exc))


if __name__ == "__main__":
    main()
