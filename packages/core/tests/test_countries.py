import pytest

from zvirka_core.countries import country_matches, display_name, to_alpha3


@pytest.mark.parametrize(
    "name,code",
    [("UKRAINE", "UKR"), ("POLAND", "POL"), ("GERMANY", "DEU"), ("Czech Republic", "CZE")],
)
def test_ds160_names_to_alpha3(name, code):
    assert to_alpha3(name) == code


def test_country_matches_handles_icao_special_codes():
    assert country_matches("UKRAINE", "UKR") is True
    assert country_matches("GERMANY", "D") is True
    assert country_matches("UNITED KINGDOM", "GBR") is True
    assert country_matches("POLAND", "UKR") is False


def test_unknown_country_name_is_undecidable():
    assert to_alpha3("ATLANTIS") is None
    assert country_matches("ATLANTIS", "UKR") is None


def test_display_name():
    assert display_name("UKR") == "UKRAINE"
    assert display_name("UTO") == "UTOPIA"
