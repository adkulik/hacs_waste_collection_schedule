"""Form lists of Hungarian sources where one settlement's values cannot be listed.

A ``cascading_select`` level without options is left off the form. Where the
source does read that value there (a street that only picks the bulky waste day,
say) but nothing names the valid ones, :class:`SuggestedChoicesOrTyped` hands the
form over to text fields instead: the levels chosen so far stay filled in.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from waste_collection_schedule.choices import UNKNOWN, SuggestedChoices


class SuggestedChoicesOrTyped(SuggestedChoices):
    """``SuggestedChoices`` whose level is typed in the settlements named.

    Args:
        typed: ``{field: settlements}``, the settlements spelled as the first
            level lists them.
        absent: ``{field: settlements}`` whose calendars never read the field:
            it is left out without asking the source, which would take a
            download and a parse of the calendar.
        needed: ``{field: settlements}`` that cannot do without the field: the
            source is asked once, with a value nobody lists, not also without
            one.
        kwargs: as :class:`~waste_collection_schedule.choices.SuggestedChoices`.
    """

    def __init__(
        self,
        typed: Mapping[str, Iterable[str]],
        absent: Mapping[str, Iterable[str]] | None = None,
        needed: Mapping[str, Iterable[str]] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._typed = {field: frozenset(names) for field, names in typed.items()}
        self._absent = {
            field: frozenset(names) for field, names in (absent or {}).items()
        }
        self._needed = {
            field: frozenset(names) for field, names in (needed or {}).items()
        }

    def _options(
        self,
        source_cls: Any,
        field: str,
        params: dict[str, Any],
        levels: list[str],
        walk: dict[str, Any],
    ) -> list[str | tuple[str, str]]:
        if params.get(levels[0]) in self._typed.get(field, ()):
            # The config flow takes any failure as "ask for it as text".
            raise ValueError(f"the {field} cannot be listed here")
        if params.get(levels[0]) in self._absent.get(field, ()):
            return []
        if params.get(levels[0]) in self._needed.get(field, ()):
            params = {**params, field: UNKNOWN}
        return super()._options(source_cls, field, params, levels, walk)
