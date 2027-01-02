# Matching methodology

This document explains every rule and weight behind the job matcher
(`backend/app/domain/matching.py`, `requirements.py`, `eligibility.py`,
`skills.py`, and `evidence.py`) at scoring version `matching-v2`. It is a
written record of the heuristics so a future change can be argued against the
current reasoning and measured against the evaluation set described in
`docs/matching-evaluation.md`.

## What the score means

The overall score is a **heuristic fit score from 0 to 100**, built from
requirements extracted from a job description, the evidence in the candidate's
reviewed profile, and hard eligibility checks. It is **not a probability of
being hired**, not an estimate of interview conversion, and not a prediction
of an employer's decision. A 98 means "this listing matches the profile's
stated evidence very closely under these rules"; it does not mean "98% chance
of getting this job". The UI and API expose the component scores and the
explanation so the number can be traced back to evidence instead of being
read as a forecast.

Recommendation bands in the explanation:

- **70.0 and above: "Strong match"** - most required signals are supported by
  confirmed evidence, the level and location fit, and no hard eligibility rule
  fails.
- **45.0 to 69.9: "Review"** - some strong signals, but gaps, unconfirmed
  evidence, or softer issues need a human look.
- **Below 45.0: "Weak match"** - few supported requirements or a large gap.
- **Ineligible: "Not eligible"** - a hard constraint failed. The recommendation
  line says so regardless of the numeric score, and the score is capped as
  described below.

The thresholds are product defaults chosen for triage, not statistically
calibrated probabilities.

## Pipeline order

1. **Extract requirements** from the title and description
   (`extract_requirements`). Only phrases from the curated taxonomy are
   recognized; the extractor is deterministic and rule-based.
2. **Evaluate hard eligibility first** (`evaluate_eligibility`). Eligibility
   produces `eligible`, `needs_review`, or `ineligible` with explicit issues.
   It is evaluated before scoring so a high skill overlap cannot hide a
   blocking constraint.
3. **Build the evidence index** from the current candidate profile
   (`build_evidence_index`). Each skill reference keeps its verification
   status and its source (skill, project, experience, education, or evidence
   record).
4. **Score applicable components and take their weighted average.** Components
   with no underlying data are omitted and the remaining weights renormalize,
   so a listing that only states required skills is not penalized for missing
   location or seniority fields.
5. **Cap ineligible results at 40.0**, then render the explanation.

## Requirement extraction rules

- **Segments.** Text is split at preferred markers (`preferred`, `nice to
  have`, `bonus`, `good to have`, `a plus`, `plus points`) and required markers
  (`requirements`, `qualifications`, `must have`, `what you'll bring`,
  `what you bring`, `you have`, `skills required`). Text before a preferred
  marker is treated as required unless a required marker appears later in that
  head. Text without markers is treated as required.
- **Phrase matching.** Every canonical name and alias is matched with word
  boundaries (`(?<![a-z0-9])...(?![a-z0-9])`) in lowercase text, so `java`
  does not match inside `javascript`, and `go`-like short fragments cannot
  match inside other words. Whitespace inside a phrase is flexible.
- **Deduplication.** A skill named in both segments is kept only as required.
- **Alternatives.** When a sentence contains `" or "` between two recognized
  skills (for example "PyTorch or TensorFlow"), they are placed in the same
  alternative group. An alternative group counts as one requirement unit and
  is satisfied by either member; it never requires both. A skill mentioned in
  both a required and an alternative context keeps its required entry.
- **Years of experience.** Patterns cover `5+ years`, `minimum of 5 years`,
  `2-4 years`, and `5 years of experience` phrasing. The largest plausible
  minimum (1-30) wins; a range starting at 0 states no minimum. Phrases
  prefixed by "combined" or preceded by a range dash are ignored.
- **Seniority.** Title markers win first (`lead/principal/staff/architect/
  head of/director`, `senior/sr`, `junior/jr/associate`, `entry level/fresher/
  graduate/intern/trainee`). If the title has no marker, a stated minimum of
  10+ years maps to lead and 5+ years to senior. Only role-intent phrases
  ("senior level", "team lead", "5+ years", "new grad", etc.) are trusted from
  the description; bare words like "senior engineers" usually describe
  teammates. If nothing is explicit, the listing's own `seniority` field is
  used, otherwise unknown. Unknown is preferred over a guess because a false
  senior signal would block an entry-level candidate.

These rules are deliberately conservative. The tradeoff is that a description
without required/preferred markers attributes every recognized skill as
required, and a non-standard phrasing (for example a requirement written
without any of the markers) may be missed. Missing a requirement lowers
coverage rather than inventing evidence.

## Hard eligibility rules

Hard rules come from `backend/app/domain/eligibility.py`. Any blocking issue
makes the status `ineligible`; a non-blocking issue makes it `needs_review`;
no issues is `eligible`.

- **Confirmed closed listing** (`listing_closed`, blocking): a listing whose
  status is `confirmed_closed` is not worth applying to regardless of fit.
- **Listing missing from its board sweep** (`listing_possibly_closed`, review):
  a listing that disappeared from a job board's open-listing sweep is marked
  `possibly_closed` and hidden from the default job list, but matching asks the
  candidate to confirm it is still open instead of blocking it outright. Job
  boards can drop or paginate postings briefly, so disappearance is a review
  flag rather than proof of closure. If the posting reappears in a later sweep,
  discovery reactivates it.
- **Entry-level candidate vs senior/lead role** (`seniority_mismatch`,
  blocking): an entry-level, junior, student, graduate, or intern profile
  against a `senior` or `lead` job is blocked. This is asymmetric on purpose:
  a mid-level candidate against a staff role is a scoring concern, not a hard
  block, because career-level assumptions are less reliable above entry level.
- **Unknown candidate level vs senior role** (`seniority_unknown`, review):
  prompts the candidate to confirm their level instead of silently blocking.
- **Stated years above dated experience** (`experience_requirement`): only
  checked when the requirement is at least 3 years and no blocking seniority
  issue already fired. Total experience is the union of dated roles through
  today: ongoing roles (no end date) count up to the current date, overlapping
  ranges are merged and counted once, and entries without a start date are
  ignored. With dated experience, the role is blocked when the requirement
  exceeds that total plus a two-year tolerance; without dated experience,
  entry-level profiles are blocked and unknown profiles are sent to review.
  The two-year tolerance absorbs rounded or year-only dates, and the 3-year
  floor avoids blocking junior roles on a small gap.
- **Remote country restriction** (`country_not_eligible` blocking,
  `eligible_countries_unknown` review): a remote listing that names eligible
  countries must include the candidate's stated location; an unset location
  asks for review. Job source adapters keep the raw country and restriction
  values they receive (for example Lever's `country` and `workplaceType`,
  Ashby's address and secondary locations, SmartRecruiters' location country,
  and schema.org `applicantLocationRequirements`). When a remote listing has no
  explicit eligible-country list but does have a structured country, that
  country is used as the restriction. Country matching understands ISO codes
  and common aliases (for example `IN` and `India`, `GB` and `UK`). Region
  labels such as `EMEA` or `APAC`, and unrecognized restriction tokens, produce
  `location_restriction_unknown` for review rather than a hard block.
- **Onsite/hybrid relocation** (`relocation_unknown`, review): when the
  listing has a country/city that does not appear in the candidate's stated
  location, the candidate is asked to confirm relocation or a remote
  exception. When a posting lists several locations or countries, matching any
  of them counts as a fit. It is not a hard block because relocation may be
  acceptable.
- **Work authorization flag** (`work_authorization_unknown`, review): a
  listing that mentions work authorization requirements asks the candidate to
  confirm eligibility; the app cannot verify legal status.
- **No sponsorship** (`sponsorship_unavailable`, review): when a listing
  explicitly says visa sponsorship is unavailable, the candidate is asked to
  confirm they can work without sponsorship. Generic mentions of mentorship or
  sponsorship programs and travel visas are ignored.
- **Time zone or region restriction** (`timezone_restriction`, review): a
  location string or description that restricts applicants to a time zone or
  broad region is kept as metadata and sent to review instead of being treated
  as unrestricted or as a hard country block.

Eligibility is not a legal determination. It is a set of conservative flags
for human review.

## Evidence weights

Each reference in the evidence index carries its verification status. The
matcher uses the **best weight available for a skill** and the status weights
below:

| Verification status | Weight | Rationale |
| --- | ---: | --- |
| `candidate_confirmed` | 1.0 | The candidate explicitly reviewed and confirmed the claim. |
| `candidate_corrected` | 1.0 | The candidate reviewed it and corrected it; the corrected value is the candidate's own statement. |
| `source_verified` | 1.0 | Confirmed against the original source document. |
| `extracted_unreviewed` | 0.5 | Machine extraction may be wrong. It counts as half evidence and appears as "unconfirmed" rather than "strong", so an unreviewed claim can nudge a score but cannot by itself establish strong alignment. |
| `rejected` | 0.0 | The candidate rejected the claim; it is treated as absent evidence. |

A requirement is reported as a **strong match** only when its best evidence
weight is 1.0, as **uncertain** when the best weight is above 0 but below 1.0,
and as **missing** otherwise. For an alternative group, a requirement is not
listed as missing if another member of the group has any evidence.

## Components and weights (`matching-v2`)

```text
required_skill_coverage  35
project_evidence         20
seniority_fit            25
preferred_skill_coverage 10
location_fit             10
```

Weights are relative, not fixed percentages of the final score: a component
is included only when it has a defined value for that listing and profile, and
the average is divided by the included weights. If no component has data, the
score is 0.

- **`required_skill_coverage` (35).** The core question: does the candidate
  have evidence for the must-have requirements? Each requirement unit
  (a single skill or an alternative group) gets its best evidence weight;
  coverage is the average across units. The largest weight is reserved for
  required skills because they are the clearest signal of whether a listing
  is the right kind of role. It is a weighted average of 0/0.5/1 values, so
  unreviewed evidence and rejected evidence have a visible but bounded effect.
- **`project_evidence` (20).** Same units, but only references whose source is
  a project count. Skills listed on a profile show interest or familiarity;
  project use shows applied evidence. Keeping this separate from coverage
  prevents a profile that merely lists every keyword from scoring as though
  it had built something with them. Experience, education, and evidence
  records still contribute to coverage; this component specifically rewards
  project-backed proof. If there are no required units, it is omitted.
- **`seniority_fit` (25).** Exact level match is 100; a candidate with unknown
  level is 50; a one-level gap is 70; a two-level gap is 20; a gap of three or
  more levels is 0. The job level comes from extracted seniority first, then
  the listing field. This weight was raised from 15 in `matching-v1` and the
  two-level value lowered from 35 to 20 because the evaluation showed an
  over-level staff role (`b-n7`, a mid-level candidate against Staff Data
  Engineer) still scoring as a strong match despite matching skills. A
  seniority mismatch is a real suitability problem, so it should move the
  score more than location or a preferred skill. The asymmetric hard block for
  entry-level candidates remains in eligibility; this component expresses
  softer level gaps for everyone else.
- **`preferred_skill_coverage` (10).** Nice-to-have skills should break ties
  or help rank otherwise similar roles, but must not outweigh core coverage.
  It uses the same requirement-unit logic as required coverage, including
  alternative groups.
- **`location_fit` (10).** 0 when the remote listing excludes the candidate's
  country; 40 when relocation is unknown for onsite/hybrid work; 50 when a
  remote country restriction is present but the candidate's location is not
  set, or when a region/time-zone restriction needs review; omitted when the
  listing has no location signal at all; 85 in the ordinary case. The ordinary
  case is 85 rather than 100 because work mode
  and office expectations are often incomplete, so a perfect location score
  would overstate certainty. Location is a context signal, not evidence that
  the candidate fits the work; see the confirmed-evidence gate below.

### Confirmed-evidence gate

A listing can only be a **Strong match** when at least one extracted
requirement has confirmed, corrected, or source-verified evidence
(`strong_matches` is non-empty). When no requirement has strong evidence, the
overall score is capped at **40.0** (Weak match), and the explanation says why.
This prevents a sparse listing with no recognized requirements from becoming a
strong match on `location_fit` alone (which would otherwise renormalize to 85),
and also stops unreviewed-only evidence plus context signals from crossing the
strong threshold. Component scores remain visible so the location or seniority
fit is still inspectable.

### Ineligible score cap

When eligibility is `ineligible`, the overall score is capped at **40.0**
(even if the raw component average is higher). 40 sits below the 45 "Review"
band, so an ineligible listing cannot be presented as a strong or even
review-band match while its component scores remain visible for inspection.
The explanation adds a line stating that the score was capped because hard
eligibility requirements failed. This was added in `matching-v2` after the
evaluation showed skill-heavy ineligible listings outranking relevant ones.

## Taxonomy policy

The skill taxonomy lives in `backend/app/domain/skills.py`. Equivalence is
conservative and exact after normalization: a candidate skill matches a
requirement only when both map to the same canonical name. Related but
different skills never substitute for each other.

Rules used when adding or editing an entry:

1. **Aliases must be the same skill, not a sibling.** Allowed: spelling,
   spacing, hyphenation, capitalization, imports, and widely used acronyms
   where the expansion is unambiguous (`sklearn` for scikit-learn, `k8s` for
   Kubernetes, `pyspark` for the Spark Python API).
2. **No short token that collides with ordinary English or other concepts.**
   `tf` is excluded from TensorFlow because it collides with TF-IDF and term
   frequency; `cv` and `computer-vision` are excluded from computer vision
   because CV commonly means curriculum vitae; bare `spring` is excluded
   because it is ambiguous; `js` is excluded to avoid file-name and fragment
   matches.
3. **Different tools stay separate.** Generic SQL, MySQL, and PostgreSQL are
   separate entries; Git, GitHub, and GitLab are separate entries. Knowing
   GitHub is not accepted as proof of Git, and knowing SQL is not accepted as
   proof of PostgreSQL unless the profile explicitly says so.
4. **Every entry records its own rationale** in the `rationale` field, and
   `backend/tests/test_skill_taxonomy.py` asserts that every entry has a
   non-empty rationale.
5. **Coverage includes adjacent roles so gaps are visible.** The taxonomy is
   not limited to ML/data skills: Java, Spring Boot, JavaScript, TypeScript,
   React, Kotlin, Swift, Objective-C, C++, C#, Rust, Xcode, Terraform,
   Ansible, security, and product/delivery skills are tracked so a Java
   backend or mobile role is scored as having gaps instead of being treated as
   a near-perfect match on one shared keyword. In `matching-v1` these
   requirements were ignored as unknown, which contributed to the false
   positives in the evaluation set.

The full current list (58 entries) is below. It is generated from the same
data the matcher uses; the rationale column mirrors each entry's `rationale`.

| Canonical | Aliases | Category | Rationale |
| --- | --- | --- | --- |
| `python` | `python programming` | programming_language | Python language name; the alias is the spelled-out form of the same skill. |
| `pytorch` | `torch` | framework | PyTorch framework; 'torch' is its common import and short name. |
| `tensorflow` | `tensor flow` | framework | TensorFlow framework; the spaced form is a spelling variant. The short 'tf' is excluded because it collides with TF-IDF and term frequency. |
| `scikit-learn` | `sklearn`, `scikit learn` | ml_library | scikit-learn library; sklearn is its package name and the spaced form is a spelling variant. |
| `numpy` | - | data_library | NumPy library name only; no aliases beyond case and whitespace cleaning. |
| `pandas` | - | data_library | pandas library name only; no aliases beyond case and whitespace cleaning. |
| `sql` | - | database | Generic SQL language only. MySQL and PostgreSQL are separate databases and are not treated as interchangeable with SQL without explicit evidence. |
| `postgresql` | `postgres` | database | PostgreSQL database; 'postgres' is its standard short name. Kept separate from generic SQL and MySQL. |
| `mysql` | - | database | MySQL database name only; not treated as equivalent to SQL or PostgreSQL. |
| `mongodb` | `mongo`, `mongo db` | database | MongoDB database; mongo is the common short name and 'mongo db' is a spelling variant. |
| `machine learning` | `ml`, `machine-learning` | concept | General machine-learning concept; 'ML' and the hyphenated spelling are the standard abbreviations. |
| `deep learning` | `dl`, `deep-learning` | concept | General deep-learning concept; DL and the hyphenated spelling are the standard abbreviations. |
| `natural language processing` | `nlp`, `natural-language-processing` | concept | NLP concept; NLP and the hyphenated spelling are standard variants. |
| `computer vision` | - | concept | Computer vision concept only. The acronym 'CV' is excluded because job descriptions also use CV to mean curriculum vitae. |
| `large language models` | `llm`, `llms`, `large language model` | concept | LLM concept; singular/plural and the standard acronym refer to the same skill. |
| `generative ai` | `genai`, `gen-ai`, `generative-ai` | concept | Generative AI concept; GenAI and hyphenated forms are standard spelling variants. |
| `retrieval augmented generation` | `rag`, `retrieval-augmented generation` | concept | RAG concept; the acronym and hyphenated form are standard variants. |
| `transformers` | `transformer models`, `transformer architecture` | concept | Transformer architecture/ecosystem; the longer phrases name the same architecture family. |
| `fine-tuning` | `fine tuning`, `finetuning` | concept | Fine-tuning concept; spacing and hyphenation are spelling variants. |
| `cnn` | `convolutional neural network`, `convolutional neural networks` | concept | CNN concept; singular/plural full names are the same architecture. |
| `rnn` | `recurrent neural network`, `recurrent neural networks` | concept | RNN concept; singular/plural full names are the same architecture. |
| `statistics` | `statistical analysis` | concept | Statistics discipline; statistical analysis names applying the same skill. |
| `data analysis` | `data analytics` | concept | Data analysis practice; data analytics is the common equivalent name. |
| `data visualization` | `dataviz` | concept | Data visualization practice; dataviz is its common abbreviation. |
| `model deployment` | `deploying ml models`, `ml deployment` | mlops | Deploying machine-learning models; the phrase variants describe the same practice. |
| `mlops` | `ml ops` | mlops | MLOps practice; the spaced form is a spelling variant. |
| `docker` | - | devops | Docker tool name only; no aliases beyond case and whitespace cleaning. |
| `kubernetes` | `k8s`, `k8` | devops | Kubernetes platform; k8s and k8 are its standard numeric abbreviations. |
| `aws` | `amazon web services` | cloud | AWS cloud platform; the spelled-out name is the same platform. |
| `gcp` | `google cloud platform`, `google cloud` | cloud | Google Cloud platform; GCP and the shorter name are the same platform. |
| `azure` | `microsoft azure` | cloud | Microsoft Azure cloud platform; the prefixed name is the same platform. |
| `git` | - | tool | Git version control only. GitHub and GitLab are hosting platforms and are tracked separately rather than assumed to prove Git use. |
| `github` | - | tool | GitHub hosting platform only; not treated as equivalent to Git. |
| `gitlab` | - | tool | GitLab hosting platform only; not treated as equivalent to Git. |
| `linux` | - | tool | Linux operating system name only; no aliases beyond cleaning. |
| `fastapi` | - | framework | FastAPI framework name only; no aliases beyond cleaning. |
| `flask` | - | framework | Flask framework name only; no aliases beyond cleaning. |
| `django` | - | framework | Django framework name only; no aliases beyond cleaning. |
| `spark` | `apache spark`, `pyspark` | data_engineering | Apache Spark engine; PySpark is its Python API and Apache Spark is the full product name. |
| `kafka` | `apache kafka` | data_engineering | Apache Kafka event-streaming platform; the prefixed name is the same product. |
| `java` | - | programming_language | Java language name only; no aliases. |
| `spring boot` | `springboot` | framework | Spring Boot framework; the concatenated form is a common spelling variant. Bare 'spring' is excluded as ambiguous. |
| `javascript` | `ecmascript` | programming_language | JavaScript language; ECMAScript is its formal standard name. Short 'js' is excluded to avoid matching file names and fragments. |
| `typescript` | - | programming_language | TypeScript language name only; no aliases. |
| `react` | `react.js`, `reactjs` | framework | React UI library; dotted and concatenated forms are standard spelling variants. |
| `kotlin` | - | programming_language | Kotlin language name only; no aliases. |
| `swift` | - | programming_language | Swift language name only; no aliases. |
| `objective-c` | `objective c`, `objc` | programming_language | Objective-C language; spaced and abbreviated forms are standard variants. |
| `c++` | `cpp` | programming_language | C++ language; cpp is the common file/community abbreviation. |
| `c#` | `csharp`, `c sharp` | programming_language | C# language; csharp and 'c sharp' are standard spelling variants. |
| `rust` | - | programming_language | Rust language name only; no aliases. |
| `xcode` | - | tool | Xcode IDE name only; no aliases. |
| `terraform` | - | devops | Terraform tool name only; no aliases. |
| `ansible` | - | devops | Ansible tool name only; no aliases. |
| `security` | `cybersecurity`, `security tooling` | concept | Security engineering/security tooling; cybersecurity is the common equivalent umbrella term. |
| `stakeholder communication` | `stakeholder management` | practice | Stakeholder communication/management as a stated requirement; not a technical skill. |
| `roadmap planning` | `product roadmap` | practice | Roadmap planning as a stated requirement; not a technical skill. |
| `product management` | - | practice | Product management discipline only; not inferred from incidental technical keywords. |

## Revision from `matching-v1` to `matching-v2`

The evaluation set in `backend/evaluation/matching_dataset.json` was run on
`matching-v1` before changing anything (see `docs/matching-evaluation.md` for
the full baseline). It showed good eligibility behaviour (40/40 labels) but
weak ranking: macro P@5 0.90, macro P@10 0.70, and 14 of 20 negatives scoring
at or above the strong-match threshold. The false positives traced to ignored
unknown skills, incidental keywords in non-technical roles, and ineligible
listings keeping high numeric scores.

Changes made in `matching-v2`, and why:

1. **Expanded the taxonomy from 36 to 58 entries** so requirements for common
   adjacent roles are extracted as gaps instead of ignored. This addresses the
   Java/Spring, frontend, mobile, embedded, and delivery-role false positives.
2. **Removed unsafe aliases** (`tf` for TensorFlow, `cv` for computer vision,
   MySQL/PostgreSQL as SQL, GitHub/GitLab as Git) and split the conflated
   entries (`postgresql`, `mysql`, `github`, `gitlab`). This prevents keyword
   overlap from becoming false evidence.
3. **Raised `seniority_fit` from 15 to 25 and lowered the two-level gap from
   35 to 20** so an over-level role cannot read as a strong match on skills
   alone. The remaining false positive in the dataset (`b-n7`, Staff Data
   Engineer for a mid-level profile) is exactly this case; it still scores
   above 70 because the role is hard-eligible and the candidate matches all
   listed skills, but it now ranks below the ten relevant cases.
4. **Capped ineligible scores at 40.0** so the numeric score is consistent
   with the "Not eligible" recommendation and cannot outrank eligible roles.
5. **Documented every rule and rationale here**, and added edge-case tests in
   `backend/tests/test_skill_taxonomy.py`, `test_requirement_extraction.py`,
   `test_matching.py`, and `test_matching_evaluation.py`.
6. **Capped results with no confirmed requirement match at 40.0** so a
   location-only or otherwise unsupported listing cannot read as a strong
   match. The labelled evaluation set has recognized requirements in every
   case, so its ranking metrics are unchanged by this gate.

After these changes, on the same labels: entry P@5 1.00 / P@10 1.00 / 0 false
positives; mid P@5 1.00 / P@10 1.00 / 1 false positive (`b-n7`); macro P@5
1.00 / P@10 1.00; eligibility still 40/40. The exact current numbers are kept
in `docs/matching-evaluation.md` and pinned by
`backend/tests/test_matching_evaluation.py`.

## Known limits of the heuristic

- **Small synthetic evaluation set.** Forty cases across two profiles catch
  regressions and obvious failure modes, not real-world ranking quality. It
  has no real postings and no hiring outcomes, so it cannot calibrate
  thresholds or justify probability language.
- **Alternative groups are sentence-local.** The extractor only groups skills
  around the word `or` within a sentence. Lists like "Python, PyTorch or
  TensorFlow, and Docker" can attribute membership more broadly or narrowly
  than a human reader would.
- **Unknown skills are still ignored.** A requirement outside the taxonomy
  contributes nothing rather than counting as a gap. The taxonomy now covers
  common adjacent roles, but long-tail tools remain invisible; a listing whose
  only recognized skill is shared with the profile can still score high.
- **Incidental keywords in non-engineering roles** are only partly addressed.
  Product/security/delivery skills were added so delivery roles are recognized
  as having gaps, but a role description that merely mentions Python or SQL
  still supplies those keywords. Title-level role classification is not part of
  the scorer.
- **Score bands are product triage thresholds, not calibrated probabilities.**
  Do not present the score as a chance of being hired or use it to predict
  outcomes.
- **Eligibility relies on stated profile data.** Undated experience, unset
  location, and missing work-authorization facts produce review flags rather
  than guesses. The app does not verify legal eligibility or relocation
  feasibility.
