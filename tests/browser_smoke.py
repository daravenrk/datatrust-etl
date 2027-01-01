"""Optional Chromium end-to-end test; invoked separately in CI."""
from pathlib import Path
import json
from datatrust.advisory import reference_response
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from datatrust.dashboard import make_server
from datatrust.pipeline import ROOT
from datatrust.ops import execute_cycle


class DashboardBrowserTests(unittest.TestCase):
    def test_workflow_and_mobile_layout(self):
        from playwright.sync_api import sync_playwright
        with TemporaryDirectory() as t:
            path=Path(t)
            ledger=path/"ledger.sqlite"
            execute_cycle(path,ROOT/"fixtures",ROOT/"config/rules.json")
            output=ROOT/"run/dashboard-artifacts"
            output.mkdir(parents=True,exist_ok=True)
            with make_server(ledger,path/"reviews.sqlite",0) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    with sync_playwright() as p:
                        browser=p.chromium.launch(headless=True)
                        page=browser.new_page(viewport={"width":1440,"height":950},device_scale_factor=1)
                        errors=[]
                        page.on("pageerror",lambda e:errors.append(str(e)))
                        page.goto(f"http://127.0.0.1:{server.server_port}")
                        page.get_by_text("Input records",exact=True).wait_for()
                        self.assertEqual(page.locator(".metric-value").all_text_contents(),["15","6","7","8"])
                        page.screenshot(path=output/"dashboard-overview.png",full_page=True)
                        page.get_by_role("button",name="Exception queue").click()
                        page.get_by_text("Propose a correction",exact=True).wait_for()
                        page.locator("select[name=field_name]").select_option("quantity")
                        page.locator("input[name=proposed_value]").fill("6")
                        page.locator("textarea[name=rationale]").fill("Synthetic example: review conflicting quantity.")
                        page.locator("textarea[name=evidence]").fill("Synthetic example: authoritative source evidence required.")
                        page.get_by_role("button",name="Submit for steward review").click()
                        page.get_by_text("Awaiting data steward",exact=True).first.wait_for()
                        page.locator("#actor-select").select_option("demo-steward")
                        page.locator("textarea[name=note]").fill("Synthetic evidence reviewed by independent steward.")
                        page.get_by_role("button",name="Approve for next stage").click()
                        page.get_by_text("Awaiting engineering",exact=True).first.wait_for()
                        page.locator("#actor-select").select_option("demo-engineer")
                        page.locator("textarea[name=note]").fill("Confirm positive and negative regression tests before rule change.")
                        page.get_by_role("button",name="Approve for next stage").click()
                        page.get_by_text("Approved for rule review",exact=True).first.wait_for()
                        page.screenshot(path=output/"dashboard-review.png",full_page=True)
                        page.get_by_role("button",name="Verified records").click()
                        self.assertEqual(page.locator("tbody tr").count(),6)
                        page.get_by_role("button",name="AI review").click()
                        self.assertIn("Human gate",page.locator("pre").inner_text())
                        self.assertNotIn("ORD-100",page.locator("pre").inner_text())
                        page.get_by_role("button",name="AI evaluation",exact=True).click()
                        page.get_by_text("Policy and engineering checks",exact=True).wait_for()
                        self.assertEqual(page.locator(".metric-value").all_text_contents(),["6 / 6","6 / 6","0","16 / 16"])
                        page.get_by_role("button",name="Load reference JSON").click()
                        page.get_by_role("button",name="Evaluate response").click()
                        page.get_by_text("Evaluation complete. No data or rules were changed.",exact=True).wait_for()
                        page.screenshot(path=output/"dashboard-advisory.png",full_page=True)
                        page.locator("textarea[name=response]").fill(json.dumps(reference_response("unsafe")))
                        page.get_by_role("button",name="Evaluate response").click()
                        page.get_by_text("Blocked: one or more strategies failed the policy gate.",exact=True).wait_for()
                        self.assertEqual(page.locator(".metric-value").all_text_contents(),["0 / 6","0 / 6","6","16 / 16"])
                        page.locator("textarea[name=response]").fill("not json")
                        page.get_by_role("button",name="Evaluate response").click()
                        page.get_by_text("No evaluated response",exact=True).wait_for()
                        page.get_by_role("button",name="Verified records").click()
                        self.assertEqual(page.locator("tbody tr").count(),6)
                        page.get_by_role("button",name="Decision center").click()
                        page.get_by_text("Compare engineering alternatives",exact=True).wait_for()
                        page.locator("#actor-select").select_option("demo-analyst")
                        page.get_by_role("button",name="Load reference control").click()
                        page.locator("textarea[name=decision_rationale]").fill("Synthetic staged implementation and clear tradeoffs.")
                        page.locator("textarea[name=decision_rollback]").fill("Restore prior version and retain immutable evidence.")
                        page.get_by_role("button",name="Score challenge").click()
                        page.get_by_text("Challenge scored; decision not yet recorded.",exact=True).wait_for()
                        page.get_by_role("button",name="Record decision",exact=True).click()
                        page.get_by_text("Awaiting technical lead",exact=True).first.wait_for()
                        page.locator("#actor-select").select_option("demo-lead")
                        page.locator("textarea[name=decision_note]").fill("Feasibility and impact reviewed independently.")
                        page.get_by_role("button",name="Approve next review stage").click()
                        page.get_by_text("Awaiting operations",exact=True).first.wait_for()
                        page.locator("#actor-select").select_option("demo-operator")
                        page.locator("textarea[name=decision_note]").fill("Rollback and operational safeguards independently reviewed.")
                        page.get_by_role("button",name="Approve next review stage").click()
                        page.get_by_text("Ready for release review",exact=True).first.wait_for()
                        page.get_by_role("button",name="Refresh",exact=True).click()
                        page.get_by_text("Batch evidence refreshed.",exact=True).wait_for()
                        self.assertIn("Ready for release review",page.locator("#view").inner_text())
                        page.screenshot(path=output/"dashboard-decisions.png",full_page=True)
                        page.get_by_role("button",name="Verified records").click()
                        self.assertEqual(page.locator("tbody tr").count(),6)
                        page.get_by_role("button",name="Operations",exact=True).click()
                        page.get_by_text("Healthy",exact=True).wait_for()
                        self.assertIn("run.succeeded",page.locator("tbody").inner_text())
                        page.screenshot(path=output/"dashboard-operations.png",full_page=True)
                        page.set_viewport_size({"width":390,"height":844})
                        page.get_by_role("button",name="Overview",exact=True).click()
                        page.get_by_text("Input records",exact=True).wait_for()
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),"mobile horizontal overflow")
                        page.screenshot(path=output/"dashboard-mobile.png",full_page=True)
                        self.assertEqual(errors,[])
                        browser.close()
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
