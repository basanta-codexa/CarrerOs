from app.domain.skills import SKILL_TAXONOMY, canonical_skill, skill_category


def test_aliases_map_to_canonical() -> None:
    assert canonical_skill("PyTorch") == "pytorch"
    assert canonical_skill("torch") == "pytorch"
    assert canonical_skill("sklearn") == "scikit-learn"
    assert canonical_skill("Scikit Learn") == "scikit-learn"
    assert canonical_skill("NLP") == "natural language processing"
    assert canonical_skill("k8s") == "kubernetes"
    assert canonical_skill("LLM") == "large language models"


def test_cleaning_strips_bullets_and_punctuation() -> None:
    assert canonical_skill("  • Python. ") == "python"


def test_unknown_skill_passes_through_cleaned() -> None:
    assert canonical_skill("  Some   Obscure Tool ") == "some obscure tool"


def test_related_skills_are_not_equivalent() -> None:
    assert canonical_skill("scikit-learn") != canonical_skill("pytorch")
    assert canonical_skill("machine learning") != canonical_skill("deep learning")


def test_categories() -> None:
    assert skill_category("pytorch") == "framework"
    assert skill_category("torch") == "framework"
    assert skill_category("kubernetes") == "devops"
    assert skill_category("some obscure tool") is None


def test_every_taxonomy_entry_has_a_rationale_and_unique_canonical() -> None:
    canonicals = [entry.canonical for entry in SKILL_TAXONOMY]

    assert len(canonicals) == len(set(canonicals))
    assert all(entry.rationale.strip() for entry in SKILL_TAXONOMY)


def test_taxonomy_aliases_do_not_collide_across_entries() -> None:
    owners: dict[str, str] = {}
    for entry in SKILL_TAXONOMY:
        for name in (entry.canonical, *entry.aliases):
            key = name.lower()
            assert owners.get(key, entry.canonical) == entry.canonical
            owners[key] = entry.canonical


def test_ambiguous_short_tokens_do_not_map_to_skills() -> None:
    assert canonical_skill("CV") == "cv"
    assert canonical_skill("CV") != "computer vision"
    assert canonical_skill("TF") == "tf"
    assert canonical_skill("TF") != "tensorflow"
    assert canonical_skill("JS") == "js"
    assert canonical_skill("JS") != "javascript"


def test_database_names_stay_separate_from_generic_sql() -> None:
    assert canonical_skill("MySQL") == "mysql"
    assert canonical_skill("PostgreSQL") == "postgresql"
    assert canonical_skill("postgres") == "postgresql"
    assert (
        len(
            {
                canonical_skill("SQL"),
                canonical_skill("MySQL"),
                canonical_skill("PostgreSQL"),
            }
        )
        == 3
    )


def test_git_hosting_names_stay_separate_from_git() -> None:
    assert canonical_skill("GitHub") == "github"
    assert canonical_skill("GitLab") == "gitlab"
    assert (
        len(
            {
                canonical_skill("Git"),
                canonical_skill("GitHub"),
                canonical_skill("GitLab"),
            }
        )
        == 3
    )


def test_adjacent_role_skills_are_recognized() -> None:
    assert canonical_skill("Spring Boot") == "spring boot"
    assert canonical_skill("springboot") == "spring boot"
    assert canonical_skill("React.js") == "react"
    assert canonical_skill("reactjs") == "react"
    assert canonical_skill("cpp") == "c++"
    assert canonical_skill("Objective C") == "objective-c"
    assert canonical_skill("objc") == "objective-c"
    assert canonical_skill("csharp") == "c#"
    assert skill_category("java") == "programming_language"
    assert skill_category("stakeholder communication") == "practice"
