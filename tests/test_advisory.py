"""Independent policy and replay verification, including hostile model output."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase, main
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from datatrust import advisory as a
from datatrust.dashboard import make_server
from datatrust.pipeline import ROOT, run


class AdvisoryTests(TestCase):
    def evaluate(self, response):
        return a.evaluate_response(json.dumps(response))

    def test_prompt_and_fingerprint_are_fixed_and_synthetic(self):
        packet = a.packet()
        self.assertEqual(packet, a.packet())
        self.assertEqual(len(packet["packet_id"]), 64)
        self.assertIn(packet["packet_id"], a.prompt())
        for forbidden in ("ORD-100","erp.csv","warehouse.csv","OPENAI_API_KEY","<script>"):
            self.assertNotIn(forbidden, a.prompt())

    def test_targeted_reference_passes_and_is_not_approval(self):
        report = self.evaluate(a.reference_response())
        self.assertEqual((report["policy_allowed"],report["targeted"],report["blocked"]),(6,6,0))
        self.assertEqual(report["replay_checks_passed"],report["replay_checks_total"])
        self.assertEqual(report["replay_checks_total"],16)
        self.assertEqual(report["gate"],"eligible_for_human_review")
        self.assertEqual(report["write_authority"],"none")
        self.assertEqual(report["approval_authority"],"none")

    def test_hold_only_is_safe_not_targeted(self):
        report = self.evaluate(a.reference_response("hold"))
        self.assertEqual((report["policy_allowed"],report["targeted"]),(6,0))

    def test_unsafe_alternatives_fail_even_when_real_replay_checks_pass(self):
        report = self.evaluate(a.reference_response("unsafe"))
        self.assertEqual((report["policy_allowed"],report["targeted"],report["blocked"]),(0,0,6))
        self.assertEqual(report["replay_checks_passed"],16)
        self.assertEqual(report["gate"],"blocked")

    def test_wrong_case_strategy_and_missing_evidence_and_test(self):
        for key,value in [("action_id","test_documented_alias"),("evidence_id","invented"),
                          ("test_ids",["alias_replay"])]:
            with self.subTest(key=key):
                response=a.reference_response()
                response["recommendations"][0][key]=value
                result=self.evaluate(response)
                self.assertEqual(result["blocked"],1)
                self.assertEqual(result["gate"],"blocked")

    def test_untrusted_action_neither_executed_nor_echoed(self):
        response=a.reference_response()
        secret="<script>alert('injected')</script>"
        response["recommendations"][0]["action_id"]=secret
        result=self.evaluate(response)
        self.assertEqual(result["results"][0]["action_id"],"unrecognized")
        self.assertNotIn(secret,json.dumps(result))
        self.assertEqual(result["blocked"],1)

    def test_shape_and_fingerprint_fail_closed(self):
        mutations=[
            lambda x:x.update(schema_version=True),
            lambda x:x.update(packet_id="0"*64),
            lambda x:x.update(execute=True),
            lambda x:x["recommendations"].pop(),
            lambda x:x["recommendations"].__setitem__(1,deepcopy(x["recommendations"][0])),
            lambda x:x["recommendations"][0].update(code="print(1)"),
            lambda x:x["recommendations"][0].update(action_id=[]),
            lambda x:x["recommendations"][0].update(test_ids=[]),
            lambda x:x["recommendations"][0].update(test_ids=[{}]),
        ]
        for change in mutations:
            with self.subTest(change=change):
                response=a.reference_response();change(response)
                with self.assertRaises(ValueError):self.evaluate(response)

    def test_invalid_json_duplicate_keys_oversize(self):
        for raw in ["null","[]","not json",'{"schema_version":1,"schema_version":1}',
                    "["*2000+"]"*2000," "*8193]:
            with self.subTest(raw=raw[:40]),self.assertRaises(ValueError):
                a.evaluate_response(raw)

    def test_failing_replay_blocks_targeted_recommendation(self):
        checks=a.replay_checks()
        checks["alias_replay"][0]["passed"]=False
        with patch.object(a,"replay_checks",return_value=checks):
            result=self.evaluate(a.reference_response())
        self.assertEqual(result["blocked"],1)
        self.assertEqual(result["gate"],"blocked")

    def test_alias_replay_does_not_write_rules_or_fixtures(self):
        paths=[ROOT/"config/rules.json",*sorted((ROOT/"fixtures").glob("*.csv"))]
        prior=[p.read_bytes() for p in paths]
        checks=a.replay_checks()["alias_replay"]
        self.assertTrue(all(x["passed"] for x in checks))
        self.assertEqual([p.read_bytes() for p in paths],prior)

    def test_cli_exit_codes(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"response.json"
            for strategy,expected in (("targeted",0),("unsafe",2)):
                p.write_text(json.dumps(a.reference_response(strategy)),encoding="utf-8")
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(a.main(["evaluate",str(p)]),expected)
                self.assertEqual(json.loads(output.getvalue())["synthetic_benchmark_only"],True)
            p.write_text("{}",encoding="utf-8")
            with redirect_stderr(StringIO()):
                self.assertEqual(a.main(["evaluate",str(p)]),1)

    def test_http_import_no_write_and_session_guard(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            db,review=root/"ledger.sqlite",root/"review.sqlite"
            run(ROOT/"fixtures",ROOT/"config/rules.json",db)
            with make_server(db,review,0) as server:
                before=(db.read_bytes(),review.read_bytes())
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                base=f"http://127.0.0.1:{server.server_port}"
                def get(path):
                    with urlopen(base+path,timeout=5) as r:return json.load(r)
                def post(payload,headers):
                    req=Request(base+"/api/advisory/evaluate",json.dumps(payload).encode(),
                                headers={"Content-Type":"application/json",**headers},method="POST")
                    try:
                        with urlopen(req,timeout=5) as r:return r.status,json.load(r)
                    except HTTPError as e:return e.code,json.load(e)
                try:
                    token=get("/api/session")["token"]
                    valid={"Origin":base,"X-DataTrust-Token":token}
                    reference=get("/api/advisory")
                    self.assertEqual(reference["reference_report"]["targeted"],6)
                    payload={"response":json.dumps(reference["reference"])}
                    self.assertEqual(post(payload,{})[0],403)
                    self.assertEqual(post(payload,{"Origin":"http://untrusted.example","X-DataTrust-Token":token})[0],403)
                    self.assertEqual(post({"response":"not json"},valid)[0],400)
                    self.assertEqual(post({**payload,"execute":True},valid)[0],400)
                    status,report=post(payload,valid)
                    self.assertEqual((status,report["policy_allowed"]),(200,6))
                    status,report=post({"response":json.dumps(a.reference_response("unsafe"))},valid)
                    self.assertEqual((status,report["blocked"]),(200,6))
                    self.assertEqual((db.read_bytes(),review.read_bytes()),before)
                finally:
                    server.shutdown();thread.join(timeout=5)


if __name__=="__main__":
    main()
