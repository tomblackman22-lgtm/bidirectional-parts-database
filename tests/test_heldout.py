"""Phase 4: held-out scenarios, the frozen validator and the blind marking page."""

from __future__ import annotations

import subprocess
from collections import Counter

import pytest

from partsdb.config import repo_path
from partsdb.world.generate import generate
from partsdb.world.heldout import PER_STORY, apply_stories


@pytest.fixture(scope="module")
def world():
    return apply_stories(generate(201), 201)


def test_every_wrong_link_story_is_planted(world):
    planted = Counter(c.error_type for c in world.claims if c.error_type.startswith("story"))
    for story in ("story1", "story2", "story3", "story4", "story5"):
        assert planted[story] == PER_STORY


def test_every_looks_wrong_story_is_planted(world):
    looks = Counter(c.looks_wrong for c in world.claims if c.correct)
    for story in ("one-way replacement", "two badges, one part", "side convention",
                  "measured differently"):  # fmt: skip
        assert looks[story] > 0, story


def test_story_links_agree_on_type_and_side(world):
    oem = {o.key: o for o in world.oem}
    groups = {k: g for g, d in world.groups.items() for k in d["oem"] + d["parts"]}
    for c in world.claims:
        if c.error_type in ("story1", "story2", "story3", "story5"):
            target = oem[c.intended_key]
            listed = world.groups[groups[c.from_key]]["sig"]
            assert (target.part_type, target.side) == listed[:2]
            assert abs(target.dim_a - listed[2]) <= 2 and abs(target.dim_b - listed[3]) <= 2


def test_stories_leave_the_development_seeds_alone():
    assert generate(101).claims == generate(101).claims
    assert not any(c.error_type.startswith("story") for c in generate(101).claims)


def _has_tag() -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", "validator-v1"],
                          cwd=repo_path("."), capture_output=True).returncode == 0  # fmt: skip


@pytest.mark.skipif(not _has_tag(), reason="validator-v1 tag not in this checkout")
def test_validator_is_unchanged_since_the_tag():
    from partsdb.evaluate import validator_unchanged

    frozen = validator_unchanged()
    assert frozen["code_unchanged"] and frozen["settings_unchanged"]


def test_marking_page_never_shows_the_verdict():
    from partsdb.marking import PAGE

    for word in ("validated", "rejected", "confidence", "status"):
        assert word not in PAGE.lower()
