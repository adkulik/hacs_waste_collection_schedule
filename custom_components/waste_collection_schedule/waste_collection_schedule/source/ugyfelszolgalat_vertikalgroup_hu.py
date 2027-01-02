"""Deprecated: the waste calendar of ugyfelszolgalat-vertikalgroup.hu (Hungary).

``vertikalgroup_hu`` reads the same JSON calendar
(:mod:`~waste_collection_schedule.service.VertikalCalendar`) and covers the
other settlements of the site as well. UI entries of this source are migrated
to it (``init_ui.async_migrate_entry``); this module stays for YAML
configurations until the next major release.
"""

from collections.abc import Iterator
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, field_terms, parsers, preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.retrievers import FanOutRetriever, detached_source
from waste_collection_schedule.service import VertikalCalendar as vk
from waste_collection_schedule.transformers import RowTransformer


def _collections(
    calendar: vk.Calendar, source: BaseSource
) -> Iterator[tuple[str, str]]:
    """The configured address's collections, as (yyyymmdd, waste type) rows."""
    _name, days_of = vk.address_days(
        calendar,
        source.params["municipality"],
        source.params["street"],
        source.params["district"],
    )
    for waste_type, days in days_of.items():
        for day in days:
            yield f"{calendar['year']}{day:04d}", waste_type


@final
class Source(BaseSource):
    TITLE = "VERTIKAL Group Nyrt. (Gödöllő, Vác, Veresegyház) (Deprecated)"  # codespell:ignore vertikal
    DESCRIPTION = (
        "Deprecated source for VERTIKAL Group waste collection in Gödöllő, Vác, "  # codespell:ignore vertikal
        "Veresegyház and surrounding towns. Please use vertikalgroup_hu instead."
    )
    URL = "https://ugyfelszolgalat-vertikalgroup.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@varszegik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Csomád": {"municipality": "Csomád"},
        "Veresegyház, Ady Endre utca": {
            "municipality": "Veresegyház",
            "street": "Ady Endre utca",
        },
        "Gödöllő, Ady Endre sétány (apartments)": {
            "municipality": "Gödöllő",
            "street": "Ady Endre sétány",
            "district": "Karikó Katalin körzet (társasházak, lakótelepek)",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Split street without district": {
            "municipality": "Gödöllő",
            "street": "Erzsébet királyné körút",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "This source is deprecated: use 'VERTIKAL Group Nyrt.' "  # codespell:ignore vertikal
            "(vertikalgroup_hu) with the same municipality, street and district. "
            "Sources set up in the UI are switched automatically (same entities); "
            "YAML configurations have to be changed by hand."
        ),
        "hu": (
            "Ez a forrás elavult: használd helyette a „VERTIKAL Group Nyrt.” "  # codespell:ignore vertikal
            "forrást (vertikalgroup_hu), ugyanazzal a településsel, utcával és "
            "körzettel. A felületen beállított forrás magától átáll (az entitások "
            "megmaradnak), a YAML-beállítást neked kell átírnod."
        ),
    }

    retrieve = FanOutRetriever(
        prepare=vk.CALENDARS,
        targets=lambda _source, calendars: vk.available(calendars),
        fetch=lambda _source, response, _calendars: response,
    )
    # Next year's calendar may rename a street or district before the user has
    # updated the configuration; that must not cost the rest of this year.
    parse = parsers.EachResponse(
        vk.parse_calendar, skip_failures_from=1, then=_collections
    )
    preprocess = preprocessors.LogOnce(
        "ugyfelszolgalat_vertikalgroup_hu is deprecated; use vertikalgroup_hu with "
        "the same arguments instead",
        logger=__name__,
    )
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y%m%d"),
        type_value_map={
            "v": wt.GENERAL_WASTE,  # Vegyes hulladék
            "s": wt.RECYCLABLES,  # Szelektív hulladék
            "z": wt.GARDEN_WASTE,  # Zöldhulladék
            "f": wt.GARDEN_WASTE,  # Fenyőfagyűjtés (Christmas trees)
        },
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict[str, str]) -> list[str]:
        """Implements the config_params.cascading_select() contract."""
        response = vk.available(vk.CALENDARS(detached_source()))[0]
        calendar: vk.Calendar = vk.parse_calendar(response)
        if field == "municipality":
            return [town["n"] for town in calendar["towns"]]
        town = vk.find_town(calendar, selections.get("municipality"))
        if field == "street":
            return list(vk.streets(town))
        found = vk.districts(calendar, town, selections.get("street"))
        return list(found) if len(found) > 1 else []
