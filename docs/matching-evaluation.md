# Matching evaluation

The matcher is a deterministic heuristic scorer, currently at
`matching-v2` (methodology and rule rationale: `docs/matching-methodology.md`).
This document records the labelled evaluation set I use to check its ranking
and eligibility behaviour, how the metrics are defined, and the results for
the current version alongside the `matching-v1` baseline. It is a small
regression set, not a benchmark or a claim about real-world accuracy.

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

## Results for `matching-v2`

Dataset version `1.0`, strong-match threshold `70.0`:

| Profile | Cases | Relevant | P@5 | P@10 | False positives | FPR | Eligibility accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `entry_ml_india` | 20 | 10 | 1.00 | 1.00 | 0 / 10 negatives | 0.00 | 1.00 |
| `mid_data_remote_eu` | 20 | 10 | 1.00 | 1.00 | 1 / 10 negatives | 0.10 | 1.00 |
| Macro / overall | 40 | 20 | 1.00 | 1.00 | 1 / 20 negatives | 0.05 | 1.00 |

Eligibility confusion matrix is unchanged from the baseline (rows are
labelled, columns are predicted):

| Labelled \ Predicted | eligible | needs_review | ineligible |
| --- | ---: | ---: | ---: |
| eligible | 31 | 0 | 0 |
| needs_review | 0 | 3 | 0 |
| ineligible | 0 | 0 | 6 |

All six labelled `ineligible` cases were caught (`ineligible_missed: 0`). Every
ineligible case now has an overall score at or below the 40.0 cap.

The dataset's listings all contain at least one recognized requirement, so its
scores are unchanged by the confirmed-evidence gate that caps listings with no
confirmed requirement match at 40.0. That gate fixes a sparse-listing bug where
a listing with no recognized requirements scored 85.0 and read as a strong
match from `location_fit` alone; it is covered by unit tests in
`backend/tests/test_matching.py`.

The one remaining false positive is `b-n7`, Staff Data Engineer for the
mid-level Berlin profile. It matches all four listed required skills and is
eligible under the hard rules (the seniority block only applies to entry-level
profiles), so it still scores 76.1. With the revised weights it now ranks 11th,
behind all ten relevant cases, instead of ranking as a top match. This is a
known limit: level mismatch above entry level is expressed through the
`seniority_fit` component rather than a hard block, and full skill coverage can
still push an over-level role over the strong-match threshold.

### Baseline comparison (`matching-v1` → `matching-v2`)

The `matching-v1` baseline on the same labels and threshold:

| Profile | P@5 | P@10 | False positives | FPR | Eligibility accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| `entry_ml_india` | 0.80 | 0.70 | 7 / 10 negatives | 0.70 | 1.00 |
| `mid_data_remote_eu` | 1.00 | 0.70 | 7 / 10 negatives | 0.70 | 1.00 |
| Macro | 0.90 | 0.70 | 14 / 20 negatives | 0.70 | 1.00 |

### What changed and why

The `matching-v1` false positives came from two visible patterns:

1. **Unknown skills were ignored.** Requirements such as Java, Spring Boot,
   Kotlin, React, TypeScript, C, and C++ were not in the curated taxonomy, so a
   listing that also mentioned one known skill (for example SQL or Python)
   looked almost fully covered. `a-n3` and `b-n3` (Java backend roles) ranked
   near the top for that reason.
2. **Incidental keywords in non-engineering roles.** Program-manager and
   security roles that mentioned Python, SQL, Linux, or AWS were scored on
   those words alone. `a-n7`, `b-n5`, and `b-n10` showed this.

`matching-v2` was revised directly from these results (full rationale in
`docs/matching-methodology.md`):

- Expanded the taxonomy from 36 to 58 entries, adding common adjacent
  languages, frameworks, tools, cloud, and delivery skills so missing
  requirements show up as gaps.
- Removed unsafe aliases (`tf` for TensorFlow, `cv` for computer vision,
  MySQL/PostgreSQL as SQL, GitHub/GitLab as Git) and split the conflated
  entries into `postgresql`, `mysql`, `github`, and `gitlab`.
- Raised `seniority_fit` from 15 to 25 and lowered the two-level gap from 35
  to 20, so over-level roles no longer outrank exact-level matches on skills
  alone.
- Capped ineligible scores at 40.0 so a hard-constraint failure cannot show up
  as a strong match or outrank eligible roles.

A third baseline pattern drove the cap: ineligible roles (for example
`a-n8`, Research Scientist with 4+ years of experience, and `a-n9`, US-only
remote) kept high numeric scores from skill overlap even though their
recommendation was "Not eligible". They now cap at 40.0 and carry an explicit
score note in the explanation. The `b-n7` false positive remains and is
documented as a limitation rather than tuned away with a rule that would blur
real mid-level fits.

The eligibility labels in this dataset cover clean hard-constraint cases, so
1.00 accuracy should be read as "the rules behave as documented on these
cases", not as confidence on messy real postings. The dataset is intentionally
small and synthetic; it is a starting point for calibration and regression
tracking. Any future revision to the taxonomy, extraction, or weights should
be re-run against it and the tables above updated with the new numbers.
