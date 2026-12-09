"""Phase 2: extraction rules, the model fallback (with a fake model) and the scoring."""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from partsdb.evaluate import score
from partsdb.extract import Extraction, Ref, World, by_rules, extract, split_cell
from partsdb.world.generate import WORLD_DIR, generate, write
from partsdb.world.numbers import OEM_STYLES


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    out = tmp_path_factory.mktemp("w")
    w = generate(101)
    write(w, out)
    return World(out / WORLD_DIR), w


def oem_example(w, make_index=0):
    make = w.makes[make_index]["make"]
    number = next(o.number for o in w.oem if o.make == make)
    return make, number


def brand_example(w):
    return w.parts[0].brand, w.parts[0].number


def test_cell_is_split_on_every_separator():
    cell = "A 1\nB 2; C 3 | D 4 / E 5, F 6  G 7"
    assert split_cell(cell) == ["A 1", "B 2", "C 3", "D 4", "E 5", "F 6", "G 7"]


def test_branded_number_with_label_and_odd_case(world):
    ew, w = world
    brand, number = brand_example(w)
    e = by_rules(f"OE No. {brand.upper()} {number}", ew)
    assert e.problem == "" and e.refs == [Ref(brand, number)]


def test_oem_number_without_make_is_given_its_make_by_style(world):
    ew, w = world
    for i in range(len(w.makes)):
        make, number = oem_example(w, i)
        assert by_rules(number, ew).refs == [Ref(make, number)]


def test_regrouped_oem_number_still_gets_its_make(world):
    ew, w = world
    make, number = oem_example(w, 0)
    regrouped = "".join(c for c in number if c.isalnum())
    assert by_rules(regrouped, ew).refs == [Ref(make, regrouped)]


def test_label_or_brand_split_off_by_padding_is_rejoined(world):
    ew, w = world
    brand, number = brand_example(w)
    make, oem = oem_example(w, 1)
    e = by_rules(f"Ref.   {brand} {number} / {oem}", ew)
    assert e.refs == [Ref(brand, number), Ref(make, oem)]


def test_free_text_is_left_for_the_model(world):
    ew, w = world
    brand, number = brand_example(w)
    e = by_rules(f"as per {brand} {number} but LH only", ew)
    assert e.problem and e.refs == []


def test_number_fitting_no_style_is_left_for_the_model(world):
    ew, _ = world
    assert by_rules("Q-1", ew).problem


def test_every_make_style_is_unambiguous():
    lengths = {}
    for s in OEM_STYLES:
        shape = "".join(t for t in s.template if t in "DLC")
        assert shape not in lengths.values()
        lengths[s.name] = shape


@dataclass
class FakeUsage:
    usd: float = 0.001


@dataclass
class FakeReply:
    text: str
    usage: FakeUsage


def fake_call(refs):
    def call(run, system, user, **kwargs):
        assert kwargs["schema"]["required"] == ["references"]
        assert "fictional" in system
        body = {"references": [{"brand": b, "number": n} for b, n in refs]}
        return FakeReply(json.dumps(body), FakeUsage())

    return call


def test_model_reads_what_the_rules_cannot(world):
    ew, w = world
    brand, number = brand_example(w)
    cell = f"use {brand} {number} on later models"
    e = extract(cell, ew, run="test", call=fake_call([(brand.lower(), number)]))
    assert e.method == "model" and e.refs == [Ref(brand, number)]
    assert e.extra["rules_problem"]


def test_model_reply_with_unknown_brand_is_not_used(world):
    ew, w = world
    e = extract("use something", ew, run="test", call=fake_call([("Nobrand", "123")]))
    assert e.refs == [] and "not usable" in e.problem


def test_rules_never_call_the_model_without_a_run(world):
    ew, _ = world
    e = extract("use something", ew)
    assert e.method == "rules" and e.problem


def test_scoring_names_the_mistake():
    exp = ["KOBUND|123", "THIDRATH|9876"]
    right = Extraction([Ref("Kobund", "1-23"), Ref("Thidrath", "98 76")], "rules")
    assert score(exp, right) == (2, "")
    misread = Extraction([Ref("Kobund", "124"), Ref("Thidrath", "9876")], "model")
    assert score(exp, misread)[1].startswith("number misread")
    wrong_brand = Extraction([Ref("Pelen", "123"), Ref("Thidrath", "9876")], "model")
    assert score(exp, wrong_brand)[1].startswith("wrong brand")
    missed = Extraction([Ref("Thidrath", "9876")], "model")
    assert score(exp, missed) == (1, "missed KOBUND|123")
