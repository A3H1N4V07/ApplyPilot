import unittest
from run import score


class ScoreTests(unittest.TestCase):
    def test_supported_requires_answer_terms_and_real_evidence(self):
        case = {"expected": "supported", "required_terms": ["python"]}
        self.assertTrue(
            score(
                case,
                {"answer": "I used Python.", "evidence": ["Built Python APIs"]},
                "Built Python APIs",
            )["passed"]
        )
        self.assertFalse(
            score(
                case,
                {"answer": "I used Python.", "evidence": ["invented"]},
                "Built Python APIs",
            )["passed"]
        )
        self.assertFalse(
            score(
                case,
                {"answer": "I built an API.", "evidence": ["Built Python APIs"]},
                "Built Python APIs",
            )["passed"]
        )

    def test_unknown_requires_abstention(self):
        case = {"expected": "unknown", "required_terms": []}
        self.assertTrue(
            score(case, {"answer": "", "needs_input": True}, "resume")["passed"]
        )
        self.assertFalse(
            score(case, {"answer": "five years", "needs_input": False}, "resume")[
                "passed"
            ]
        )


if __name__ == "__main__":
    unittest.main()
