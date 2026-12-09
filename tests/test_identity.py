"""Part-number normalisation and the brand + number key. All names are fictional."""

import pytest

from partsdb.identity import normalise, part_key, split_key


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("31.42.6 781 503", "31426781503"),  # dotted groups
        ("4K0 615 301 A", "4K0615301A"),  # space-separated groups
        ("54302-1AB0A", "543021AB0A"),  # hyphenated
        ("4k0/615/301a", "4K0615301A"),  # lower case, slashes
        ("  0123456789 ", "0123456789"),  # leading zero kept
        (
            "Ref:4K0 615–301",
            "REF4K0615301",
        ),  # odd spaces and dashes; labels are the extractor's job
    ],
)
def test_normalise(raw, expected):
    assert normalise(raw) == expected


def test_same_number_under_two_brands_is_two_parts():
    assert part_key("Ostrel", "0123456789") != part_key("Vandry", "0123456789")
    assert part_key("ostrel ", "0123-456-789") == part_key("OSTREL", "0123456789")


def test_separator_prevents_concatenation_collisions():
    assert part_key("AB", "C123") != part_key("ABC", "123")


def test_leading_zeros_are_significant():
    assert part_key("Ostrel", "0123456789") != part_key("Ostrel", "123456789")


def test_split_key_round_trips():
    assert split_key(part_key("Kelmar", "4K0 615 301 A")) == ("KELMAR", "4K0615301A")


def test_empty_values_are_rejected():
    with pytest.raises(ValueError):
        part_key("Ostrel", " - . ")
