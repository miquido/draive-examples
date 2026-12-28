from datetime import date
from typing import Annotated

from draive import ToolError, tool

__all__ = ("TOOLS",)

_WORKING_DAYS: int = 5  # in a week, which starts on Monday


@tool(description="Count working days (Monday to Friday) in a period, ignoring public holidays")
async def count_working_days(
    start: Annotated[date, "First day of the period"],
    end: Annotated[date, "Last day of the period, counted as well"],
) -> str:
    if end < start:
        raise ToolError("The period ends before it starts")

    return str(_working_days(end.toordinal()) - _working_days(start.toordinal() - 1))


@tool(description="Find the date a number of working days (Monday to Friday) after another one")
async def add_working_days(
    start: Annotated[date, "Date to count from, not counted itself"],
    days: Annotated[int, "Number of working days, at least 1"],
) -> str:
    if days < 1:
        raise ToolError("At least one working day has to be added")

    weeks, day = divmod(_working_days(start.toordinal()) + days - 1, _WORKING_DAYS)
    try:
        return date.fromordinal(weeks * 7 + day + 1).strftime("%Y-%m-%d, %A")

    except (ValueError, OverflowError) as exc:
        raise ToolError("The resulting date is too far away") from exc


def _working_days(ordinal: int, /) -> int:
    """Working days up to the given one, it included - the first day of all was a Monday."""
    weeks, days = divmod(ordinal, 7)
    return weeks * _WORKING_DAYS + min(days, _WORKING_DAYS)


TOOLS = (count_working_days, add_working_days)
