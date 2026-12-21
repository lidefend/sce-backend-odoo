"""Date periods shared by native Search View execution surfaces."""

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo


NATIVE_SEARCH_PERIODS = {
    "this_month": "本月",
    "last_month": "上月", "antepenultimate_month": "上上月",
    "first_quarter": "第一季度", "second_quarter": "第二季度",
    "third_quarter": "第三季度", "fourth_quarter": "第四季度",
    "this_year": "本年", "last_year": "上年", "antepenultimate_year": "上上年",
}


_MONTH_OFFSETS = {"this_month": 0, "last_month": -1, "antepenultimate_month": -2}
_QUARTER_MONTHS = {"first_quarter": 1, "second_quarter": 4, "third_quarter": 7, "fourth_quarter": 10}
_YEAR_OFFSETS = {"this_year": 0, "last_year": -1, "antepenultimate_year": -2}


def _shift_month(date, months):
    year, month = divmod(date.year * 12 + date.month - 1 + months, 12)
    return date.replace(year=year, month=month + 1, day=1)


def _date_bounds(today, periods):
    years, parts = [], []
    for period in periods:
        if period in _YEAR_OFFSETS:
            years.append(today.year + _YEAR_OFFSETS[period])
        elif period in _MONTH_OFFSETS:
            month = _shift_month(today, _MONTH_OFFSETS[period])
            parts.append((month.year, month.month, 1))
        else:
            parts.append((today.year, _QUARTER_MONTHS[period], 3))
    if years and parts:
        parts = [(year, month, months) for year in years for _, month, months in parts]
    elif years:
        parts = [(year, 1, 12) for year in years]
    for year, month, months in parts:
        start = today.replace(year=year, month=month, day=1)
        yield start, _shift_month(start, months)


def _date_domain(target, field_name, start, stop):
    from odoo import fields

    if target._fields[field_name].type == "datetime":
        tz = ZoneInfo(target.env.context.get("tz") or target.env.user.tz or "UTC")

        def utc_midnight(value):
            local = datetime.combine(value, time.min, tzinfo=tz)
            return fields.Datetime.to_string(local.astimezone(timezone.utc).replace(tzinfo=None))

        start, stop = utc_midnight(start), utc_midnight(stop)
    else:
        start, stop = fields.Date.to_string(start), fields.Date.to_string(stop)
    return [(field_name, ">=", start), (field_name, "<", stop)]


def native_default_periods(value):
    return [key.strip() for key in (value or "this_month").split(",")]


def valid_search_periods(periods):
    return (
        isinstance(periods, list) and 0 < len(periods) <= len(NATIVE_SEARCH_PERIODS)
        and all(isinstance(period, str) and period in NATIVE_SEARCH_PERIODS for period in periods)
        and len(set(periods)) == len(periods)
    )


def native_period_domain(model, field_name, periods):
    from odoo import fields
    from odoo.osv.expression import OR

    today = fields.Date.context_today(model)
    return OR([_date_domain(model, field_name, start, stop)
               for start, stop in _date_bounds(today, periods)])
