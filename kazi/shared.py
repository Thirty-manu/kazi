from .db import all_rows


def employees(active_only=True):
    where = "AND active = 1" if active_only else ""
    return all_rows(f"SELECT * FROM users WHERE role = 'employee' {where} ORDER BY active DESC, name")


def plain(text):
    """Stop Excel from running a cell that starts like a formula."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text
