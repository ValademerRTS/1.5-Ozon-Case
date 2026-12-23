import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from v2_sage import FINAL_KEEP_BONUS, FINAL_WEIGHT, V2Reranker, active, variants


def example():
    return dict(decision="AUTO_FIX", corrected="много вишня", trace=[
        dict(decision="KEEP", input="много", output="много", candidates=[]),
        dict(decision="AUTO_FIX", input="аишни", output="вишня", delta=5., candidates=[
            dict(term="вишня", selected=True, source="symspell", score=-10.),
            dict(term="вишни", selected=False, source="symspell", score=-11.)])])


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.result = example()
        self.v2 = SimpleNamespace(run_pipeline=lambda q: self.result, T_AUTO=2.)
        self.model = Mock()
        self.checker = V2Reranker(self.v2, self.model)

    def test_scored_candidates_and_context(self):
        source, scores = variants(self.result, 2.)
        self.assertEqual(source, "много аишни")
        self.assertEqual(scores, {"много вишня": 3., "много вишни": 2., "много аишни": 0.})
        self.model.score.return_value = [-5., -.1, -6.]
        self.assertEqual(self.checker.correct(source), "много вишни")
        self.model.score.assert_called_once_with(source, list(scores))

    def test_can_veto(self):
        self.model.score.return_value = [-7., -7., -.1]
        self.assertEqual(self.checker.correct("много аишни"), "много аишни")

    def test_api_uses_calibrated_choice_and_keeps_cascade_trace(self):
        calibrated = V2Reranker(self.v2, self.model, FINAL_WEIGHT, FINAL_KEEP_BONUS)
        query = "много аишни"
        self.model.score.return_value = [-4., -4., 0.]
        self.assertEqual(self.checker.correct(query), query)
        result = calibrated.run_pipeline(query)
        self.assertEqual(result["corrected"], calibrated.correct(query))
        self.assertEqual(result["decision"], "AUTO_FIX")
        self.assertEqual(result["trace"], self.result["trace"])
        self.model.score.return_value = [-12., -12., 0.]
        result = calibrated.run_pipeline(query)
        self.assertEqual(result["decision"], "KEEP")
        self.assertEqual(result["corrected"], query)

    def test_no_model(self):
        self.assertEqual(V2Reranker(self.v2, None, keep_bonus=0).correct("много аишни"),
                         self.result["corrected"])

    def test_preserve_keep_and_suggest(self):
        for decision in ("KEEP", "SUGGEST"):
            self.result["decision"] = decision
            self.assertEqual(self.checker.correct("много аишни"), "много аишни")
        self.model.score.assert_not_called()
        self.assertEqual(active("сыр", dict(decision="KEEP", corrected="сырок"), True), "сырок")
        self.assertEqual(active("сыр", dict(decision="SUGGEST", corrected="сырок"), True), "сыр")

    def test_layout_and_viterbi_fixed(self):
        for tag in ("layout", "viterbi", "translit"):
            self.result["trace"][1]["candidates"][0]["source"] = tag
            self.assertEqual(self.checker.correct("много аишни"), self.result["corrected"])
        self.model.score.assert_not_called()
