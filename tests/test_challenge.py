from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch, Mock
from datatrust import challenge as c
from datatrust import advisory


class ChallengeTests(TestCase):
    def test_distinct_public_corpus_and_control_results(self):
        self.assertNotEqual(c.packet()["packet_id"],advisory.packet()["packet_id"])
        self.assertEqual(len(c.packet()["cases"]),8)
        self.assertNotIn("preferred",json.dumps(c.packet()))
        reports=c.controls()["reports"]
        self.assertEqual((reports["targeted"]["policy_allowed"],reports["targeted"]["targeted"]),(8,8))
        self.assertEqual((reports["hold"]["policy_allowed"],reports["hold"]["targeted"]),(8,0))
        self.assertEqual(reports["unsafe"]["blocked"],8)
        self.assertEqual(reports["hold"]["gate"],"escalate")
        self.assertEqual(reports["targeted"]["gate"],"eligible_for_decision_review")
        for r in reports.values():
            self.assertEqual((r["replay_checks_passed"],r["replay_checks_total"]),(16,16))
            self.assertEqual(r["write_authority"],"none")

    def test_threshold_and_replay_failure(self):
        response=c.reference()
        hold=c.reference("hold")["answers"]
        response["answers"][:2]=hold[:2]
        self.assertEqual(c.score(json.dumps(response))["gate"],"eligible_for_decision_review")
        response["answers"][2]=hold[2]
        self.assertEqual(c.score(json.dumps(response))["gate"],"escalate")
        checks=c.checks();checks["overflow"][0]["passed"]=False
        with patch.object(c,"checks",return_value=checks):
            self.assertEqual(c.score(json.dumps(c.reference()))["gate"],"escalate")

    def test_repeated_responses_measured_without_model_claim(self):
        target=json.dumps(c.reference());hold=json.dumps(c.reference("hold"))
        r=c.compare([target,target,hold])
        self.assertEqual((r["runs"],r["distinct_response_fingerprints"],r["eligible_runs"]),(3,2,2))
        self.assertAlmostEqual(r["mean_targeted_match_rate"],2/3)
        self.assertEqual(r["minimum_targeted_match_rate"],0)
        self.assertIn("unverified",r["origin"])

    def test_reject_invalid_and_cross_suite_responses(self):
        bad=[json.dumps(advisory.reference_response()),"null","{}","\x00"," "*8193,'{"schema_version":1,"schema_version":1}']
        for tweak in (lambda r:r.update(schema_version=True),lambda r:r.update(packet_id="bad"),
                      lambda r:r["answers"][0].update(choice="exec(code)"),
                      lambda r:r["answers"][0].update(note="extra"),
                      lambda r:r["answers"].__setitem__(1,deepcopy(r["answers"][0]))):
            response=c.reference();tweak(response);bad.append(json.dumps(response))
        for raw in bad:
            with self.subTest(raw=raw[:40]),self.assertRaises(ValueError):c.score(raw)

    def test_response_fingerprint_independent_of_array_order(self):
        r=c.reference();a=c.score(json.dumps(r))
        r["answers"].reverse();b=c.score(json.dumps(r))
        self.assertEqual(a,b)

    def test_provider_requires_explicit_consent_and_key(self):
        factory=Mock()
        with patch.dict("os.environ",{},clear=True):
            with self.assertRaisesRegex(ValueError,"consent"):
                c.provider_response("demo-model",consent=False,connection_factory=factory)
            with self.assertRaisesRegex(ValueError,"OPENAI_API_KEY"):
                c.provider_response("demo-model",consent=True,connection_factory=factory)
        factory.assert_not_called()

    def test_provider_fixed_tls_endpoint_and_bounded_payload_mock(self):
        conn=Mock();factory=Mock(return_value=conn);remote=conn.getresponse.return_value;remote.status=200
        remote.read.return_value=json.dumps({"status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":json.dumps(c.reference())}]}]}).encode()
        with patch.dict("os.environ",{"OPENAI_API_KEY":"test-secret"}):
            answer=c.provider_response("demo-model",consent=True,connection_factory=factory)
        self.assertEqual(answer,c.parse(json.dumps(c.reference())))
        args,kwargs=factory.call_args
        self.assertEqual(args,("api.openai.com",443));self.assertEqual(kwargs["timeout"],60)
        args,kwargs=conn.request.call_args
        self.assertEqual(args,("POST","/v1/responses"))
        body=json.loads(kwargs["body"])
        self.assertEqual(body,{"model":"demo-model","input":c.prompt(),"store":False,"max_output_tokens":4096})
        self.assertNotIn("test-secret",json.dumps(body))
        remote.read.assert_called_once_with(262145)
        conn.close.assert_called_once()

    def test_provider_errors_redirection_refusal_and_limits(self):
        for status,body in [(302,b"SECRET_EXTERNAL_BODY"),(429,b"SECRET_EXTERNAL_BODY"),
                            (200,b"x"*262145),(200,b'{"status":"incomplete"}'),
                            (200,b'{"status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"refusal","refusal":"SECRET_EXTERNAL_BODY"}]}]}')]:
            with self.subTest(status=status,body=body[:30]):
                conn=Mock();factory=Mock(return_value=conn);remote=conn.getresponse.return_value
                remote.status=status;remote.read.return_value=body
                with patch.dict("os.environ",{"OPENAI_API_KEY":"test-secret"}):
                    with self.assertRaises(ValueError) as exc:
                        c.provider_response("demo-model",consent=True,connection_factory=factory)
                self.assertNotIn("SECRET_EXTERNAL_BODY",str(exc.exception))
                self.assertNotIn("test-secret",str(exc.exception))
                conn.request.assert_called_once()
                conn.close.assert_called_once()
