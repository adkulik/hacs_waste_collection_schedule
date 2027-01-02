"""The config flow's drop-downs read from a source's own suggestions."""

import datetime
from types import SimpleNamespace
from typing import ClassVar

import pytest
from waste_collection_schedule import field_terms
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import (
    NOT_GIVEN,
    Labelled,
    PagedNames,
    SuggestedChoices,
    suggested_select,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service import HuCalendarGrid as grid

_STREETS = {"Ajka": ["Út 10.", "Út 2.", "Ács utca"], "Barcs": ["Fő utca"], "Csót": []}


class _Session:
    """Counts what is really sent."""

    sent: ClassVar[list[str]] = []

    def get(self, url, **_kwargs):
        self.sent.append(url)
        return SimpleNamespace(status_code=200, url=url)


class _Town(BaseSource):
    TITLE = "Town"
    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._session = _Session()

    def fetch(self):
        self.session.get("index")
        town = self.params.get("municipality")
        if town not in _STREETS:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipality", town, list(_STREETS)
            )
        self.session.get(town)
        street = self.params.get("street")
        streets = _STREETS[town]
        # Ajka needs the street, Barcs works without, Csót has no list.
        if street is None and town == "Ajka":
            raise SourceArgumentRequiredWithSuggestions("street", "", streets)
        if street is not None and streets and street not in streets:
            raise SourceArgumentNotFoundWithSuggestions("street", street, streets)
        return []


@pytest.fixture(autouse=True)
def _nothing_sent():
    _Session.sent = []


def test_the_first_level_lists_what_the_source_suggests():
    assert _Town.get_choices("municipality", {}) == ["Ajka", "Barcs", "Csót"]


def test_a_required_level_is_sorted_by_name_and_number():
    offered = _Town.get_choices("street", {"municipality": "Ajka"})
    assert offered == ["Ács utca", "Út 2.", "Út 10."]


def test_a_level_the_source_works_without_can_be_left_out():
    offered = _Town.get_choices("street", {"municipality": "Barcs"})
    assert offered == [NOT_GIVEN, "Fő utca"]
    source = _Town(municipality="Barcs", street=NOT_GIVEN)
    assert source.params["street"] is None


def test_a_level_the_source_does_not_ask_about_is_skipped():
    assert _Town.get_choices("street", {"municipality": "Csót"}) == []


def test_one_walk_downloads_nothing_twice_and_the_next_starts_afresh():
    for _walk in range(2):
        _Session.sent = []
        _Town.get_choices("municipality", {})
        _Town.get_choices("street", {"municipality": "Barcs"})
        assert _Session.sent == ["index", "Barcs"]


def test_a_walk_started_during_another_does_not_disturb_it():
    class Crossed(_Town):
        get_choices = SuggestedChoices()
        cross = True
        sessions: ClassVar[list] = []

        def fetch(self):
            mine = self.session
            self.sessions.append(mine)
            if Crossed.cross and self.params.get("municipality") == "Barcs":
                Crossed.cross = False
                # Someone else opens the form and reaches the same step.
                Crossed.get_choices("municipality", {})
                Crossed.get_choices("street", {"municipality": "Barcs"})
            assert self.session is mine
            return super().fetch()

    Crossed.get_choices("municipality", {})
    first = Crossed.sessions[0]
    offered = Crossed.get_choices("street", {"municipality": "Barcs"})
    assert offered == [NOT_GIVEN, "Fő utca"]
    # street: without a value, then (after the other walk) with an unknown one
    assert Crossed.sessions[1] is first
    assert Crossed.sessions[-1] is first
    assert all(session is not first for session in Crossed.sessions[2:-1])


def test_abandoned_walks_do_not_pile_up():
    class Left(_Town):
        get_choices = SuggestedChoices()
        PARAMS = (suggested_select("municipality", "street", "house_number"),)

    for number in range(20):
        Left.get_choices("street", {"municipality": f"Town {number}"})
    assert len(vars(Left)["get_choices"]._walks) == 4


def test_a_retry_within_one_fetch_is_sent_again():
    class Busy(_Town):
        get_choices = SuggestedChoices()

        def fetch(self):
            assert self.session.get("page") is not self.session.get("page")
            raise SourceArgumentNotFoundWithSuggestions("municipality", "", ["A"])

    assert Busy.get_choices("municipality", {}) == ["A"]
    assert _Session.sent == ["page", "page"]


def test_a_source_that_names_no_first_level_is_left_to_the_text_form():
    class Silent(_Town):
        get_choices = SuggestedChoices()

        def fetch(self):
            return []

    with pytest.raises(ValueError, match="names no municipality"):
        Silent.get_choices("municipality", {})


def test_a_value_the_source_does_not_suggest_can_be_offered():
    class Offering(_Town):
        get_choices = SuggestedChoices(offers={"street": {"Csót": ["Tanya"]}})

    offered = Offering.get_choices("street", {"municipality": "Csót"})
    assert offered == [NOT_GIVEN, "Tanya"]
    offered = Offering.get_choices("street", {"municipality": "Barcs"})
    assert offered == [NOT_GIVEN, "Fő utca"]


def test_a_level_an_earlier_answer_settles_is_not_asked():
    class Settled(_Town):
        PARAMS = (
            suggested_select(
                ("municipality", field_terms.MUNICIPALITY),
                ("street", field_terms.STREET),
                ("district", field_terms.DISTRICT),
            ),
        )
        get_choices = SuggestedChoices(settled_by={"district": "street"})

        def fetch(self):
            street = self.params.get("street")
            district = self.params.get("district")
            if street in (None, "Fő tér") and district is None:
                raise SourceArgumentRequiredWithSuggestions("district", "", ["K1"])
            if district not in (None, "K1"):
                raise SourceArgumentNotFoundWithSuggestions("district", "", ["K1"])
            return []

    town = {"municipality": "Barcs"}
    assert Settled.get_choices("district", town) == ["K1"]
    # This street does not tell the district, the other does.
    assert Settled.get_choices("district", {**town, "street": "Fő tér"}) == ["K1"]
    assert Settled.get_choices("district", {**town, "street": "Fő utca"}) == []


def test_a_listed_level_is_read_with_the_levels_chosen_so_far():
    class Listed(_Town):
        get_choices = SuggestedChoices(
            street=lambda source: [source.params["municipality"] + " 10", "B", "B"]
        )

    offered = Listed.get_choices("street", {"municipality": "Ajka"})
    assert offered == ["Ajka 10", "B"]


def test_a_listed_first_level_with_no_names_is_left_to_the_text_form():
    class Empty(_Town):
        get_choices = SuggestedChoices(municipality=lambda _source: [])

    with pytest.raises(ValueError, match="lists no municipality"):
        Empty.get_choices("municipality", {})


def test_a_paged_index_reads_every_page_once(monkeypatch):
    pages = {"1": (["B"], "2"), "2": (["A", "B"], "1")}
    names = PagedNames(lambda _source: ["1"], pick=pages.__getitem__)
    monkeypatch.setattr(names, "_page", lambda _source, url: url)

    class Listed(_Town):
        get_choices = SuggestedChoices(municipality=names)

    assert Listed.get_choices("municipality", {}) == ["A", "B"]


def test_a_labelled_suggestion_is_offered_with_its_value():
    class Zoned(_Town):
        def fetch(self):
            if self.params.get("municipality") not in _STREETS:
                raise SourceArgumentNotFoundWithSuggestions(
                    "municipality", "", ["Ajka"]
                )
            raise SourceArgumentNotFoundWithSuggestions(
                "street", "", ["Tó utca", Labelled("A; B", "Vegyes: A · Zöld: B")]
            )

    offered = Zoned.get_choices("street", {"municipality": "Ajka"})
    assert offered == [("Vegyes: A · Zöld: B", "A; B"), "Tó utca"]


def test_a_combined_district_says_which_waste_type_each_name_is_for():
    rows = [
        (datetime.date(2027, 1, day), kind, name)
        for day, kind, name in (
            (4, grid.MIXED, "Rókus"),
            (5, grid.SELECTIVE, "Kálvária"),
            (6, grid.GREEN, "Kálvária"),
        )
    ]
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as raised:
        grid.choose_districts(rows, None)
    [answer] = raised.value.suggestions
    assert answer.label == "Vegyes: Rókus · Szelektív, Zöldhulladék: Kálvária"
    assert grid.choose_districts(rows, str(answer)) == rows
