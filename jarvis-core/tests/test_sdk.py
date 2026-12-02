"""The helpers plugins use to understand short spoken answers."""

from __future__ import annotations

import pytest

from jarvis_core.sdk import best_choice, number_words, parse_number, parse_yes_no


@pytest.mark.parametrize(
    ("said", "number"),
    [("seven", 7), ("Seven.", 7), ("7", 7), ("I pick 10", 10), ("number three please", 3),
     ("for", 4), ("too", 2), ("ten", 10), ("eleven", 11), ("0", 0), ("zero", 0), ("banana", None),
     ("one for the road", 1), ("go to bed", None), ("twenty one", 21), ("twenty-one", 21),
     ("forty", 40), ("ninety nine", 99), ("a hundred", 100), ("42", 42), ("I'll say 42.", 42),
     ("", None), ("thirty to forty", 30), ("2.5", None), ("minus one", None), ("-3", None),
     ("250", 250), ("three or four", 3), ("I want to play", None), ("won", 1), ("ate", 8)],
)  # fmt: skip
def test_parse_number(said, number):
    assert parse_number(said) == number


@pytest.mark.parametrize(
    ("said", "answer"),
    [("yes", True), ("Yeah.", True), ("yes please", True), ("sure", True), ("okay", True),
     ("no", False), ("No thanks.", False), ("nope", False), ("not now", False),
     ("maybe", None), ("", None), ("yes and no", None), ("seven", None)],
)  # fmt: skip
def test_parse_yes_no(said, answer):
    assert parse_yes_no(said) is answer


@pytest.mark.parametrize(
    ("said", "choice"),
    [("easy", "easy"), ("Easy.", "easy"), ("the hard one", "hard"), ("eazy", "easy"),
     ("purple", None), ("", None), ("rock and roll please", "rock and roll"),
     ("clasical", "classical"), ("I would like jazz", "jazz")],
)  # fmt: skip
def test_best_choice(said, choice):
    assert best_choice(said, ["easy", "hard", "rock and roll", "classical", "jazz"]) == choice


@pytest.mark.parametrize(
    ("number", "words"),
    [(0, "zero"), (7, "seven"), (13, "thirteen"), (20, "twenty"), (42, "forty two"), (99, "ninety nine"),
     (100, "one hundred"), (101, "101"), (-3, "-3")],
)  # fmt: skip
def test_number_words(number, words):
    assert number_words(number) == words


def test_words_and_numbers_round_trip():
    for number in range(0, 101):
        assert parse_number(number_words(number)) == number
