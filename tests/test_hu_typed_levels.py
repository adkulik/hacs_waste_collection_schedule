"""A form level no list can be read for is left to the text form."""

from typing import ClassVar

import pytest
from waste_collection_schedule import field_terms
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import suggested_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.HuTypedLevels import SuggestedChoicesOrTyped


class _Town(BaseSource):
    TITLE = "Town"
    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoicesOrTyped(typed={"street": ["Ajka"]})

    asked: ClassVar[list] = []

    def fetch(self):
        self.asked.append(dict(self.params))
        town = self.params.get("municipality")
        if town not in ("Ajka", "Barcs"):
            raise SourceArgumentNotFoundWithSuggestions(
                "municipality", town, ["Ajka", "Barcs"]
            )
        return []


def test_a_typed_level_fails_without_asking_the_source():
    _Town.asked.clear()
    with pytest.raises(ValueError, match="cannot be listed"):
        _Town.get_choices("street", {"municipality": "Ajka"})
    assert _Town.asked == []


def test_the_level_is_as_usual_elsewhere():
    assert _Town.get_choices("municipality", {}) == ["Ajka", "Barcs"]
    assert _Town.get_choices("street", {"municipality": "Barcs"}) == []


def test_an_absent_level_is_left_out_without_asking_the_source():
    class Absent(_Town):
        get_choices = SuggestedChoicesOrTyped(typed={}, absent={"street": ["Ajka"]})

    _Town.asked.clear()
    assert Absent.get_choices("street", {"municipality": "Ajka"}) == []
    assert _Town.asked == []


def test_a_needed_level_asks_the_source_once():
    class Needed(_Town):
        get_choices = SuggestedChoicesOrTyped(typed={}, needed={"street": ["Barcs"]})

        def fetch(self):
            super().fetch()
            street = self.params.get("street")
            raise SourceArgumentNotFoundWithSuggestions("street", street, ["Fő utca"])

    _Town.asked.clear()
    assert Needed.get_choices("street", {"municipality": "Barcs"}) == ["Fő utca"]
    assert len(_Town.asked) == 1
