"""Skill documents, built-ins, forced skills and @mentions (06 §7), without a database."""

from lonora_agent.prompts.skills_prompt import (
    SKILL_DESCRIPTION_TOO_LONG,
    SKILL_FRONTMATTER_INVALID,
    format_skills_catalog_instruction,
)
from lonora_agent.skills.builtin import SkillRecord, builtin_skills
from lonora_agent.skills.forced import expand_skill_references_in_prompt, force_skill
from lonora_agent.skills.library import catalog_entries, find_skill, rename_mentions
from lonora_agent.skills.skill_md import SkillError, SkillMd, build_skill_md, parse_skill_md


def user_skill(name: str) -> SkillRecord:
    return SkillRecord(f"id-{name}", name, "d", build_skill_md(name, "d", f"{name} body"), "user")


def test_skill_md_round_trips_and_refuses_bad_frontmatter() -> None:
    content = build_skill_md('Say "hi": twice', "Use when: greeting", "Body")
    assert parse_skill_md(content) == SkillMd('Say "hi": twice', "Use when: greeting", "Body")
    assert parse_skill_md("no frontmatter") == SkillError(SKILL_FRONTMATTER_INVALID)
    too_long = build_skill_md("n", "d" * 2001, "b")
    assert parse_skill_md(too_long) == SkillError(SKILL_DESCRIPTION_TOO_LONG)
    nested = "---\nname: n\ndescription: d\nx: " + "[" * 40 + "]" * 40 + "\n---\nb"
    assert parse_skill_md(nested) == SkillError(SKILL_FRONTMATTER_INVALID)


def test_builtins_are_knowledge_with_their_folder_names() -> None:
    skills = builtin_skills()
    assert "lonora" in skills and "memory" not in skills
    assert all(s.source == "builtin" and s.id == f"builtin:{name}" for name, s in skills.items())
    assert "http" not in skills["lonora"].content


def test_find_and_catalog_put_builtins_first() -> None:
    skills = [*builtin_skills().values(), user_skill("Lonora"), user_skill("Brief")]
    assert find_skill(skills, name="LONORA") is builtin_skills()["lonora"]
    assert find_skill(skills, name="Lonora") is skills[-2]
    entries = catalog_entries(skills)
    assert entries[0][0] == "candles-and-breakouts" and entries[-1][0] == "Lonora"
    catalog = format_skills_catalog_instruction([("Brief", "<b>")])
    assert catalog is not None and "- Brief: &lt;b&gt;" in catalog


def test_forced_skill_takes_the_longest_name() -> None:
    skills = [user_skill("Weekly"), user_skill("Weekly review")]
    forced = force_skill("/weekly review for gold", skills)
    assert forced is not None and forced.startswith("Use skill: Weekly review\n\n---")
    assert forced.endswith("Weekly review body\n\n\nfor gold")
    assert force_skill("/Weeklyx", skills) is None
    used = force_skill("Please\nUse skill: Weekly\nthanks", skills)
    assert (
        used is not None and used.startswith("Use skill: Weekly\n") and "Please\n\nthanks" in used
    )
    assert force_skill("Use skill: Unknown", skills) is None


def test_routine_mentions_expand_and_rename() -> None:
    skills = [user_skill("Brief")]
    expanded = expand_skill_references_in_prompt("Do @Brief now, mail a@Brief", skills)
    assert expanded.startswith("Do Use skill: Brief\n\n---") and expanded.endswith(
        " now, mail a@Brief"
    )
    assert rename_mentions("@Brief, @Briefs @Brief", "Brief", "Wrap") == "@Wrap, @Briefs @Wrap"
