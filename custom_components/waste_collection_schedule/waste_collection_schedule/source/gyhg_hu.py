import dataclasses
from typing import Any, ClassVar, final

from waste_collection_schedule import (
    date_parsers,
    field_terms,
    parsers,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices, suggested_select
from waste_collection_schedule.preprocessors import Deduplicate
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import RowTransformer

_API = "https://gyhg.bluespot.hu/api"

_SELECT = suggested_select(
    ("city", field_terms.CITY),
    ("street", field_terms.STREET),
    ("house_number", field_terms.HOUSE_NUMBER),
)

_TYPE_MAP = {
    "leftover": wt.GENERAL_WASTE,
    # "Vegyes": the only general waste round of some addresses.
    "mixed": wt.GENERAL_WASTE,
    "recycle": wt.RECYCLABLES,
    "bio": wt.ORGANIC,
}


def _names(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    return response.json()["data"]


@final
class Source(BaseSource):
    TITLE = "Győri Hulladékgazd. Nonprofit Kft."
    DESCRIPTION = "Source script using GYHG API at https://gyhg.bluespot.hu/api"
    URL = "https://www.gyhg.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_1": {"city": "Écs", "street": "Ady Endre utca", "house_number": "1/A"},
        "Test_2": {
            "city": "Mosonszentmiklós-Mosonújhely",
            "street": "Radnóti Miklós utca",
            "house_number": 25,
        },
        "Mixed round only": {
            "city": "Pér",
            "street": "Petőfi Sándor utca",
            "house_number": 1,
        },
        "Test_3": {
            "city": "Veszprémvarsány",
            "street": "Zrínyi utca",
            "house_number": 34,
        },
    }

    # The source needs all three; a number given as such is read as text.
    PARAMS = (
        dataclasses.replace(
            _SELECT,
            required=True,
            coercions={
                **_SELECT.coercions,
                "house_number": field_terms.HOUSE_NUMBER.coerce,
            },
        ),
    )
    # The schedule's own answer does not say which value was wrong.
    get_choices = SuggestedChoices(
        city=retrievers.Lookup(f"{_API}/cities", pick=_names),
        street=retrievers.Lookup(
            f"{_API}/streets",
            method="POST",
            json=lambda city, **_: {"city_name": city},
            pick=_names,
        ),
        house_number=retrievers.Lookup(
            f"{_API}/house_numbers",
            method="POST",
            json=lambda city, street, **_: {"city_name": city, "street": street},
            pick=_names,
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your town, street and house number from the lists.\n\n"
            "In YAML enter the town, street name and house number exactly as they "
            "appear on https://www.gyhg.hu/hulladeknaptar#/." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Válaszd ki a listákból a várost, az utcát és a házszámot.\n\n"
            "YAML-ben a várost, az utcát és a házszámot pontosan úgy írd be, ahogy a "
            "https://www.gyhg.hu/hulladeknaptar#/ oldalon szerepel."
            + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.HttpGetRetriever(
        url=f"{_API}/get_schedule",
        params=lambda city, street, house_number, **_: {
            "city_name": city,
            "street": street,
            "house_number": str(house_number),
        },
    )
    parse = parsers.KeyedDateListsParser("data", fields=_TYPE_MAP)
    # "mixed" and "leftover" are one waste type: once per day.
    preprocess = Deduplicate(
        key=lambda row: (row[0], "leftover" if row[1] == "mixed" else row[1])
    )
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map=_TYPE_MAP,
    )
