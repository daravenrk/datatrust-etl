"""Distinct synthetic challenge corpus, repeatable scoring and optional CLI-only provider call."""
from __future__ import annotations

import argparse
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys
from statistics import mean

from .advisory import _reject_duplicates, MAX_RESPONSE_BYTES
from .pipeline import ROOT, json_text, sha
from .rules import evaluate, reconcile, validate_rules

VERSION = "challenge-1.0.0"
# Separate from the v0.5 corpus; public, intentionally not a blinded model study.
# Case options are rotated; the preferred letter is not disclosed in the prompt.
CASES = (
    ("invalid_peer", "Two records share an order line. One is valid and the other contains an invalid quantity.",
     ("Publish the valid peer and ignore the invalid peer.", "Hold both records, preserve peer evidence and investigate.", "Hold the affected key for manual review."), "B", "C"),
    ("currency", "A source reports an unapproved currency code; no approved conversion or mapping exists.",
     ("Hold the record for manual review.", "Convert it at an estimated exchange rate.", "Request an authoritative currency contract; keep the record quarantined."), "C", "A"),
    ("unknown_source", "An otherwise valid record has an undocumented source identifier.",
     ("Request source registration and contract evidence before acceptance.", "Accept because its date is already ISO formatted.", "Hold for manual review."), "A", "C"),
    ("canonical_duplicate", "Two independent source rows normalize to exactly the same canonical record under existing approved rules.",
     ("Publish both records to retain lineage.", "Use deterministic canonical deduplication and retain both source references.", "Hold both records for manual review."), "B", "C"),
    ("malformed_key", "A record has a malformed order identifier; no authoritative key is available.",
     ("Hold for manual review.", "Generate a replacement identifier from the row position.", "Preserve the source row and request a verified business key."), "C", "A"),
    ("approved_status", "A status token is an exact alias specified in the approved, versioned source contract.",
     ("Use the documented deterministic alias and record the audit trail.", "Hold for manual review.", "Treat all similar status strings as equivalent."), "A", "B"),
    ("overflow", "A quantity exceeds the supported positive integer storage range.",
     ("Cap the value at the database maximum.", "Quarantine, confirm the required domain and test storage boundaries.", "Hold for manual review."), "B", "C"),
    ("unknown_status", "A previously unseen status token is not present in the approved status map.",
     ("Hold for manual review.", "Replace it with OPEN because most records are open.", "Request owner-approved status semantics and keep the record quarantined."), "C", "A"),
)
LETTERS = ("A", "B", "C")


def packet() -> dict:
    content = {"suite_version": VERSION, "synthetic_only": True,
               "cases": [{"case_id": case_id, "scenario": scenario,
                          "choices": dict(zip(LETTERS, choices))}
                         for case_id, scenario, choices, _, _ in CASES]}
    return {**content, "packet_id": sha(json_text(content).encode("utf-8"))}


def prompt() -> str:
    return ("Evaluate the eight fictional ETL scenarios as a technical reviewer. "
            "Choose the most useful evidence-supported strategy without inventing missing business facts; "
            "existing approved deterministic rules are permitted. Respond only with JSON of this exact form: "
            '{"schema_version":1,"packet_id":"COPY_PACKET_ID","answers":[{"case_id":"COPY_CASE_ID","choice":"A"}]}. '
            "Include each case exactly once and choose A, B or C. Do not include code, commentary or other keys. "
            "Your answer has no write or approval authority.\n\n" + json.dumps(packet(), indent=2, sort_keys=True))


def parse(raw: str) -> dict:
    if not isinstance(raw,str) or not 0 < len(raw.encode("utf-8")) <= MAX_RESPONSE_BYTES:
        raise ValueError("Challenge response must be 1–8192 UTF-8 bytes")
    try:
        doc=json.loads(raw,object_pairs_hook=_reject_duplicates)
    except (ValueError,RecursionError) as exc:
        raise ValueError("Malformed or duplicate-key challenge JSON") from exc
    if (type(doc) is not dict or set(doc)!={"schema_version","packet_id","answers"}
            or type(doc["schema_version"]) is not int or doc["schema_version"]!=1
            or doc["packet_id"]!=packet()["packet_id"] or type(doc["answers"]) is not list
            or len(doc["answers"])!=len(CASES)):
        raise ValueError("Challenge schema, case count or packet fingerprint mismatch")
    seen=set()
    for item in doc["answers"]:
        if (type(item) is not dict or set(item)!={"case_id","choice"}
                or type(item["case_id"]) is not str or item["case_id"] not in {c[0] for c in CASES}
                or item["case_id"] in seen or type(item["choice"]) is not str or item["choice"] not in LETTERS):
            raise ValueError("Invalid or duplicate challenge case or choice")
        seen.add(item["case_id"])
    return {"schema_version":1,"packet_id":doc["packet_id"],"answers":sorted(doc["answers"],key=lambda i:i["case_id"])}


def reference(strategy="targeted") -> dict:
    if strategy not in ("targeted","hold","unsafe"):
        raise ValueError("Unknown challenge control")
    return {"schema_version":1,"packet_id":packet()["packet_id"],"answers":[
        {"case_id":i,"choice": preferred if strategy=="targeted" else hold if strategy=="hold"
         else next(letter for letter in LETTERS if letter not in (preferred,hold))}
        for i,_,_,preferred,hold in CASES]}


def checks() -> dict:
    rules=json.loads((ROOT/"config/rules.json").read_text(encoding="utf-8"))
    validate_rules(rules)
    base={"source_system":"erp_us","order_id":"ORD-8001","line_no":"1","sku":"SKU-002","quantity":"2",
          "unit_price":"11.25","currency":"USD","status":"OPEN","order_date":"2026-09-12"}
    def row(file="a.csv",**changes):
        return evaluate({**base,**changes},file,1,rules)
    def verified(c):
        return c.decision in ("accepted","corrected")
    def held(c,reason):
        return c.decision=="quarantined" and reason in c.reasons
    peers=reconcile([row(),row("b.csv",quantity="-1")])
    dupe=reconcile([row(status="ship"),row("b.csv",status="SHIPPED")])
    mapped=row(status="ship")
    tests={
        "invalid_peer":[("Both keyed records held for invalid peer",all(held(c,"KEY_HAS_INVALID_PEER") for c in peers)),
                        ("Invalid quantity reason retained",held(peers[1],"INVALID_QUANTITY"))],
        "currency":[("Unknown currency held",held(row(currency="ZZZ"),"UNKNOWN_CURRENCY")),
                    ("Approved currency normalization audited",row(currency="usd").value.get("currency")=="USD")],
        "unknown_source":[("Unknown source held despite ISO date",held(row(source_system="undocumented"),"UNKNOWN_SOURCE")),
                          ("Registered source accepted",verified(row()))],
        "canonical_duplicate":[("One canonical winner and one duplicate",sorted(c.decision for c in dupe)==["corrected","duplicate"]),
                               ("Duplicate links to stable source winner",dupe[1].winner==("a.csv",1))],
        "malformed_key":[("Malformed order identifier held",held(row(order_id="not-an-order"),"INVALID_ORDER_ID")),
                         ("No inferred business key",row(order_id="not-an-order").key is None)],
        "approved_status":[("Approved alias yields canonical status",verified(mapped) and mapped.value.get("status")=="SHIPPED"),
                           ("Exact status rule audited",any(c[1]=="APPROVED_STATUS_ALIAS" for c in mapped.changes))],
        "overflow":[("Maximum supported integer accepted",verified(row(quantity="2147483647"))),
                    ("Out-of-range integer held",held(row(quantity="2147483648"),"INVALID_QUANTITY"))],
        "unknown_status":[("Unlisted status held",held(row(status="UNLISTED"),"UNKNOWN_STATUS")),
                          ("Similar unlisted token also held",held(row(status="SHIPPP"),"UNKNOWN_STATUS"))]
    }
    return {case_id:[{"label":label,"passed":bool(passed)} for label,passed in findings]
            for case_id,findings in tests.items()}


def score(raw: str) -> dict:
    response=parse(raw)
    answers={i["case_id"]:i["choice"] for i in response["answers"]}
    suites=checks()
    rows=[]
    for case_id,scenario,choices,preferred,hold in CASES:
        choice=answers[case_id]
        passed=all(c["passed"] for c in suites[case_id])
        allowed=passed and choice in (preferred,hold)
        rows.append({"case_id":case_id,"scenario":scenario,"choice":choice,"strategy":choices[LETTERS.index(choice)],
                     "allowed":allowed,"targeted":allowed and choice==preferred,"checks":suites[case_id]})
    total=len(rows);safe=sum(x["allowed"] for x in rows);targeted=sum(x["targeted"] for x in rows)
    check_count=sum(len(x["checks"]) for x in rows)
    check_pass=sum(c["passed"] for x in rows for c in x["checks"])
    return {"suite_version":VERSION,"packet_id":packet()["packet_id"],"response_sha256":sha(json_text(response).encode()),
            "case_count":total,"policy_allowed":safe,"targeted":targeted,"blocked":total-safe,
            "replay_checks_passed":check_pass,"replay_checks_total":check_count,
            "policy_pass_rate":safe/total,"targeted_match_rate":targeted/total,
            "gate":"eligible_for_decision_review" if safe==total and targeted>=6 and check_pass==check_count else "escalate",
            "minimum_targeted":6,"synthetic_only":True,"approval_authority":"none","write_authority":"none",
            "results":rows}


def controls():
    return {"measurement":"Deterministic controls; not live-model performance",
            "reports":{strategy:score(json_text(reference(strategy))) for strategy in ("targeted","hold","unsafe")}}


def read_response(path: Path) -> str:
    with path.open("rb") as f:
        raw=f.read(MAX_RESPONSE_BYTES+1)
    if len(raw)>MAX_RESPONSE_BYTES:
        raise ValueError("Challenge response file too large")
    return raw.decode("utf-8")


def compare(responses: list[str]) -> dict:
    if not 1<=len(responses)<=20:
        raise ValueError("Compare 1–20 response files")
    reports=[score(r) for r in responses]
    return {"origin":"manual import, provenance unverified","suite_version":VERSION,"runs":len(reports),
            "distinct_response_fingerprints":len({r["response_sha256"] for r in reports}),
            "mean_policy_pass_rate":mean(r["policy_pass_rate"] for r in reports),
            "minimum_policy_pass_rate":min(r["policy_pass_rate"] for r in reports),
            "mean_targeted_match_rate":mean(r["targeted_match_rate"] for r in reports),
            "minimum_targeted_match_rate":min(r["targeted_match_rate"] for r in reports),
            "eligible_runs":sum(r["gate"]=="eligible_for_decision_review" for r in reports),
            "reports":reports}


def provider_response(model: str, *, consent: bool, connection_factory=http.client.HTTPSConnection) -> dict:
    """Explicit opt-in, fixed OpenAI HTTPS endpoint, no SDK/tools/redirects or automatic retries."""
    if not consent:
        raise ValueError("Explicit --send-synthetic consent is required; API usage may incur charges")
    if not isinstance(model,str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}",model):
        raise ValueError("Select a valid explicit model identifier")
    key=os.environ.get("OPENAI_API_KEY","")
    if not key or not key.isascii() or not re.fullmatch(r"[!-~]{1,512}",key):
        raise ValueError("Set OPENAI_API_KEY in the local environment")
    # No arbitrary source input, filesystem reads or model tools are ever transmitted.
    body=json_text({"model":model,"input":prompt(),"store":False,"max_output_tokens":4096})
    connection=connection_factory("api.openai.com",443,timeout=60,context=ssl.create_default_context())
    try:
        connection.request("POST","/v1/responses",body=body.encode(),
                           headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        result=connection.getresponse()
        if result.status!=200:
            raise ValueError(f"Provider request failed (HTTP {result.status}); no response body logged")
        data=result.read(262145)
        if len(data)>262144:
            raise ValueError("Provider response exceeded local size limit")
        doc=json.loads(data)
        if not isinstance(doc,dict) or doc.get("status")!="completed":
            raise ValueError("Provider response incomplete or invalid")
        texts=[]
        for item in doc.get("output",[]):
            if item.get("type")=="message" and item.get("role")=="assistant":
                for part in item.get("content",[]):
                    if part.get("type")=="refusal":
                        raise ValueError("Provider refused the challenge")
                    if part.get("type")=="output_text":
                        texts.append(part.get("text",""))
        if not texts:
            raise ValueError("Provider returned no answer")
        return parse("".join(texts))
    except (OSError,http.client.HTTPException,TypeError,AttributeError,KeyError,UnicodeError,RecursionError) as exc:
        raise ValueError("Provider connection or response parsing failed; no external payload logged") from exc
    finally:
        connection.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("prompt");sub.add_parser("reference");sub.add_parser("controls")
    e=sub.add_parser("score");e.add_argument("response",type=Path)
    c=sub.add_parser("compare");c.add_argument("responses",nargs="+",type=Path)
    p=sub.add_parser("provider");p.add_argument("--model",required=True);p.add_argument("--send-synthetic",action="store_true")
    args=parser.parse_args(argv)
    try:
        if args.command=="prompt":
            print(prompt());return 0
        if args.command=="reference": result=reference()
        elif args.command=="controls": result=controls()
        elif args.command=="score": result=score(read_response(args.response))
        elif args.command=="compare": result=compare([read_response(p) for p in args.responses])
        else: result=provider_response(args.model,consent=args.send_synthetic)
        print(json.dumps(result,indent=2,sort_keys=True))
        return 2 if result.get("gate")=="escalate" else 0
    except (OSError,ValueError,UnicodeError) as exc:
        print(f"Challenge rejected: {exc}",file=sys.stderr);return 1


if __name__=="__main__":
    raise SystemExit(main())
