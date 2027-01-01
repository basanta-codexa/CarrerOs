"""Evaluation dataset and regression cases for extraction + matching.

The labelled dataset lives in ``backend/evaluation/matching_dataset.json``
and is documented in ``docs/matching-evaluation.md``. These synthetic cases
are small and hand-curated: if a taxonomy, extraction, or scoring change
alters these outcomes, the failure is the signal to review the metric change
and update the documentation before shipping.
"""

from app.domain.candidate import (
    CandidateProfile,
    Project,
    Skill,
    VerificationStatus,
)
from app.domain.eligibility import EligibilityStatus
from app.domain.jobs import JobListing, JobLocation, WorkMode
from app.domain.matching import match_job
from app.domain.requirements import RequirementType, extract_requirements
from app.evaluation.matching_eval import (
    EvaluationReport,
    evaluate_dataset,
    load_dataset,
)

CONFIRMED = VerificationStatus.CANDIDATE_CONFIRMED


def _candidate() -> CandidateProfile:
    return CandidateProfile(
        full_name="Basanta",
        location="India",
        experience_level="fresher",
        skills=[
            Skill(canonical_name="Python", verification_status=CONFIRMED),
            Skill(canonical_name="Docker", verification_status=CONFIRMED),
        ],
        projects=[
            Project(
                name="Image classifier",
                technologies=["PyTorch"],
                verification_status=CONFIRMED,
            )
        ],
    )


def _job(title: str, description: str, url_id: int) -> JobListing:
    return JobListing(
        source="eval",
        company="Example Co",
        title=title,
        description=description,
        canonical_url=f"https://example.com/eval/{url_id}",
        location=JobLocation(country="India", work_mode=WorkMode.HYBRID),
    )


JOBS = {
    "perfect": _job(
        "Junior ML Engineer",
        "Requirements: Python, PyTorch. Preferred: Docker.",
        1,
    ),
    "partial": _job(
        "Junior ML Engineer",
        "Requirements: Python, TensorFlow, Kubernetes. Preferred: AWS.",
        2,
    ),
    "mismatch": _job(
        "Senior Data Engineer",
        "Requirements: Spark, Kafka, SQL. Preferred: Airflow-not-a-skill.",
        3,
    ),
}


def test_extraction_expected_sets() -> None:
    perfect = extract_requirements(JOBS["perfect"])
    required = {
        req.name
        for req in perfect.requirements
        if req.requirement_type == RequirementType.REQUIRED
    }
    preferred = {
        req.name
        for req in perfect.requirements
        if req.requirement_type == RequirementType.PREFERRED
    }

    assert required == {"python", "pytorch"}
    assert preferred == {"docker"}


def test_ranking_order_perfect_above_partial_above_mismatch() -> None:
    profile = _candidate()
    scores = {key: match_job(profile, job).overall_score for key, job in JOBS.items()}

    assert scores["perfect"] > scores["partial"] > scores["mismatch"]


def test_senior_mismatch_job_is_ineligible_for_fresher() -> None:
    result = match_job(_candidate(), JOBS["mismatch"])

    assert result.eligibility.status == EligibilityStatus.INELIGIBLE
    assert result.explanation.startswith("Recommendation: Not eligible")


def test_scores_reproducible_for_same_inputs() -> None:
    profile = _candidate()

    first = match_job(profile, JOBS["partial"])
    second = match_job(profile, JOBS["partial"])

    assert first == second
    assert first.scoring_version == "matching-v2"


def _report() -> EvaluationReport:
    return evaluate_dataset(load_dataset())


def test_labelled_dataset_is_complete_and_balanced() -> None:
    dataset = load_dataset()
    profile_ids = {profile.id for profile in dataset.profiles}
    assert len(profile_ids) >= 2
    assert len(dataset.cases) == 40
    assert len({case.id for case in dataset.cases}) == len(dataset.cases)
    for profile_id in profile_ids:
        cases = [case for case in dataset.cases if case.profile_id == profile_id]
        assert len(cases) == 20
        assert sum(1 for case in cases if case.relevance_label == "relevant") == 10
        assert sum(1 for case in cases if case.relevance_label == "not_relevant") == 10
        assert all(case.label_note for case in cases)


def test_evaluation_report_is_reproducible() -> None:
    assert _report() == _report()


def test_pinned_matching_v2_metrics() -> None:
    report = _report()
    by_profile = {profile.profile_id: profile for profile in report.profiles}

    assert report.dataset_version == "1.0"
    assert report.scoring_version == "matching-v2"
    assert report.macro_precision_at_5 == 1.0
    assert report.macro_precision_at_10 == 1.0

    entry = by_profile["entry_ml_india"]
    assert entry.precision_at_5 == 1.0
    assert entry.precision_at_10 == 1.0
    assert entry.false_positive_count == 0
    assert entry.false_positive_rate == 0.0
    assert entry.eligibility_accuracy == 1.0
    assert all(
        row.overall_score <= 40.0
        for row in entry.ranked_cases
        if row.eligibility_label == "ineligible"
    )

    mid = by_profile["mid_data_remote_eu"]
    assert mid.precision_at_5 == 1.0
    assert mid.precision_at_10 == 1.0
    assert mid.false_positive_count == 1
    assert mid.false_positive_rate == 0.1
    assert mid.eligibility_accuracy == 1.0
    strong_negatives = [
        row.case_id
        for row in mid.ranked_cases
        if row.relevance_label == "not_relevant" and row.overall_score >= 70.0
    ]
    assert strong_negatives == ["b-n7"]
    assert all(
        row.overall_score <= 40.0
        for row in mid.ranked_cases
        if row.eligibility_label == "ineligible"
    )

    assert report.eligibility.correct == 40
    assert report.eligibility.total == 40
    assert report.eligibility.accuracy == 1.0
    assert report.eligibility.ineligible_total == 6
    assert report.eligibility.ineligible_missed == 0
    assert report.eligibility.confusion["ineligible"]["ineligible"] == 6
    assert report.eligibility.confusion["needs_review"]["needs_review"] == 3
