"""Drop-downs for sources that already know the valid values of their params.

A source that answers a wrong or missing value with
``SourceArgumentNotFoundWithSuggestions`` / ``SourceArgumentRequiredWithSuggestions``
knows every value it would accept. :class:`SuggestedChoices` offers those values
in the config flow's :func:`~waste_collection_schedule.config_params.cascading_select`
wizard, so the source declares nothing twice::

    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

Where no error of the source names every value of a field, the field is read
from a declared request instead: ``SuggestedChoices(street=Lookup(...))``, or
:class:`PagedNames` for an index spread over several pages.

The params stay the same, so existing configurations and YAML are not affected.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from functools import partial
from typing import Any

from waste_collection_schedule import retrievers
from waste_collection_schedule.config_params import ConfigParam, cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentSuggestionsExceptionBase,
)
from waste_collection_schedule.field_terms import FieldTerm
from waste_collection_schedule.lookups import normalize_text

# A value no provider lists. A source that ignores a value it does not need may
# compare with it, to name its values for the form all the same.
UNKNOWN = "qzxqzx"

# The option that leaves a level out. The wizard asks for an answer to every level
# it shows, and a source may work without one of them.
NOT_GIVEN = "–"

# Walks through a form kept between two of its steps (an abandoned one stays).
_MAX_WALKS = 4


class Labelled(str):
    """A suggested value that the form shows as ``label``.

    It is the value itself everywhere else (error messages, configurations).
    """

    label: str

    def __new__(cls, value: str, label: str) -> Labelled:
        made = super().__new__(cls, value)
        made.label = label
        return made


def suggested_select(*levels: str | tuple[str, str | FieldTerm]) -> ConfigParam:
    """A ``cascading_select`` whose levels can be answered with ``NOT_GIVEN``."""
    param = cascading_select(*levels)

    def given(value: Any) -> Any:
        return None if value == NOT_GIVEN else value

    return replace(param, coercions=dict.fromkeys(param.fields, given))


class PagedNames:
    """Every name on an index the provider spreads over several pages.

    Args:
        start: ``callable(source) -> urls`` of the first page of each index (a
            ``Lookup`` or ``Chain`` does).
        pick: ``callable(response) -> (names, next page's URL or None)``.
    """

    # An index that links back to itself must not hang the form.
    _MAX_PAGES = 50

    def __init__(
        self,
        start: Callable[[Any], Iterable[str]],
        pick: Callable[[Any], tuple[Iterable[str], str | None]],
    ) -> None:
        self._start = start
        self._pick = pick
        self._page = retrievers.Request(lambda url, **_: url)

    def __call__(self, source: Any) -> list[str]:
        waiting = list(self._start(source))
        read: set[str] = set()
        found: list[str] = []
        while waiting and len(read) < self._MAX_PAGES:
            url = waiting.pop(0)
            if url in read:
                continue
            read.add(url)
            names, following = self._pick(self._page(source, url))
            found.extend(names)
            if following:
                waiting.append(following)
        return found


def _natural(value: object) -> list[tuple[int, int, str]]:
    """Sort key: accents ignored, numbers by value ("2." before "10.")."""
    letters = unicodedata.normalize("NFKD", normalize_text(value))
    plain = "".join(char for char in letters if not unicodedata.combining(char))
    parts = re.split(r"(\d+)", plain)
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts if p]


class _Remembering:
    """A session for one walk through the form, repeating no download.

    The fetches behind the levels differ in one value, so most requests are the
    same. A request made twice within one fetch is meant (a retry) and is sent.
    """

    def __init__(self, session: Any) -> None:
        self._session = session
        self._answers: dict[str, Any] = {}
        self._asked: set[str] = set()

    def next_fetch(self) -> None:
        self._asked.clear()

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._session, name)
        if name not in ("get", "post", "request"):
            return found

        def send(*args: Any, **kwargs: Any) -> Any:
            key = repr((name, args, sorted(kwargs.items())))
            if key in self._asked or key not in self._answers:
                answer = found(*args, **kwargs)
                if answer.status_code >= 400:
                    self._answers.pop(key, None)
                    return answer
                self._answers[key] = answer
            self._asked.add(key)
            return self._answers[key]

        return send


class SuggestedChoices:
    """A ``get_choices`` offering the values the source suggests itself.

    For each level the source is fetched without a value and, unless that
    already names the valid ones, once more with a value nobody lists. A level
    the source does not ask about has no options and is skipped by the wizard;
    one it works without can be answered with :data:`NOT_GIVEN`. Any other
    failure (the provider is down) is left to the config flow, which falls back
    to text fields. A :class:`Labelled` suggestion is offered as a
    ``(label, value)`` pair.

    Args:
        offers: values the source accepts in one settlement without suggesting
            them there: ``{"district": {"Eger": ["társasházas"]}}``. The level
            can be left out.
        settled_by: for a field that is another way to say what an earlier one
            does, that earlier field: ``{"district": "street"}`` asks for the
            district only where the street given does not tell it.
        lists: for a field whose errors do not name every value, a ``Lookup``
            (or ``callable(source) -> names``) that reads them; the source
            passed to it carries the levels chosen so far as its ``params``.
    """

    def __init__(
        self,
        offers: Mapping[str, Mapping[str, Iterable[str]]] | None = None,
        settled_by: Mapping[str, str] | None = None,
        **lists: Callable[[Any], Iterable[str]],
    ) -> None:
        self._offers = offers or {}
        self._settled_by = settled_by or {}
        self._lists = lists
        # The downloads of each walk, by the step it has answered last. A step takes
        # them out while it runs, so two walks never use the same ones at once.
        self._walks: dict[tuple, dict[str, _Remembering]] = {}

    def __get__(
        self, instance: object, owner: type
    ) -> Callable[[str, dict[str, str]], list[str | tuple[str, str]]]:
        return partial(self._choices, owner)

    def _error(
        self, source_cls: Any, params: Mapping[str, Any], walk: dict[str, _Remembering]
    ) -> SourceArgumentException | None:
        source = source_cls(**params)
        if "session" not in walk:
            walk["session"] = _Remembering(source.session)
        walk["session"].next_fetch()
        source._session = walk["session"]
        try:
            source.fetch()
        except SourceArgumentException as error:
            return error
        return None

    def _choices(
        self, source_cls: Any, field: str, selections: Mapping[str, Any]
    ) -> list[str | tuple[str, str]]:
        params = {
            key: value
            for key, value in selections.items()
            if value not in (None, "", NOT_GIVEN) and key != field
        }
        levels = next(
            list(param.fields)
            for param in source_cls.PARAMS
            if param.widget == "cascading_select" and field in param.fields
        )
        step = levels.index(field)

        def key(answered: int) -> tuple:
            return tuple(levels[: answered + 1]), tuple(
                str(params.get(level, "")) for level in levels[:answered]
            )

        # The first step reads the provider afresh.
        walk = self._walks.pop(key(step - 1), {}) if step else {}
        options = self._options(source_cls, field, params, levels, walk)
        if field != levels[-1]:
            self._walks[key(step)] = walk
            for old in list(self._walks)[:-_MAX_WALKS]:
                self._walks.pop(old, None)
        return options

    def _options(
        self,
        source_cls: Any,
        field: str,
        params: dict[str, Any],
        levels: list[str],
        walk: dict[str, _Remembering],
    ) -> list[str | tuple[str, str]]:
        if offered := self._offers.get(field, {}).get(str(params.get(levels[0], ""))):
            return [NOT_GIVEN, *offered]

        if lists := self._lists.get(field):
            names = lists(retrievers.detached_source(params))
            options: list[str | tuple[str, str]] = [
                *sorted({str(name) for name in names}, key=_natural)
            ]
            if not options and field == levels[0]:
                raise ValueError(f"{source_cls.__name__} lists no {field}")
            return options

        def named(
            error: SourceArgumentException | None,
        ) -> list[str | tuple[str, str]]:
            if not isinstance(error, SourceArgumentSuggestionsExceptionBase):
                return []
            if error.argument != field:
                return []
            labels = {
                str(s): s.label if isinstance(s, Labelled) else None
                for s in error.suggestions
            }
            return [
                (label, value) if (label := labels[value]) else value
                for value in sorted(labels, key=_natural)
            ]

        if field == levels[0]:
            options = named(self._error(source_cls, {**params, field: UNKNOWN}, walk))
            if not options:
                # Without it nothing can be asked: the form takes it as text.
                raise ValueError(f"{source_cls.__name__} names no {field}")
            return options
        without = self._error(source_cls, params, walk)
        if options := named(without):
            return options
        if without is None and self._settled_by.get(field) in params:
            return []
        options = named(self._error(source_cls, {**params, field: UNKNOWN}, walk))
        later = levels[levels.index(field) + 1 :]
        if options and (without is None or without.argument in later):
            return [NOT_GIVEN, *options]
        return options
