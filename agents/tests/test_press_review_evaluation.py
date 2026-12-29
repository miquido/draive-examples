from collections.abc import Sequence

import pytest
from draive.evaluation import EvaluatorResult, EvaluatorSuiteCaseResult, EvaluatorSuiteResult

from features.agents.evaluation.press_review_evaluator import report


def _check(evaluator: str, score: float, *, rated: bool = True) -> EvaluatorResult:
    label = {"predicted_score": score, "reference_lower": score, "reference_upper": score}
    return EvaluatorResult.of(
        evaluator,
        score=score if rated else 0.0,
        threshold="good",
        meta=label if rated else {"error": "timeout"},
    )


def _result(*extra: EvaluatorResult) -> EvaluatorSuiteResult:
    def case(score: float) -> Sequence[EvaluatorResult]:
        return (
            *(
                _check(metric, score)
                for metric in ("truthfulness", "groundedness", "coverage", "relevance")
            ),
            _check("hallucination", score),
            EvaluatorResult.of(
                "evaluation_time", score=1.0, threshold="good", meta={"elapsed_seconds": 1.0}
            ),
        )

    return EvaluatorSuiteResult(
        suite="press_review",
        results=(
            EvaluatorSuiteCaseResult(case_identifier="good", results=case(0.9)),
            EvaluatorSuiteCaseResult(case_identifier="made-up", results=case(0.1)),
            EvaluatorSuiteCaseResult(case_identifier="extra", results=extra),
        ),
    )


@pytest.mark.parametrize("rated", (True, False))
def test_gate_does_not_pass_without_a_rating_of_each_judge(rated: bool) -> None:
    passed, text = report(_result(_check("relevance", 0.9, rated=rated)))

    assert passed is rated
    assert ("extra: relevance" in text) is not rated
