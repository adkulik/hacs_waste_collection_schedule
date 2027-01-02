"""VERTIKAL Group Nyrt. waste calendars (Hungary).  # codespell:ignore vertikal

The customer site of VERTIKAL Group Nyrt. has a page per settlement under  # codespell:ignore vertikal
"Lakossági ügyfelek" (``/lakossagi-ugyfelek/lakossagi-ugyfelek/<slug>``) for the
about 230 settlements it collects in: its own areas in Pest, Nógrád,
Komárom-Esztergom and Fejér county, and the Szekszárd, Paks and Tamási area of
Alisca Terra Nonprofit Kft., whose site sends residents here.

About 20 towns of the Gödöllő and Vác area are also in the JSON behind the
interactive calendar, by street and district
(:mod:`~waste_collection_schedule.service.VertikalCalendar`). A year is read
from the JSON where it answers the address, otherwise from the settlement's
calendar PDF, linked on its page with the year in the file name; every year
from the current one on is read (the newest when none is current).

A configuration with a district but no street, from before the JSON was read,
gets the district's selective and green waste, and the mixed waste only where
every street of the town has the same days. The streets only the PDF lists
(estates, farms) are read from the PDF, and offered beside the JSON's.

The paginated settlement list (29 pages) is not walked: the site's
``sitemap.xml`` lists every settlement page, so one request finds the page. The
slug is the settlement name without accents ("Szekszárd" -> ``szekszard``), a
few with a numeric suffix (``godollo-2``), which is ignored when matching.

The PDFs are MOHU-template calendars, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Towns that print a row per district use the ``district`` parameter, the
district's full printed name. The newest calendar has to be readable; an older
year that is not is left out, so it cannot block next year's.

In Paks, Szekszárd and Tamási some rounds are split by street and are not
returned. Paks: district "Gyapa" gives all three waste types, "Paks" green
waste only. Szekszárd: "Szekszárd" gives selective and green waste,
"Társasházak" green waste only. Tamási: "Fornád" gives all three; the town
itself needs both "Tamási" (green) and one of "Tamási DK-i, ÉK-i terület" or
"Tamási DNY-i-,ÉNY-i terület" (mixed), and has no selective dates.

Fadd's mixed-waste day is not Dombori's: ``district`` "Fadd" (optional) adds
it; with "Dombori", whose three weekdays are not told apart, there is none.

Szada's 2026 calendar moves the mixed waste day to Thursday from 5 July and
does not name the earlier day, so no mixed waste dates are given before that.

Kisszékely and Újireg link a calendar that no longer exists; they are left out
of the drop-down while that is so.

Dorog's calendar prints three mixed waste days and refers to the settlement
list on the website ("dorog-utcalista.pdf", a table of day marks, read by
:func:`~waste_collection_schedule.service.HuStreetTable.read_mark_table`): it
is fetched when ``street`` is given. The list is an undated document of the
provider; streets it lists in parts with other days give no mixed dates.

Nagymaros' 2026 calendar prints "HÉTFŐ, KEDD, SZERDA" and its settlement page
links four undated street lists named after the town: Monday, Tuesday, the
Tuesday small-truck area and Wednesday
(:func:`~waste_collection_schedule.service.HuStreetTable.read_part_tables`).
They are fetched when ``street`` is given and used only all four together.

1 January is left out of a PDF calendar that does not say what happens on that
day.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import suggested_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import HuStreetTable as tables
from waste_collection_schedule.service import VertikalCalendar as vk
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_SITEMAP_URL = f"{vk.SITE}/sitemap.xml"

_SETTLEMENT_PAGE = re.compile(
    r"<loc>\s*(https://[^<\s]+/lakossagi-ugyfelek/lakossagi-ugyfelek/([^/<\s]+))\s*</loc>"
)
# "godollo-2", "csomad-2-2": a page that was re-created keeps a counter.
_SLUG_COUNTER = re.compile(r"(?:-\d+)+$")
# Settlements whose calendar leaves the mixed day to a list linked beside it
# that can be read ("dorog-utcalista.pdf").
_LIST_TOWNS = frozenset({"dorog"})
# Nagymaros has a list per collection day instead, four files that only
# together cover the town.
_PART_TOWNS = {"nagymaros": 4}
_yearly = retrievers.yearly_links(vk.CALENDAR_FILE)


def _settlement_page(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement's page, found by its slug in the sitemap."""
    pages: dict[str, str] = {}
    for url, slug in _SETTLEMENT_PAGE.findall(response.text):
        pages.setdefault(_SLUG_COUNTER.sub("", slug), url)
    if not pages:
        raise ValueError(f"no settlement page listed in {response.url}")
    # Two settlements sharing a page ("acsa-acsaujlak") are found by either name.
    wanted = lookups.normalize_loose(params.get("municipality"))
    shared = [url for slug, url in pages.items() if wanted in slug.split("-")]
    if wanted.replace(" ", "-") not in pages and len(shared) == 1:
        return shared[0]
    return lookups.resolve(
        {vk.settlement_name(slug): url for slug, url in pages.items()},
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _documents(response: Any, *keys: Any, **params: Any) -> list[str]:
    """The page's calendars, newest last; with a street also its street list."""
    urls = _yearly(response, *keys, **params)[::-1]
    town = lookups.normalize_loose(params.get("municipality") or "")
    if not params.get("street"):
        return urls
    links = [
        urljoin(str(response.url), str(anchor["href"]))
        for anchor in parsers.HtmlParser("a[href]")(response)
    ]
    if town in _LIST_TOWNS:
        urls += [x for x in links if re.search(tables.LIST_URL, x, re.IGNORECASE)][:1]
    parts = list(
        dict.fromkeys(
            x
            for x in links
            if (name := re.search(tables.PART_URL, x, re.IGNORECASE))
            and name["town"] == town
        )
    )
    if len(parts) == _PART_TOWNS.get(town):
        urls += parts
    return urls


@final
class Source(BaseSource):
    TITLE = "VERTIKAL Group Nyrt."  # codespell:ignore vertikal
    DESCRIPTION = (
        "Source for the waste calendars of VERTIKAL Group Nyrt.: "  # codespell:ignore vertikal
        "its areas in Pest, Nógrád, Komárom-Esztergom and Fejér county and the "
        "Alisca Terra area around Szekszárd, Paks and Tamási, Hungary."
    )
    URL = vk.SITE
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik", "@varszegik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Pincehely": {"municipality": "Pincehely"},
        "Pilisszentiván": {"municipality": "pilisszentivan"},
        "Csomád": {"municipality": "Csomád"},
        "Veresegyház Ady Endre utca": {
            "municipality": "Veresegyház",
            "street": "Ady Endre utca",
        },
        "Gödöllő Ady Endre sétány flats": {
            "municipality": "Gödöllő",
            "street": "Ady Endre sétány",
            "district": "Karikó Katalin körzet (társasházak, lakótelepek)",
        },
        "Domonyvölgy": {"municipality": "Domony", "district": "Domonyvölgy"},
        "Fadd": {"municipality": "Fadd", "district": "Fadd"},
        "Paks-Gyapa": {"municipality": "Paks", "district": "Gyapa"},
        "Tamási DK-i terület": {
            "municipality": "Tamási",
            "district": "Tamási; Tamási DK-i, ÉK-i terület",
        },
        "Dorog Attila utca": {"municipality": "Dorog", "street": "Attila utca"},
        # The street list gives Thursday; other streets share the name in part.
        "Dorog Béla király utca": {
            "municipality": "Dorog",
            "street": "Béla király utca",
        },
        # A district without a street: the mixed day depends on the street.
        "Gödöllő Kármán Tódor körzet": {
            "municipality": "Gödöllő",
            "district": "KÁRMÁN TÓDOR KÖRZET (CSALÁDI HÁZAS RÉSZ)",
        },
        # A street only the PDF lists, so the PDF is read.
        "Gödöllő Szárítópuszta": {
            "municipality": "Gödöllő",
            "district": "NEUMANN JÁNOS KÖRZET (CSALÁDI HÁZAS RÉSZ)",
            "street": "Szárítópuszta",
        },
        "Nagymaros Váci út": {"municipality": "Nagymaros", "street": "Váci út"},
        "Törökbálint Bajor Gizi utca": {
            "municipality": "Törökbálint",
            "district": "KEMPELEN FARKAS KÖRZET",
            "street": "Bajor Gizi utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Split street without district": {
            "municipality": "Gödöllő",
            "street": "Erzsébet királyné körút",
        },
        "Domony without district": {"municipality": "Domony"},
        "Unknown street": {
            "municipality": "Törökbálint",
            "district": "KEMPELEN FARKAS KÖRZET",
            "street": "Nincsilyen utca",
        },
    }

    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
    )
    get_choices = vk.SettlementChoices()

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your settlement, then your street or district where you are "
            "asked. If you choose '–', the dates that depend on it may be missing. "
            "A few dates are missing in Paks, Szekszárd, Tamási and Dombori, where "
            "the calendar splits them by street.\n\n"
            "In YAML write the names as the lists and the provider's calendar show "
            "them (accents are optional). Leave 'street' or 'district' out to get "
            "the list of names in the error message. In Tamási town give two "
            "districts separated by ';', e.g. 'Tamási; Tamási DK-i, ÉK-i terület'."
            + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Válaszd ki a településedet, majd ahol kérdezi, az utcádat vagy a "
            "körzetedet. Ha a „–” lehetőséget választod, az attól függő dátumok "
            "hiányozhatnak. Pakson, Szekszárdon, Tamásiban és Domboriban néhány "
            "dátum nem jelenik meg, mert a naptár utcánként osztja fel őket.\n\n"
            "YAML-ben a neveket úgy írd be, ahogy a listákban és a szolgáltató "
            "naptárában állnak (az ékezetek elhagyhatók). Ha a „street” vagy a "
            "„district” mezőt kihagyod, a hibaüzenet felsorolja a neveket. Tamási "
            "városában két körzetet adj meg pontosvesszővel elválasztva, például "
            "„Tamási; Tamási DK-i, ÉK-i terület”." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = vk.JsonFirstRetriever(
        index=retrievers.Chain(
            retrievers.Lookup(_SITEMAP_URL, pick=_settlement_page),
            retrievers.Lookup(
                lambda page, **_: page,
                pick=_documents,
            ),
        ),
        labels={
            "v": grid.MIXED,  # Vegyes hulladék
            "s": grid.SELECTIVE,  # Szelektív hulladék
            "z": grid.GREEN,  # Zöldhulladék
            "f": grid.GREEN,  # Fenyőfagyűjtés (Christmas trees)
        },
    )
    # Newest first: it must read, an older year that does not is left out.
    parse = vk.JsonFirstParser(
        grid.EachCalendar(
            grid.GridCalendarParser(
                street="street", street_lists=f"{tables.LIST_URL}|{tables.PART_URL}"
            ),
            skip_failures_from=1,
        )
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
