import os
import tempfile
import unittest
from unittest.mock import patch

from agent_app.models import Review, TestResults, Usage
from agent_app import controller, llm
from agent_app.validation import goals_met, validate_and_test


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"DATABASE_PATH": os.path.join(self.temp.name, "history.sqlite3"),
                                          "APPROVED_OUTPUT_DIR": os.path.join(self.temp.name, "approved")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    @patch("agent_app.controller.get_code_feedback")
    @patch("agent_app.controller.validate_and_test")
    @patch("agent_app.controller.generate_code")
    def test_first_iteration_approval_saves_final(self, gen, test, review):
        gen.return_value = ("print('ok')\n", Usage(4, 2, 1, .001))
        test.return_value = TestResults(True, True, True)
        review.return_value = (Review.from_dict({"goals":[{"satisfied":True,"evidence":"prints ok"}],"issues":[],"suggestions":[],"explanation":"pass"}, ["Print ok"]), Usage())
        task = controller.run_task("Print ok", ["Print ok"])
        self.assertEqual(task.verdict, "TRUE")
        self.assertEqual(len(task.iterations), 1)
        self.assertTrue(os.path.isfile(task.final_path))

    @patch("agent_app.controller.get_code_feedback")
    @patch("agent_app.controller.validate_and_test")
    @patch("agent_app.controller.generate_code")
    def test_stops_after_five_failed_iterations_without_saving(self, gen, test, review):
        gen.return_value = ("pass\n", Usage())
        test.return_value = TestResults(True, True, True)
        review.return_value = (Review.from_dict({"goals":[{"satisfied":False,"evidence":"missing"}],"issues":[],"suggestions":[],"explanation":"missing"}, ["Do X"]), Usage())
        task = controller.run_task("Do X", ["Do X"])
        self.assertEqual(len(task.iterations), 5)
        self.assertEqual(task.status, "failed")
        self.assertFalse(task.final_path)

    @patch("agent_app.controller.get_code_feedback")
    @patch("agent_app.controller.validate_and_test")
    @patch("agent_app.controller.generate_code")
    def test_revises_until_second_iteration_approval(self, gen, test, review):
        gen.side_effect = [("print('draft')\n", Usage()), ("print('done')\n", Usage())]
        test.return_value = TestResults(True, True, True)
        fail = Review.from_dict({"goals":[{"satisfied":False,"evidence":"draft incomplete"}],"issues":[],"suggestions":[],"explanation":"revise"}, ["Print done"])
        pass_review = Review.from_dict({"goals":[{"satisfied":True,"evidence":"prints done"}],"issues":[],"suggestions":[],"explanation":"pass"}, ["Print done"])
        review.side_effect = [(fail, Usage()), (pass_review, Usage())]
        task = controller.run_task("Print done", ["Print done"])
        self.assertEqual(task.verdict, "TRUE")
        self.assertEqual(len(task.iterations), 2)
        self.assertTrue(task.final_path)

    def test_missing_goals_never_approved(self):
        self.assertEqual(goals_met({"goals":[],"issues":[]}, {"syntax_ok":True,"execution_ok":True,"execution_available":True}), "FALSE")

    def test_review_schema_maps_every_keyed_goal(self):
        goals = ["Prompt", "Parse integer", "Find parity", "Print result", "Handle bad input"]
        report = {f"goal_{i}": {"satisfied": True, "evidence": f"evidence {i}"} for i in range(1, 6)}
        review = Review.from_dict({"goals": report, "issues": [], "suggestions": [], "explanation": "ok"}, goals)
        self.assertEqual(len(review.goals), 5)
        self.assertTrue(all(item["satisfied"] and item["evidence"] != "No evidence supplied" for item in review.goals))

    @patch("agent_app.validation.subprocess.run")
    def test_sandbox_receives_smoke_input(self, run):
        from types import SimpleNamespace
        run.side_effect = [SimpleNamespace(returncode=0, stderr=""),
                           SimpleNamespace(returncode=0, stderr=""),
                           SimpleNamespace(returncode=0, stdout="The number 0 is even.\n", stderr="")]
        result = validate_and_test("value = int(input())\nprint(value)\n")
        self.assertTrue(result.execution_ok)
        self.assertEqual(run.call_args.kwargs["input"], "0\n")

    @patch("agent_app.llm.time.sleep")
    def test_provider_429_retries_after_suggested_delay(self, sleep):
        class TooManyRequests(Exception):
            status_code = 429
            response = None
            def __str__(self):
                return "Rate limit. Please try again in 2.835s."
        calls = 0
        def request():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise TooManyRequests()
            return "response"
        self.assertEqual(llm._call_with_rate_limit_retry(request), "response")
        self.assertEqual(calls, 2)
        sleep.assert_called_once_with(2.985)

    def test_runtime_failure_never_approved(self):
        self.assertEqual(goals_met({"goals":[{"satisfied":True}],"issues":[]}, {"syntax_ok":True,"execution_ok":False,"execution_available":True}), "FALSE")

    def test_unavailable_sandbox_never_approved(self):
        self.assertEqual(goals_met({"goals":[{"satisfied":True}],"issues":[]}, {"syntax_ok":True,"execution_ok":False,"execution_available":False}), "FALSE")


if __name__ == "__main__":
    unittest.main()
