"""Cleaners: phone, currency, date, status and name parsing."""
from datetime import date, datetime

import pytest

from src import clean


@pytest.mark.parametrize("raw", [
    "07700 900123", "07700900123", "+44 7700 900123", "+44 (0)7700 900123",
    "447700900123", "(07700) 900 123", "07700-900123", " 0044 7700 900123 ",
])
def test_phone_formats_normalise_to_one_value(raw):
    assert clean.parse_phone(raw) == "07700900123"


def test_landline_kept():
    assert clean.parse_phone("01632 960001") == "01632960001"


@pytest.mark.parametrize("raw", ["", None, "12345", "not a number", "+1 212 555 0100"])
def test_bad_phones_become_none(raw):
    assert clean.parse_phone(raw) is None


@pytest.mark.parametrize("raw,expected", [
    ("£45", 45.0), ("45.00 GBP", 45.0), ("GBP 45.5", 45.5), ("45.00gbp", 45.0),
    ("£1,200.50", 1200.5), ("15", 15.0), ("  £14.00 ", 14.0), ("-£15.00", -15.0),
])
def test_currency_strings(raw, expected):
    assert clean.parse_gbp(raw) == expected


@pytest.mark.parametrize("raw", ["TBC", "", None, "€16.00", "16 EUR", "$20", "about 15"])
def test_unparseable_or_foreign_amounts_are_not_guessed(raw):
    assert clean.parse_gbp(raw) is None


@pytest.mark.parametrize("raw", [
    "2025-03-14", "14/03/2025", "14 Mar 2025", "Mar 14, 2025", "20250314", "14-03-2025",
])
def test_date_formats(raw):
    assert clean.parse_date(raw) == date(2025, 3, 14)


def test_slashed_dates_are_read_day_first():
    # The sources are British: 03/04/2025 is 3 April, not 4 March.
    assert clean.parse_date("03/04/2025") == date(2025, 4, 3)


def test_datetimes_and_garbage():
    assert clean.parse_datetime("14/03/2025 09:05") == datetime(2025, 3, 14, 9, 5)
    assert clean.parse_datetime("Mar 14, 2025 17:30") == datetime(2025, 3, 14, 17, 30)
    assert clean.parse_date("31/02/2025") is None
    assert clean.parse_date("next Tuesday") is None


@pytest.mark.parametrize("raw,expected", [
    ("Completed", "completed"), ("complete ", "completed"), ("attended", "completed"),
    ("Canc.", "cancelled"), ("CANCELLED - illness", "cancelled"),
    ("did not attend", "no_show"), ("DNA", "no_show"), ("No-show", "no_show"),
    ("confirmed", "scheduled"), ("something else", None),
])
def test_booking_status(raw, expected):
    assert clean.parse_booking_status(raw) == expected


def test_ticket_fields():
    assert clean.parse_ticket_status("OPEN - awaiting reply") == "open"
    assert clean.parse_ticket_status("Closed - fixed") == "resolved"
    assert clean.parse_ticket_category("charged twice") == "billing"
    assert clean.parse_ticket_category("Booking app") == "app_login"
    assert clean.parse_ticket_category("cold pool") == "facilities"
    assert clean.parse_priority("P1") == "high"
    assert clean.parse_priority("Normal") == "medium"


def test_names_emails_postcodes():
    assert clean.parse_name("SMITH, Jane") == "Jane Smith"
    assert clean.parse_name("  jane   smith ") == "Jane Smith"
    assert clean.name_key("Liz O'Brien") == "elizabeth obrien"
    assert clean.name_key("Bex Jones") == "bex jones"          # not in the table: left alone
    assert clean.parse_email("  Jane.Smith@Example.COM ") == "jane.smith@example.com"
    assert clean.parse_email("jane.smith@") is None
    assert clean.parse_postcode("ex44qj") == "EX4 4QJ"
    assert clean.parse_bool("Y") is True and clean.parse_bool("no") is False
    assert clean.parse_bool("") is None
