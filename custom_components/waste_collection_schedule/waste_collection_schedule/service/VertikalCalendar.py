"""VERTIKAL Group Nyrt. (Hungary): settlement names and the JSON calendar.  # codespell:ignore vertikal

The waste calendar at https://ugyfelszolgalat-vertikalgroup.hu/hulladeknaptar
reads one JSON file per year, ``data-<year>.json``, holding every town of the
Gödöllő and Vác area:

* ``towns``: ``n`` is the name; ``s`` the index of the town's schedule, or ``u``
  its streets as ``[name, [schedule index, ...]]``. A street with several
  schedules is split between districts, and the user has to pick one.
* ``sch``: the schedules; ``k`` is the district name (empty for a town without
  districts), ``d`` the dates per waste type as month * 100 + day (106 is
  6 January).

A year that is not published answers 404. The first one published is 2027.

The site collects in many more settlements, each with a calendar PDF linked on
its own page (see :mod:`~waste_collection_schedule.service.HuCalendarGrid`).
:class:`JsonFirstRetriever` and :class:`JsonFirstParser` read a year from the
JSON where it answers the address, and from the PDF otherwise.

:data:`NAMES` is the spelling of the settlement list
(https://ugyfelszolgalat-vertikalgroup.hu/lakossagi-ugyfelek, 29 pages, read
on 2027-01-02): the sitemap only has the names without accents.
"""

import datetime
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple, NotRequired, TypedDict

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule.choices import NOT_GIVEN, SuggestedChoices
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service.HuCalendarGrid import read_streets
from waste_collection_schedule.service.HuStreetTable import LIST_URL, PART_URL
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.retrievers import Response

_LOGGER = logging.getLogger(__name__)

SITE = "https://ugyfelszolgalat-vertikalgroup.hu"
SETTLEMENT_URL = SITE + "/lakossagi-ugyfelek/lakossagi-ugyfelek/"
# "7100_szekszard_hulladeknaptar2026_jav.pdf", "2510_dorog_hulladeknaptar_2026_jav.pdf"
CALENDAR_FILE = r"hulladeknaptar[_-]?(20\d\d)[^/]*\.pdf"

_NAMES = """
Acsa, Acsaújlak; Adony; Alsónyék; Alsónána; Alsópetény; Annavölgy; Aszód;
Bajna; Becske; Belecska; Beloiannisz; Bercel; Berkenye; Bernecebaráti;
Besnyő; Bikács; Bogyiszló; Borsosberény; Bánk; Báta; Bátaapáti; Bátaszék;
Bölcske; Cikó; Cserháthaláp; Cserhátsurány; Csesztve; Csitár; Csobánka;
Csolnok; Csomád; Csörög; Csővár; Debercsény; Decs; Dejtár; Diósberény;
Diósjenő; Domony; Dorog; Drégelypalánk; Dunaszekcső; Dunaszentgyörgy; Dág;
Dány; Dég; Dúzs; Epöl; Ercsi; Erdőkertes; Fadd; Farmos; Felsőnyék;
Felsőnána; Felsőpetény; Fácánkert; Fürged; Galgaguta; Galgagyörk;
Galgamácsa; Gerjen; Grábóc; Gyönk; Györköny; Gödöllő; Hantos; Harc;
Herencsény; Hollókő; Hont; Horpács; Hugyag; Igar; Iklad; Iliny; Ipolydamásd;
Ipolyszög; Ipolytölgyes; Ipolyvece; Iregszemcse; Iváncsa; Kajdacs; Kalaznó;
Kartal; Kemence; Keszeg; Kesztölc; Keszőhidegkút; Kisecset; Kismaros;
Kisnémedi; Kisszékely; Kistormás; Koppányszántó; Kosd; Káloz; Kétbodony;
Kéty; Kóka; Kóspallag; Kölesd; Lajoskomárom; Legénd; Letkés; Leányvár;
Madocsa; Magyarkeszi; Magyarnándor; Medina; Mezőkomárom; Mezőszilas; Miszla;
Mohora; Mucsi; Murga; Máriahalom; Márianosztra; Mátyásdomb; Mórágy;
Nagybörzsöny; Nagydorog; Nagykónyi; Nagylóc; Nagylók; Nagymaros; Nagyoroszi;
Nagyszokoly; Nagyszékely; Nagysáp; Németkér; Nézsa; Nógrád; Nógrádkövesd;
Nógrádmarcal; Nógrádsipek; Nógrádsáp; Nőtincs; Ozora; Paks; Patak; Patvarc;
Penc; Perőcsény; Pilisborosjenő; Piliscsév; Pilisjászfalu; Pilismarót;
Pilisszentiván; Pilisszentkereszt; Pincehely; Pusztaberki; Pusztahencse;
Pálfa; Pári; Pörböly; Püspökhatvan; Püspökszilágy; Regöly; Romhány; Rád;
Rétság; Sióagárd; Szabadhídvég; Szada; Szakadát; Szakály; Szanda; Szedres;
Szekszárd; Szendehely; Szente; Szentlőrinckáta; Szentmártonkáta; Szob;
Szokolya; Szálka; Szárazd; Szátok; Szécsénke; Szécsény; Szügy; Sződ;
Sződliget; Sáregres; Sárisáp; Sárkeresztúr; Sárpilis; Sárszentlőrinc;
Sárszentágota; Tamási; Tengelic; Tereske; Terény; Tokod; Tokodaltáró;
Tolmács; Tolna; Tolnanémedi; Tápiógyörgye; Tápiószecső; Tésa; Tóalmás;
Törökbálint; Udvari; Vajta; Valkó; Varsád; Veresegyház; Verőce; Vác;
Vácduka; Vácegres; Váchartyán; Váckisújfalu; Vácrátót; Vámosmikola; Várdomb;
Zebegény; Zomba; Zsámbék; Érsekvadkert; Értény; Újireg; Úny; Őcsény;
Őrbottyán; Őrhalom; Ősagárd
"""
NAMES = tuple(" ".join(name.split()) for name in _NAMES.split(";"))
_NAME_OF = {lookups.normalize_loose(name): name for name in NAMES}


def settlement_name(slug: str) -> str:
    """A page's slug as the settlement list spells it ("godollo" -> "Gödöllő")."""
    plain = slug.replace("-", " ")
    return _NAME_OF.get(lookups.normalize_loose(plain), plain.title())


# --- The JSON calendar ------------------------------------------------------


class Town(TypedDict):
    n: str
    s: NotRequired[int]
    u: NotRequired[list[list[Any]]]


class Schedule(TypedDict):
    k: str
    d: dict[str, list[int]]


class Calendar(TypedDict):
    year: int
    towns: list[Town]
    sch: list[Schedule]


def _calendar_url(offset: int) -> str:
    year = datetime.date.today().year + offset
    return f"{SITE}/media/hulladeknaptar/data-{year}.json"


def _published(response: "Response", *_: Any, **__: Any) -> "Response | None":
    """The response, or None for a year that is not published."""
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response


# This year's and next year's file.
YEARS = tuple(
    retrievers.Lookup(
        lambda *_, offset=offset, **__: _calendar_url(offset),
        pick=_published,
        raise_for_status=False,
    )
    for offset in (0, 1)
)
CALENDARS = retrievers.Chain(*YEARS)
parse_calendar = parsers.JsonParser(shape=Calendar)


def available(calendars: "Iterable[Response | None]") -> "list[Response]":
    found = [response for response in calendars if response is not None]
    if not found:
        raise ValueError("no waste calendar published for this year or next year")
    return found


def find_town(calendar: Calendar, municipality: Any) -> Town:
    towns = {town["n"]: town for town in calendar["towns"]}
    if not municipality:
        raise SourceArgumentRequiredWithSuggestions(
            "municipality", "select your town", sorted(towns)
        )
    return lookups.resolve(
        towns,
        municipality,
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def streets(town: Town) -> dict[str, list[int]]:
    """Schedule indexes per street.

    Spellings that differ only in case or punctuation are one street: Gödöllő
    lists "Erzsébet Királyné körút" and "Erzsébet királyné körút", each with
    another district.
    """
    names: dict[str, str] = {}
    found: dict[str, list[int]] = {}
    for name, indexes in town.get("u", []):
        merged = found.setdefault(
            names.setdefault(lookups.normalize_loose(name), name), []
        )
        merged.extend(index for index in indexes if index not in merged)
    return found


def districts(calendar: Calendar, town: Town, street: Any) -> dict[str, Schedule]:
    """The schedules that apply to an address, by district name."""
    if "s" in town:
        indexes = [town["s"]]
    else:
        listed = streets(town)
        if not street:
            raise SourceArgumentRequiredWithSuggestions(
                "street", f"the schedule of {town['n']} depends on it", sorted(listed)
            )
        indexes = lookups.resolve(
            listed, street, argument="street", normalize=_street_key
        )
    schedules = [calendar["sch"][index] for index in indexes]
    return {schedule["k"]: schedule for schedule in schedules}


_STREET_SHORT = {
    "u": "utca",
    "krt": "korut",
    "sgt": "sugarut",
    "ltp": "lakotelep",
    "stny": "setany",
}


def _street_key(name: object) -> str:
    """A street name as compared: no case, accents or punctuation, "u." = "utca"."""
    words = lookups.normalize_loose(name).split()
    return " ".join(_STREET_SHORT.get(word, word) for word in words)


def _person(district: str) -> str | None:
    """The two words before "körzet": whom the district is named after."""
    before, found, _after = lookups.normalize_loose(district).partition(" korzet")
    return " ".join(before.split()[-2:]) if found else None


def _match_district(names: Iterable[str], value: Any) -> str | None:
    """The district called ``value``, in the JSON's or in the PDF's wording.

    The two name a district after the same person but add different remarks
    ("Petzval József körzet (üdülőövezet)", "ÜDÜLŐÖVEZET Petzval József
    körzet"), so the name decides.
    """
    wanted = f" {lookups.normalize_loose(value)} "
    for name in names:
        if f" {lookups.normalize_loose(name)} " == wanted:
            return name
    found = [name for name in names if (who := _person(name)) and f" {who} " in wanted]
    return found[0] if len(found) == 1 else None


def _district(names: Iterable[str], value: Any) -> str:
    names = sorted(names)
    found = _match_district(names, value)
    if found is None:
        raise SourceArgumentNotFoundWithSuggestions("district", value, names)
    return found


def _days(schedules: Sequence[Schedule]) -> dict[str, list[int]]:
    """The dates per waste type that all the schedules agree on."""
    first, *others = schedules
    return {
        kind: days
        for kind, days in first["d"].items()
        if all(other["d"].get(kind) == days for other in others)
    }


def address_days(
    calendar: Calendar,
    municipality: Any,
    street: Any = None,
    district: Any = None,
    *,
    district_is_enough: bool = False,
) -> tuple[str, dict[str, list[int]]]:
    """The district and the dates per waste type of one address.

    Args:
        district_is_enough: answer without a street where the district is named
            (a configuration from before the JSON was read). The selective,
            green and tree rounds are the district's; the mixed round depends
            on the street, so it is given only where every street of the town
            has the same days (the JSON does not list every street of the PDF).
            Otherwise the street is asked for.
    """
    town = find_town(calendar, municipality)
    if "s" not in town and not street and district and district_is_enough:
        used = {index for indexes in streets(town).values() for index in indexes}
        schedules = [calendar["sch"][index] for index in sorted(used)]
        name = _district({s["k"] for s in schedules}, district)
        days = _days([s for s in schedules if s["k"] == name])
        if "v" not in _days(schedules):
            days.pop("v", None)
        return name, days
    found = districts(calendar, town, street)
    if len(found) == 1:
        [name] = found
    elif not district:
        raise SourceArgAmbiguousWithSuggestions("district", district, sorted(found))
    else:
        name = _district(found, district)
    return name, found[name]["d"]


# --- The JSON where it answers, the PDFs otherwise ---------------------------


class Fetched(NamedTuple):
    """What :class:`JsonFirstRetriever` got."""

    # Of the years the JSON answers.
    events: list[IcsEvent]
    years: frozenset[int]
    # Calendar PDFs (and street lists) for the other years.
    documents: list[Any]
    # Why the JSON of a year that has the town did not answer the address.
    error: SourceArgumentException | None


class JsonFirstRetriever:
    """Read each year from the JSON, and from the settlement's PDFs if it cannot.

    A PDF is downloaded only for a year the JSON does not answer: one that is
    not published, does not list the settlement, or does not know the
    configured street or district (the PDF words some of them differently).

    Args:
        index: lookup steps ending in the list of the settlement's PDF URLs,
            calendars and street lists.
        labels: the event label of each JSON waste type code.
    """

    def __init__(
        self,
        *,
        index: "Callable[[BaseSource], tuple]",
        labels: Mapping[str, str],
    ):
        self.index = index
        self.labels = labels
        self.document = retrievers.Request(lambda url, **_: url)

    def _calendars(self, source: "BaseSource") -> list[Calendar]:
        """The published JSON calendars; one that fails leaves its year to the PDF."""
        found = []
        for lookup in YEARS:
            try:
                response = lookup(source)
                if response is not None:
                    found.append(parse_calendar(response, source))
            except Exception as error:
                _LOGGER.warning("A JSON calendar could not be read: %s", error)
        return found

    def __call__(self, source: "BaseSource") -> Fetched:
        params = source.params
        municipality = params.get("municipality")
        street, district = params.get("street"), params.get("district")
        events: dict[tuple[datetime.date, str], IcsEvent] = {}
        years: set[int] = set()
        error = None
        for calendar in self._calendars(source):
            wanted = lookups.normalize_loose(municipality)
            if wanted not in {
                lookups.normalize_loose(town["n"]) for town in calendar["towns"]
            }:
                continue
            year = calendar["year"]
            try:
                name, days = address_days(
                    calendar,
                    municipality,
                    street,
                    district,
                    district_is_enough=True,
                )
            except SourceArgumentException as unresolved:
                error = error or unresolved
                continue
            years.add(year)
            for kind, codes in days.items():
                for code in codes:
                    when = datetime.date(year, code // 100, code % 100)
                    label = self.labels[kind]
                    events[(when, label)] = IcsEvent(when, label, None, name or None)
        # Without a street and a district the PDF cannot tell more, and it
        # needs the district of a street split between two as well.
        if (
            error
            and not events
            and (
                not (street or district)
                or isinstance(error, SourceArgAmbiguousWithSuggestions)
            )
        ):
            raise error
        documents = self._documents(source, years)
        return Fetched(list(events.values()), frozenset(years), documents, error)

    def _documents(self, source: "BaseSource", years: set[int]) -> list[Any]:
        try:
            urls = self.index(source)[-1]
            if years:
                this_year = datetime.date.today().year
                lists = [
                    u for u in urls if re.search(f"{LIST_URL}|{PART_URL}", u, re.I)
                ]
                calendars = [
                    url
                    for url in urls
                    if url not in lists
                    and (found := re.search(CALENDAR_FILE, url, re.I))
                    and int(found[1]) >= this_year
                    and int(found[1]) not in years
                ]
                urls = calendars + lists if calendars else []
            return [self.document(source, url) for url in urls]
        except Exception as error:
            if not years:
                raise
            _LOGGER.warning("The calendar PDFs could not be fetched: %s", error)
            return []


class JsonFirstParser(parsers.Parser["list[IcsEvent]"]):
    """The events of a :class:`JsonFirstRetriever`, reading its PDFs with ``pdf``."""

    def __init__(self, pdf: parsers.Parser):
        self.pdf = pdf

    def _read(
        self, documents: list[Any], source: "BaseSource | None"
    ) -> list[IcsEvent]:
        """The PDFs' events, also where the district is given in the JSON's words."""
        try:
            return self.pdf(documents, source)
        except SourceArgumentNotFoundWithSuggestions as error:
            params = source.params if source else {}
            wanted = params.get("district")
            if error.argument != "district" or not wanted:
                raise
            name = _match_district([str(s) for s in error.suggestions], wanted)
            if name is None or name == wanted:
                raise
            return self.pdf(
                documents, retrievers.detached_source({**params, "district": name})
            )

    def __call__(
        self, response: Any, source: "BaseSource | None" = None
    ) -> list[IcsEvent]:
        fetched: Fetched = response
        events = list(fetched.events)
        if fetched.documents:
            try:
                events += [
                    event
                    for event in self._read(fetched.documents, source)
                    if event.date.year not in fetched.years
                ]
            except Exception as error:
                if events:
                    _LOGGER.warning("A calendar PDF could not be read: %s", error)
                # A street only the PDF lists: what the PDF misses is wanted.
                elif fetched.error and not (
                    getattr(fetched.error, "argument", None) == "street"
                    and getattr(error, "argument", None) == "district"
                ):
                    raise fetched.error from error
                else:
                    raise
        if not events and fetched.error:
            raise fetched.error
        return events


# --- The drop-downs ----------------------------------------------------------

# Their pages link a calendar that no longer exists.
_MAY_BE_GONE = ("kisszekely", "ujireg")
_calendar_links = retrievers.yearly_links(CALENDAR_FILE)
_LAYOUT = parsers.PdfWordLayoutParser(include_strokes=True)
_PAGE = retrievers.Request(lambda slug, **_: SETTLEMENT_URL + slug)
_FILE = retrievers.Request(lambda url, **_: url, raise_for_status=False)


def _has_calendar(slug: str) -> bool:
    source = retrievers.detached_source()
    try:
        urls = _calendar_links(_PAGE(source, slug))
        return any(_FILE(source, url).status_code == 200 for url in urls)
    except Exception as error:
        _LOGGER.debug("No calendar found for %s: %s", slug, error)
        return False


def _pdf_streets(source_cls: Any, municipality: str) -> list[str]:
    """The street names of the settlement's newest calendar PDF."""
    source = retrievers.detached_source({"municipality": municipality})
    try:
        url = source_cls.retrieve.index(source)[-1][-1]
        layouts = _LAYOUT(source_cls.retrieve.document(source, url))
        return [name for layout in layouts for name in read_streets(layout) or ()]
    except Exception as error:
        _LOGGER.warning("The calendar's street list could not be read: %s", error)
        return []


def _with_pdf_streets(listed: list[str], printed: Iterable[str]) -> list[str]:
    """The JSON's streets, and those only the PDF lists.

    The JSON leaves out estates, farms and outlying roads the PDF's list has. A
    name the JSON only has with a remark ("... (páros oldal)") is not added.
    """
    known = {_street_key(name) for name in listed}
    known |= {_street_key(name.split(" (")[0]) for name in listed}
    extra: dict[str, str] = {}
    for name in printed:
        if _street_key(name) not in known:
            extra.setdefault(_street_key(name), name)
    return sorted([*listed, *extra.values()], key=lookups.normalize_loose)


class SettlementChoices(SuggestedChoices):
    """:class:`SuggestedChoices` for a :class:`JsonFirstRetriever` source.

    Settlements that have no calendar are left out, and the streets of a
    settlement of the JSON include those only its PDF lists.
    """

    def _choices(
        self, source_cls: Any, field: str, selections: Mapping[str, Any]
    ) -> list[str]:
        options = super()._choices(source_cls, field, selections)
        if field == "municipality":
            return [
                name
                for name in options
                if (slug := lookups.normalize_loose(name)) not in _MAY_BE_GONE
                or _has_calendar(slug)
            ]
        municipality = str(selections.get("municipality") or "")
        # (No '–': the JSON asks for the street.)
        if field == "street" and options and NOT_GIVEN not in options:
            return _with_pdf_streets(options, _pdf_streets(source_cls, municipality))
        return options
