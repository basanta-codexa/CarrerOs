"""Curated skill taxonomy.

Equivalence is deliberately conservative: a candidate skill matches a
requirement only when both normalize to the same canonical name. Aliases are
spelling, abbreviation, or syntax variants of the same skill, not related
skills. Each entry records why it exists in ``rationale``; the full scoring
rationale is documented in ``docs/matching-methodology.md``.

The taxonomy covers the AI/data roles CareerOS targets plus common adjacent
software and delivery skills, so a requirement outside the candidate's stack
is still extracted and counted as a gap instead of being ignored.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SkillTaxonomyEntry:
    canonical: str
    aliases: tuple[str, ...]
    category: str
    rationale: str


_ENTRIES: tuple[SkillTaxonomyEntry, ...] = (
    SkillTaxonomyEntry(
        "python",
        ("python programming",),
        "programming_language",
        "Python language name; the alias is the spelled-out form of the same skill.",
    ),
    SkillTaxonomyEntry(
        "pytorch",
        ("torch",),
        "framework",
        "PyTorch framework; 'torch' is its common import and short name.",
    ),
    SkillTaxonomyEntry(
        "tensorflow",
        ("tensor flow",),
        "framework",
        "TensorFlow framework; the spaced form is a spelling variant. The short "
        "'tf' is excluded because it collides with TF-IDF and term frequency.",
    ),
    SkillTaxonomyEntry(
        "scikit-learn",
        ("sklearn", "scikit learn"),
        "ml_library",
        "scikit-learn library; sklearn is its package name and the spaced form is "
        "a spelling variant.",
    ),
    SkillTaxonomyEntry(
        "numpy",
        (),
        "data_library",
        "NumPy library name only; no aliases beyond case and whitespace cleaning.",
    ),
    SkillTaxonomyEntry(
        "pandas",
        (),
        "data_library",
        "pandas library name only; no aliases beyond case and whitespace cleaning.",
    ),
    SkillTaxonomyEntry(
        "sql",
        (),
        "database",
        "Generic SQL language only. MySQL and PostgreSQL are separate databases "
        "and are not treated as interchangeable with SQL without explicit "
        "evidence.",
    ),
    SkillTaxonomyEntry(
        "postgresql",
        ("postgres",),
        "database",
        "PostgreSQL database; 'postgres' is its standard short name. Kept "
        "separate from generic SQL and MySQL.",
    ),
    SkillTaxonomyEntry(
        "mysql",
        (),
        "database",
        "MySQL database name only; not treated as equivalent to SQL or PostgreSQL.",
    ),
    SkillTaxonomyEntry(
        "mongodb",
        ("mongo", "mongo db"),
        "database",
        "MongoDB database; mongo is the common short name and 'mongo db' is a "
        "spelling variant.",
    ),
    SkillTaxonomyEntry(
        "machine learning",
        ("ml", "machine-learning"),
        "concept",
        "General machine-learning concept; 'ML' and the hyphenated spelling are "
        "the standard abbreviations.",
    ),
    SkillTaxonomyEntry(
        "deep learning",
        ("dl", "deep-learning"),
        "concept",
        "General deep-learning concept; DL and the hyphenated spelling are the "
        "standard abbreviations.",
    ),
    SkillTaxonomyEntry(
        "natural language processing",
        ("nlp", "natural-language-processing"),
        "concept",
        "NLP concept; NLP and the hyphenated spelling are standard variants.",
    ),
    SkillTaxonomyEntry(
        "computer vision",
        (),
        "concept",
        "Computer vision concept only. The acronym 'CV' is excluded because job "
        "descriptions also use CV to mean curriculum vitae.",
    ),
    SkillTaxonomyEntry(
        "large language models",
        ("llm", "llms", "large language model"),
        "concept",
        "LLM concept; singular/plural and the standard acronym refer to the same "
        "skill.",
    ),
    SkillTaxonomyEntry(
        "generative ai",
        ("genai", "gen-ai", "generative-ai"),
        "concept",
        "Generative AI concept; GenAI and hyphenated forms are standard spelling "
        "variants.",
    ),
    SkillTaxonomyEntry(
        "retrieval augmented generation",
        ("rag", "retrieval-augmented generation"),
        "concept",
        "RAG concept; the acronym and hyphenated form are standard variants.",
    ),
    SkillTaxonomyEntry(
        "transformers",
        ("transformer models", "transformer architecture"),
        "concept",
        "Transformer architecture/ecosystem; the longer phrases name the same "
        "architecture family.",
    ),
    SkillTaxonomyEntry(
        "fine-tuning",
        ("fine tuning", "finetuning"),
        "concept",
        "Fine-tuning concept; spacing and hyphenation are spelling variants.",
    ),
    SkillTaxonomyEntry(
        "cnn",
        ("convolutional neural network", "convolutional neural networks"),
        "concept",
        "CNN concept; singular/plural full names are the same architecture.",
    ),
    SkillTaxonomyEntry(
        "rnn",
        ("recurrent neural network", "recurrent neural networks"),
        "concept",
        "RNN concept; singular/plural full names are the same architecture.",
    ),
    SkillTaxonomyEntry(
        "statistics",
        ("statistical analysis",),
        "concept",
        "Statistics discipline; statistical analysis names applying the same skill.",
    ),
    SkillTaxonomyEntry(
        "data analysis",
        ("data analytics",),
        "concept",
        "Data analysis practice; data analytics is the common equivalent name.",
    ),
    SkillTaxonomyEntry(
        "data visualization",
        ("dataviz",),
        "concept",
        "Data visualization practice; dataviz is its common abbreviation.",
    ),
    SkillTaxonomyEntry(
        "model deployment",
        ("deploying ml models", "ml deployment"),
        "mlops",
        "Deploying machine-learning models; the phrase variants describe the same "
        "practice.",
    ),
    SkillTaxonomyEntry(
        "mlops",
        ("ml ops",),
        "mlops",
        "MLOps practice; the spaced form is a spelling variant.",
    ),
    SkillTaxonomyEntry(
        "docker",
        (),
        "devops",
        "Docker tool name only; no aliases beyond case and whitespace cleaning.",
    ),
    SkillTaxonomyEntry(
        "kubernetes",
        ("k8s", "k8"),
        "devops",
        "Kubernetes platform; k8s and k8 are its standard numeric abbreviations.",
    ),
    SkillTaxonomyEntry(
        "aws",
        ("amazon web services",),
        "cloud",
        "AWS cloud platform; the spelled-out name is the same platform.",
    ),
    SkillTaxonomyEntry(
        "gcp",
        ("google cloud platform", "google cloud"),
        "cloud",
        "Google Cloud platform; GCP and the shorter name are the same platform.",
    ),
    SkillTaxonomyEntry(
        "azure",
        ("microsoft azure",),
        "cloud",
        "Microsoft Azure cloud platform; the prefixed name is the same platform.",
    ),
    SkillTaxonomyEntry(
        "git",
        (),
        "tool",
        "Git version control only. GitHub and GitLab are hosting platforms and "
        "are tracked separately rather than assumed to prove Git use.",
    ),
    SkillTaxonomyEntry(
        "github",
        (),
        "tool",
        "GitHub hosting platform only; not treated as equivalent to Git.",
    ),
    SkillTaxonomyEntry(
        "gitlab",
        (),
        "tool",
        "GitLab hosting platform only; not treated as equivalent to Git.",
    ),
    SkillTaxonomyEntry(
        "linux",
        (),
        "tool",
        "Linux operating system name only; no aliases beyond cleaning.",
    ),
    SkillTaxonomyEntry(
        "fastapi",
        (),
        "framework",
        "FastAPI framework name only; no aliases beyond cleaning.",
    ),
    SkillTaxonomyEntry(
        "flask",
        (),
        "framework",
        "Flask framework name only; no aliases beyond cleaning.",
    ),
    SkillTaxonomyEntry(
        "django",
        (),
        "framework",
        "Django framework name only; no aliases beyond cleaning.",
    ),
    SkillTaxonomyEntry(
        "spark",
        ("apache spark", "pyspark"),
        "data_engineering",
        "Apache Spark engine; PySpark is its Python API and Apache Spark is the "
        "full product name.",
    ),
    SkillTaxonomyEntry(
        "kafka",
        ("apache kafka",),
        "data_engineering",
        "Apache Kafka event-streaming platform; the prefixed name is the same product.",
    ),
    SkillTaxonomyEntry(
        "java",
        (),
        "programming_language",
        "Java language name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "spring boot",
        ("springboot",),
        "framework",
        "Spring Boot framework; the concatenated form is a common spelling "
        "variant. Bare 'spring' is excluded as ambiguous.",
    ),
    SkillTaxonomyEntry(
        "javascript",
        ("ecmascript",),
        "programming_language",
        "JavaScript language; ECMAScript is its formal standard name. Short 'js' "
        "is excluded to avoid matching file names and fragments.",
    ),
    SkillTaxonomyEntry(
        "typescript",
        (),
        "programming_language",
        "TypeScript language name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "react",
        ("react.js", "reactjs"),
        "framework",
        "React UI library; dotted and concatenated forms are standard spelling "
        "variants.",
    ),
    SkillTaxonomyEntry(
        "kotlin",
        (),
        "programming_language",
        "Kotlin language name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "swift",
        (),
        "programming_language",
        "Swift language name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "objective-c",
        ("objective c", "objc"),
        "programming_language",
        "Objective-C language; spaced and abbreviated forms are standard variants.",
    ),
    SkillTaxonomyEntry(
        "c++",
        ("cpp",),
        "programming_language",
        "C++ language; cpp is the common file/community abbreviation.",
    ),
    SkillTaxonomyEntry(
        "c#",
        ("csharp", "c sharp"),
        "programming_language",
        "C# language; csharp and 'c sharp' are standard spelling variants.",
    ),
    SkillTaxonomyEntry(
        "rust",
        (),
        "programming_language",
        "Rust language name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "xcode",
        (),
        "tool",
        "Xcode IDE name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "terraform",
        (),
        "devops",
        "Terraform tool name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "ansible",
        (),
        "devops",
        "Ansible tool name only; no aliases.",
    ),
    SkillTaxonomyEntry(
        "security",
        ("cybersecurity", "security tooling"),
        "concept",
        "Security engineering/security tooling; cybersecurity is the common "
        "equivalent umbrella term.",
    ),
    SkillTaxonomyEntry(
        "stakeholder communication",
        ("stakeholder management",),
        "practice",
        "Stakeholder communication/management as a stated requirement; not a "
        "technical skill.",
    ),
    SkillTaxonomyEntry(
        "roadmap planning",
        ("product roadmap",),
        "practice",
        "Roadmap planning as a stated requirement; not a technical skill.",
    ),
    SkillTaxonomyEntry(
        "product management",
        (),
        "practice",
        "Product management discipline only; not inferred from incidental "
        "technical keywords.",
    ),
)

_ALIAS_TO_ENTRY: dict[str, SkillTaxonomyEntry] = {}
for _entry in _ENTRIES:
    _ALIAS_TO_ENTRY[_entry.canonical.lower()] = _entry
    for _alias in _entry.aliases:
        _ALIAS_TO_ENTRY[_alias.lower()] = _entry

SKILL_TAXONOMY: tuple[SkillTaxonomyEntry, ...] = _ENTRIES


def _clean_skill_name(name: str) -> str:
    cleaned = " ".join(name.strip().lower().split())
    return cleaned.strip(" .,;:•-*")


def canonical_skill(name: str) -> str:
    cleaned = _clean_skill_name(name)
    entry = _ALIAS_TO_ENTRY.get(cleaned)
    return entry.canonical if entry else cleaned


def skill_category(canonical: str) -> str | None:
    entry = _ALIAS_TO_ENTRY.get(_clean_skill_name(canonical))
    return entry.category if entry else None
