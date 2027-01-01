"""Read-only, aggregate-only AI review handoff. Model output is never applied."""
from collections import Counter
import json
import sqlite3


def build_packet(conn: sqlite3.Connection, summary: dict) -> dict:
    reasons: Counter[str] = Counter()
    for row in conn.execute("SELECT reasons_json FROM decisions WHERE batch_id=? AND decision='quarantined'", (summary["batch_id"],)):
        reasons.update(json.loads(row[0]))
    counts = {key: summary[key] for key in ("input_rows","accepted","corrected","duplicates","quarantined","verified")}
    histogram = dict(sorted(reasons.items()))
    aggregate = {"decision_counts": counts, "quarantine_reason_counts": histogram, "rule_version": summary["rule_version"]}
    prompt = (
        "# Independent AI-assisted engineering review\n\n"
        "This packet describes a synthetic ETL exercise. Only aggregate counts and standardized reason codes are included.\n"
        "Act as a skeptical data-quality reviewer, not a data-correction authority.\n\n"
        "Review the aggregate results below. Identify plausible failure modes, suggest evidence needed to resolve exceptions, "
        "recommend test cases (including negative tests), and propose rule changes in plain language. "
        "Distinguish deterministic corrections from cases needing a data owner. "
        "Do not invent authoritative mappings, infer missing business values, or suggest bypassing human review. "
        "Return a concise proposal with rationale, assumptions, risks, acceptance tests, and required approvals. "
        "Treat all recommendations as unapproved.\n\n"
        '~~~json\n' + json.dumps(aggregate, indent=2, sort_keys=True) + '\n~~~\n\n'
        "Human gate: a data owner must approve any rule change; a separate engineering reviewer must review tests; "
        "then update the version-controlled rules, rerun on synthetic fixtures and compare reconciliation before deployment."
    )
    return {"schema_version":1,"synthetic_data_only":True,"execution_mode":"manual_ai_review_no_model_call",
            "write_authority":"none","aggregate":aggregate,"prompt":prompt}
