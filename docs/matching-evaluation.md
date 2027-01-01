# Matching evaluation

`matching-v1` is a deterministic heuristic scorer. This document records the
labelled evaluation set I use to check its ranking and eligibility behaviour,
how the metrics are defined, and the results for the current version. It is a
small regression set, not a benchmark or a claim about real-world accuracy.

## Dataset

The dataset is `backend/evaluation/matching_dataset.json` (version `1.0`,
created 2027-01-01).

- Two synthetic candidate profiles: an entry-level ML candidate in Bengaluru
  (`entry_ml_india`) and a mid-level data engineer in Berlin
  (`mid_data_remote_eu`).
- Twenty job listings per profile, ten labelled `relevant` and ten labelled
  `not_relevant`, for forty labelled job/profile pairs in total.
- Each case also has an independent `eligibility_label` of `eligible`,
  `needs_review`, or `ineligible` and a short `label_note`.
- Listings are written from common AI/data role patterns. They are not copied
  from real postings or real candidate data, and no live job board data is
  required to run the evaluation.

Labels were assigned before running the matcher, using the guide stored in the
JSON file:

- `relevant`: the candidate has confirmed, source-backed evidence for the core
  requirements and the level and location are workable.
- `not_relevant`: a core requirement is missing, the level or location blocks
  suitability, or the role is non-engineering despite incidental skill
  keywords in the description.
- Eligibility labels follow the documented hard constraints: confirmed closed
  listing, entry-level candidate against a senior/lead role, stated years
  requirement beyond dated experience plus two years, remote country
  restriction, onsite/hybrid relocation review, and work-authorization review.

## Metric definitions

- **Ranking**: for each profile, all cases are scored with `match_job` and
  sorted by `overall_score` descending. Equal scores are ordered by case id so
  the report is reproducible.
- **Precision@5 / Precision@10**: number of `relevant` cases in the top 5 or
  top 10, divided by the number of cases in that slice (the dataset gives each
  profile 20 cases, so the denominator is 5 or 10). The macro figures average
  the two profile values.
- **False-positive rate**: a false positive is a `not_relevant` case with
  `overall_score >= 70`, the same threshold the matcher uses for its "Strong
  match" recommendation. FPR is false positives divided by all `not_relevant`
  cases in that profile.
- **Eligibility accuracy**: fraction of all forty cases where the matcher's
  predicted eligibility status equals the hand-assigned label. The report also
  includes the confusion matrix and the number of `ineligible` cases that were
  not predicted as `ineligible`.

## Reproducing the report

From the repository root:

```powershell
$env:PYTHONPATH = 'backend'
.venv\Scripts\python.exe -m app.evaluation.matching_eval
```

The command prints the full JSON report, including per-profile ranked cases.
`backend/tests/test_matching_evaluation.py` runs the same evaluator and pins
the current metrics so a change to taxonomy, extraction, weights, or
eligibility rules shows up as a test failure.

## Results for `matching-v1`

Dataset version `1.0`, strong-match threshold `70.0`:

| Profile | Cases | Relevant | P@5 | P@10 | False positives | FPR | Eligibility accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `entry_ml_india` | 20 | 10 | 0.80 | 0.70 | 7 / 10 negatives | 0.70 | 1.00 |
| `mid_data_remote_eu` | 20 | 10 | 1.00 | 0.70 | 7 / 10 negatives | 0.70 | 1.00 |
| Macro / overall | 40 | 20 | 0.90 | 0.70 | 14 / 20 negatives | 0.70 | 1.00 |

Eligibility confusion matrix (rows are labelled, columns are predicted):

| Labelled \ Predicted | eligible | needs_review | ineligible |
| --- | ---: | ---: | ---: |
| eligible | 31 | 0 | 0 |
| needs_review | 0 | 3 | 0 |
| ineligible | 0 | 0 | 6 |

All six labelled `ineligible` cases were caught (`ineligible_missed: 0`).

### What the results show

The ranking separates clear skill matches from clear skill gaps, and the hard
eligibility rules match all forty labels in this set. The high false-positive
rate is the important finding: seven of ten negatives per profile score at or
above 70. The false positives come from two visible patterns:

1. **Unknown skills are ignored.** Requirements such as Java, Spring Boot,
   Kotlin, React, TypeScript, C, and C++ are not in the curated taxonomy, so a
   listing that also mentions one known skill (for example SQL or Python) can
   look almost fully covered. `a-n3` (Java backend role) and `b-n3` (Java
   backend role) both rank near the top for that reason.
2. **Incidental keywords in non-engineering roles.** Program-manager and
   security roles that mention Python, SQL, Linux, or AWS are scored on those
   words alone; the matcher has no extracted requirement for the rest of the
   role. `a-n7`, `b-n5`, and `b-n10` show this.

The eligibility labels in this dataset cover clean hard-constraint cases, so
1.00 accuracy should be read as "the rules behave as documented on these
cases", not as confidence on messy real postings. The dataset is intentionally
small and synthetic; it is a starting point for calibration and regression
tracking. Any future revision to the taxonomy, extraction, or weights should
be re-run against it and the table above updated with the new numbers.
