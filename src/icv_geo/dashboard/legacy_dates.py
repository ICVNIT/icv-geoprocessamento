"""Conversores por fonte; ações usam data de obtenção quando informada."""

import re
from datetime import date, datetime

import pandas as pd


def text(value):
    return "" if value is None or pd.isna(value) else str(value)


def convert(value, mode, *, collection_date=None):
    upper_year = 10000 if collection_date is not None else 2027
    s = text(value).strip()
    if not s:
        return ""
    if mode == "raw":
        return text(value)
    try:
        if mode in {"federal_asv", "federal_embargo"}:
            if isinstance(value, date):
                return value.strftime("%Y-%m-%d")
            if mode == "federal_embargo":
                if re.fullmatch(r"\d{4}", s):
                    return date(int(s), 1, 1).isoformat()
                if re.fullmatch(r"\d{4}-\d{1,2}", s):
                    return date(*map(int, s.split("-")), 1).isoformat()
                return date.fromisoformat(s).isoformat()
            s = s.split("+")[0].split(".")[0]
            for fmt in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%Y-%m-%d"):
                try:
                    return datetime.strptime(s, fmt).date().isoformat()
                except ValueError:
                    pass
            return ""
        if mode == "es_date":
            from dateutil import parser
            # Partial dates otherwise silently inherit the machine's current date.
            first = parser.parse(s, dayfirst=True, default=datetime(2000, 1, 1))
            second = parser.parse(s, dayfirst=True, default=datetime(2004, 2, 2))
            if first.date() != second.date():
                raise ValueError("Data incompleta")
            return first.strftime("%Y-%m-%d") if 1980 <= first.year < upper_year else ""
        if mode == "mg_year":
            year = s.split("/")[-1]
            return f"{year}-01-01" if len(year) == 4 and year.isdigit() else ""
        if mode == "go_sga":
            s = s.split(" ")[0]
            if "-" in s:
                y, m, d = s.split("-")
            else:
                d, m, y = s.split("/")
            return f"{y}-{m.zfill(2)}-{d.zfill(2)}" if len(y) == 4 and 1900 <= int(y) < (10000 if collection_date else 2101) else ""
        if mode == "mg_ief":
            try:
                dt = datetime.strptime(s, "%d/%m/%Y")
            except ValueError:
                dt = datetime.strptime(s, "%d/%m/%y")
            return dt.strftime("%Y-%m-%d") if dt.year < upper_year else ""
        if mode in {"object", "object_1980", "mt_author", "mt_expira"}:
            if not isinstance(value, date):
                # O leitor converte campos DBF Date para Timestamp. Texto não vira data por suposição.
                return ""
            y, m, d = value.year, value.month, value.day
            if mode == "object_1980" and not 1980 <= y < upper_year:
                return ""
            if mode in {"mt_author", "mt_expira"} and (y == 1899 or (mode == "mt_author" and y >= upper_year)):
                return ""
        elif mode == "mt_text":
            if len(s) == 4 and s.isdigit():
                y, m, d = int(s), 1, 1
            else:
                dd, mm, yy = re.split(r"[/\-_]", s)
                y, m, d = int(yy) if len(yy) == 4 else 2000 + int(yy), int(mm) or 1, int(dd) or 1
                if m > 12:
                    m, d = 1, 1
                if d > 31:
                    d = 1
            if not 1980 <= y < upper_year:
                return ""
        elif mode == "mt_date":
            if isinstance(value, date):
                y, m, d = value.year, value.month, value.day
            elif len(s) == 4 and s.isdigit():
                y, m, d = int(s), 1, 1
            elif len(s) == 7 and s[4] == "-":
                y, m, d = int(s[:4]), int(s[5:]), 1
            elif "/" in s:
                dd, mm, yy = s.split("/")
                y, m, d = int(yy) if len(yy) != 2 else 2000 + int(yy), int(mm), int(dd)
            else:
                return ""
            if not 1980 <= y < upper_year:
                return ""
        else:
            raise ValueError("Conversor não reconhecido")
        return date(y, m, d).isoformat()
    except (ValueError, TypeError, AttributeError, OverflowError):
        return ""


def r_date(value, embargo=False):
    """Formas previstas no R; sem adivinhar mês/dia de números ambíguos."""
    s = text(value).strip()
    if not s:
        return None
    if embargo:
        try:
            return datetime.strptime(s, "%d/%m/%Y")
        except ValueError:
            return None
    for pattern, order in [(r"(\d{1,2})/(\d{1,2})/(\d{4})", (3, 2, 1)),
                           (r"(\d{1,2})-(\d{1,2})-(\d{4})", (3, 2, 1)),
                           (r"(\d{4})-(\d{1,2})-(\d{1,2})", (1, 2, 3))]:
        match = re.search(pattern, s)
        if match:
            try:
                return datetime(*(int(match.group(i)) for i in order))
            except ValueError:
                return None
    english = "january february march april may june july august september october november december".split()
    portuguese = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
    for number, (en, pt) in enumerate(zip(english, portuguese), 1):
        match = re.search(rf"(?:{en}|{en[:3]}\.?|{pt})\s+(\d{{1,2}})\s*,?\s*(\d{{4}})", s, re.I)
        match_pt = re.search(rf"(\d{{1,2}})\s+de\s+{pt}\s+de\s+(\d{{4}})", s, re.I)
        match = match or match_pt
        if match:
            try:
                return datetime(int(match[2]), number, int(match[1]))
            except ValueError:
                return None
    return None
