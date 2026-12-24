"""Turns hours into gross pay.

Hours past the normal week earn 1.5 times the rate. Any work on a public
holiday or on the person's rest day earns double. Those are the rates in the
Regulation of Wages (General) Order. A contract can be more generous, never less.
"""
import csv
import io
from datetime import timedelta

from flask import Blueprint, Response, render_template, request

from . import attendance, clock, holidays
from .auth import needs
from .db import setting
from .shared import employees, plain

bp = Blueprint("pay", __name__, url_prefix="/admin/pay")


def monday(day):
    return day - timedelta(days=day.weekday())


def earnings(person, first, last, shifts=None):
    # Start from the Monday before, so a week split by month end still adds up.
    if shifts is None:
        shifts = attendance.load_shifts(monday(first), last, person["id"])
    free = holidays.between(monday(first), last)
    normal_week = int(setting("week_hours")) * 3600
    so_far = {}
    out = {"normal": 0, "overtime": 0, "double": 0}
    for s in shifts:
        if s.user_id != person["id"]:
            continue
        if s.day in free or not holidays.works_on(person, s.day):
            if s.day >= first:
                out["double"] += s.worked
            continue
        week = monday(s.day)
        before = so_far.get(week, 0)
        so_far[week] = before + s.worked
        if s.day >= first:
            normal = min(s.worked, max(0, normal_week - before))
            out["normal"] += normal
            out["overtime"] += s.worked - normal
    rate = person["hourly_rate"]
    if rate is None:
        out["gross"] = None
    else:
        out["gross"] = round(rate * (out["normal"] + 1.5 * out["overtime"] + 2 * out["double"]) / 3600)
    return out


def month_range():
    today = clock.today()
    first = clock.parse_day(request.args.get("month", "") + "-01", today.replace(day=1))
    following = (first + timedelta(days=32)).replace(day=1)
    return first, following - timedelta(days=1)


def month_rows(first, last):
    shifts = attendance.load_shifts(monday(first), last)
    rows = [{"person": p, **earnings(p, first, last, shifts)} for p in employees(active_only=False)]
    return [r for r in rows if r["person"]["active"] or r["normal"] or r["double"]]


@bp.get("")
@needs("admin")
def month():
    first, last = month_range()
    rows = month_rows(first, last)
    return render_template("admin/pay.html", rows=rows, first=first, last=last,
                           total=sum(r["gross"] or 0 for r in rows), week_hours=setting("week_hours"))


@bp.get("/month.csv")
@needs("admin")
def month_csv():
    first, last = month_range()
    out = io.StringIO()
    sheet = csv.writer(out)
    sheet.writerow(["Name", "Phone", "Normal hours", "Hours at 1.5", "Hours at 2", "Rate (KES)", "Gross pay (KES)"])
    for r in month_rows(first, last):
        p = r["person"]
        sheet.writerow([plain(p["name"]), p["phone"], *(round(r[k] / 3600, 2) for k in ("normal", "overtime", "double")),
                        p["hourly_rate"] or "", "" if r["gross"] is None else r["gross"]])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename=pay_{first:%Y-%m}.csv"})
