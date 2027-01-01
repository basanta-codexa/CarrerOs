"""Run the labelled matching evaluation dataset and report ranking metrics.

Run from the repository root with:

    python -m app.evaluation.matching_eval --app-dir backend

or from the backend directory with ``PYTHONPATH=backend``:

    python -m app.evaluation.matching_eval
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.candidate import CandidateProfile
from app.domain.jobs import JobListing
from app.domain.matching import SCORING_VERSION, match_job

DATASET_PATH = (
    Path(__file__).resolve().parents[2] / "evaluation" / "matching_dataset.json"
)
STRONG_MATCH_THRESHOLD = 70.0
PRECISION_KS = (5, 10)

EligibilityLabel = Literal["eligible", "needs_review", "ineligible"]
RelevanceLabel = Literal["relevant", "not_relevant"]
ELIGIBILITY_LABELS: tuple[EligibilityLabel, ...] = (
    "eligible",
    "needs_review",
    "ineligible",
)


class DatasetProfile(BaseModel):
    id: str
    profile: CandidateProfile


class DatasetCase(BaseModel):
    id: str
    profile_id: str
    relevance_label: RelevanceLabel
    eligibility_label: EligibilityLabel
    label_note: str = ""
    listing: JobListing


class EvaluationDataset(BaseModel):
    version: str
    created_at: str
    description: str
    labeling_guide: dict[str, str]
    profiles: list[DatasetProfile]
    cases: list[DatasetCase]


class RankedCase(BaseModel):
    rank: int
    case_id: str
    relevance_label: RelevanceLabel
    eligibility_label: EligibilityLabel
    predicted_eligibility: EligibilityLabel
    overall_score: float


class ProfileMetrics(BaseModel):
    profile_id: str
    case_count: int
    relevant_count: int
    not_relevant_count: int
    precision_at_5: float
    precision_at_10: float
    false_positive_count: int
    false_positive_rate: float
    eligibility_accuracy: float
    ranked_cases: list[RankedCase] = Field(default_factory=list)


class EligibilityMetrics(BaseModel):
    correct: int
    total: int
    accuracy: float
    ineligible_total: int
    ineligible_missed: int
    confusion: dict[str, dict[str, int]]


class EvaluationReport(BaseModel):
    dataset_version: str
    scoring_version: str
    strong_match_threshold: float
    macro_precision_at_5: float
    macro_precision_at_10: float
    profiles: list[ProfileMetrics]
    eligibility: EligibilityMetrics


def load_dataset(path: Path | None = None) -> EvaluationDataset:
    raw = json.loads((path or DATASET_PATH).read_text(encoding="utf-8"))
    return EvaluationDataset.model_validate(raw)


def evaluate_dataset(dataset: EvaluationDataset) -> EvaluationReport:
    profiles_by_id = {entry.id: entry.profile for entry in dataset.profiles}
    cases_by_profile: dict[str, list[DatasetCase]] = {
        entry.id: [] for entry in dataset.profiles
    }
    for case in dataset.cases:
        if case.profile_id not in profiles_by_id:
            raise ValueError(
                f"case {case.id!r} references unknown profile {case.profile_id!r}"
            )
        cases_by_profile[case.profile_id].append(case)

    profile_metrics: list[ProfileMetrics] = []
    confusion: dict[str, dict[str, int]] = {
        actual: {predicted: 0 for predicted in ELIGIBILITY_LABELS}
        for actual in ELIGIBILITY_LABELS
    }
    correct = 0
    total = 0
    ineligible_total = 0
    ineligible_missed = 0

    for profile_id, profile in profiles_by_id.items():
        cases = cases_by_profile[profile_id]
        if not cases:
            continue
        scored: list[tuple[DatasetCase, float, EligibilityLabel]] = []
        profile_correct = 0
        for case in cases:
            result = match_job(profile, case.listing)
            predicted = result.eligibility.status.value
            scored.append((case, result.overall_score, predicted))
            total += 1
            confusion[case.eligibility_label][predicted] += 1
            if predicted == case.eligibility_label:
                correct += 1
                profile_correct += 1
            if case.eligibility_label == "ineligible":
                ineligible_total += 1
                if predicted != "ineligible":
                    ineligible_missed += 1

        # Highest score first; case id breaks ties so reports are reproducible.
        scored.sort(key=lambda item: (-item[1], item[0].id))
        ranked = [
            RankedCase(
                rank=index,
                case_id=case.id,
                relevance_label=case.relevance_label,
                eligibility_label=case.eligibility_label,
                predicted_eligibility=predicted,
                overall_score=score,
            )
            for index, (case, score, predicted) in enumerate(scored, start=1)
        ]
        precisions = {k: _precision_at_k(ranked, k) for k in PRECISION_KS}
        negatives = [row for row in ranked if row.relevance_label == "not_relevant"]
        false_positives = [
            row for row in negatives if row.overall_score >= STRONG_MATCH_THRESHOLD
        ]
        profile_metrics.append(
            ProfileMetrics(
                profile_id=profile_id,
                case_count=len(cases),
                relevant_count=sum(
                    1 for case in cases if case.relevance_label == "relevant"
                ),
                not_relevant_count=len(negatives),
                precision_at_5=round(precisions[5], 3),
                precision_at_10=round(precisions[10], 3),
                false_positive_count=len(false_positives),
                false_positive_rate=round(len(false_positives) / len(negatives), 3)
                if negatives
                else 0.0,
                eligibility_accuracy=round(profile_correct / len(cases), 3),
                ranked_cases=ranked,
            )
        )

    profile_count = len(profile_metrics)
    return EvaluationReport(
        dataset_version=dataset.version,
        scoring_version=SCORING_VERSION,
        strong_match_threshold=STRONG_MATCH_THRESHOLD,
        macro_precision_at_5=round(
            sum(item.precision_at_5 for item in profile_metrics) / profile_count, 3
        )
        if profile_count
        else 0.0,
        macro_precision_at_10=round(
            sum(item.precision_at_10 for item in profile_metrics) / profile_count, 3
        )
        if profile_count
        else 0.0,
        profiles=profile_metrics,
        eligibility=EligibilityMetrics(
            correct=correct,
            total=total,
            accuracy=round(correct / total, 3) if total else 0.0,
            ineligible_total=ineligible_total,
            ineligible_missed=ineligible_missed,
            confusion=confusion,
        ),
    )


def _precision_at_k(ranked: list[RankedCase], k: int) -> float:
    top = ranked[:k]
    if not top:
        return 0.0
    relevant = sum(1 for row in top if row.relevance_label == "relevant")
    return relevant / len(top)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    args = parser.parse_args(argv)
    report = evaluate_dataset(load_dataset(args.dataset))
    print(json.dumps(report.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
