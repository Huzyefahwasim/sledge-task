"""Money, dates, days and numbers in words."""

from __future__ import annotations

import time
from datetime import date

import pytest

from changeorder.parse import find_dates, find_days, find_money, find_spelled_sums, tidy_order_number, words_to_number, writes_day_first


@pytest.mark.parametrize("text, value", [
    ("$1,779.00", 1779.0),
    ("$ 1,097.27", 1097.27),
    ("($18,542.00)", -18542.0),
    ("$_(17,180.23)_________", -17180.23),
    ("-$4,250", -4250.0),
    ("$4,250.00-", -4250.0),
    ("$913.50 CR", -913.5),
    ("USD 12 400.00", 12400.0),
    ("48.912,60 €", 48912.6),
    ("£1.2 million", 1_200_000.0),
    ("$35k", 35000.0),
    ("$0.00", 0.0),
    ("$6.4M", 6_400_000.0),
    ("₹12,34,567.00", 1234567.0),
    ("8.600,00 EUR", 8600.0),
    ("8'600.00 EUR", 8600.0),
])
def test_money(text, value):
    assert [m.value for m in find_money(text)] == [value]


@pytest.mark.parametrize("text", ["12 calendar days", "Section 01 26 00", "50%", "3/4 inch", "grid line 14"])
def test_plain_numbers_are_not_money(text):
    assert find_money(text) == []


@pytest.mark.parametrize("text, value", [
    ("Two Hundred Dollars ($200.00)", 200.0),
    ("The added cost ($5,720.00) will be billed next month.", 5720.0),
    ("Amount of this change - $11,260.00", 11260.0),
    ("$8,600.00 - labor and material", 8600.0),
    ("Net change   ($1,250.00)", -1250.0),
    ("a credit of ($1,250.00)", -1250.0),
    ("SIX HUNDRED AND NO/100DOLLARS ($600.00)", 600.0),
    ("Two HundredDollars ($200.00)", 200.0),
    ("Two rolls of joint compounds ($50.00)", -50.0),
])
def test_dashes_and_brackets_are_only_a_minus_where_they_mean_one(text, value):
    assert find_money(text)[0].value == value


@pytest.mark.parametrize("text, day_first, value", [
    ("April 11, 2025", False, date(2025, 4, 11)),
    ("11 April 2025", False, date(2025, 4, 11)),
    ("4/11/25", False, date(2025, 4, 11)),
    ("4/11/25", True, date(2025, 11, 4)),
    ("28/02/2025", False, date(2025, 2, 28)),
    ("2025-04-11", True, date(2025, 4, 11)),
    ("11.07.2025", True, date(2025, 7, 11)),
    ("the second day of September two thousand and twenty five", False, date(2025, 9, 2)),
    ("20250228", False, date(2025, 2, 28)),
])
def test_dates(text, day_first, value):
    assert [d.value for d in find_dates(text, day_first)] == [value]


@pytest.mark.parametrize("text", ["2/30/2025", "13/13/2025", "555-0148", "version 1.2.3"])
def test_impossible_dates_are_skipped(text):
    assert find_dates(text) == []


@pytest.mark.parametrize("text, day_first", [
    ("Date 25/03/2025, reply by 04/04/2025", True),
    ("Date 03/25/2025, reply by 04/04/2025", False),
    ("03/04/2025", False),
    ("03/04/2025, price £400", True),
    ("Date (dd/mm/yyyy) 03/04/2025", True),
    ("03/04/2025, the pump costs EUR 1,850.00 and the change $8,600.00 or $2,000.00 less", False),
])
def test_day_or_month_first(text, day_first):
    assert writes_day_first(text) is day_first


@pytest.mark.parametrize("text, value", [
    ("14 calendar days", 14),
    ("twenty one (21) days", 21),
    ("3 weeks", 21),
    ("-4 days", -4),
    ("6 fewer days", -6),
    ("10-day extension", 10),
    ("2.0 days", 2),
    ("Days added - 4 days", 4),
    ("one hundred and twenty days", 120),
    ("two hundredand ten days", 210),
    ("twentyfive days", 25),
])
def test_days(text, value):
    assert [d.value for d in find_days(text)] == [value]


@pytest.mark.parametrize("text", ["1.5 weeks", "5 to 7 days", "$4,275.00 days", "two or three weeks", "between 5 and 10 days", "between one hundred and two hundred days"])
def test_ranges_and_fractions_are_not_a_number_of_days(text):
    assert find_days(text) == []


@pytest.mark.parametrize("text, value", [("twenty one", 21), ("four thousand three hundred ten", 4310), ("one hundred and five", 105), ("hello", None)])
def test_numbers_in_words(text, value):
    assert words_to_number(text) == value


@pytest.mark.parametrize("text, value", [("twentyfive", 25), ("Twenty fivethousand", 25_000), ("SIX HUNDREDFORTY", 640), ("fortyand six", 46), ("someone", None), ("tenant", None)])
def test_number_words_that_ran_together(text, value):
    assert words_to_number(text) == value


@pytest.mark.parametrize("words, value", [
    ("Eighty Dollars and Fifty Cents", 80.5),
    ("SIX THOUSAND FORTY AND NO/100 DOLLARS", 6040),
    ("SIX THOUSAND FORTY ANDNO/100 DOLLARS", 6040),
    ("SIX THOUSAND FORTYAND NO/100 DOLLARS", 6040),
    ("SEVENTEEN THOUSANDDOLLARS AND50/100", 17_000.5),
    ("Twenty fivethousand dollars", 25_000),
])
def test_sums_in_words(words, value):
    """With and without the blanks that a scan can lose. The place in the text has to be right as well."""
    text = f"The sum goes up by {words} ($1.00)."
    assert [(s.value, text[s.start: s.end]) for s in find_spelled_sums(text)] == [(value, words)]


def test_a_weight_in_pounds_is_not_a_sum():
    assert find_spelled_sums("Supply two hundred pounds of steel.") == []


def test_very_long_lines_are_read_quickly():
    start = time.perf_counter()
    find_days("one " * 5000)
    find_days("- 5 days " * 3000)
    find_spelled_sums("one " * 5000)
    find_money("door ($5.00) " * 2000)
    assert time.perf_counter() - start < 10


@pytest.mark.parametrize("text, value", [
    ("02", "2"), ("CO 2", "2"), ("TWO", "2"), ("CO-0012", "12"), ("No. 3A", "3A"), ("4R1", "4R1"), ("PCO 014", "PCO 014"), ("COR-011", "COR-011"), ("#7", "7"), ("Contractor", None),
    ("Amendment Number 3", "3"), ("Change Order No. 0012", "12"), ("4 Rev 1", "4 Rev 1"), ("4 (Rev 1)", "4 Rev 1"), ("4 R1", "4 R1"), ("4-R1", "4-R1"),
    ("Two additional light poles", None), ("Two, dated May 6", "2"),
])
def test_change_order_numbers(text, value):
    assert tidy_order_number(text) == value
