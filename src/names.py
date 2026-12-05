"""学校名称 → slug（统一主键）。

不同来源写法不同：'Anglo-Chinese School (Junior)' / 'ANGLO-CHINESE SCHOOL (JUNIOR)' / 'Anglo-Chinese (Junior)'。
同时要避免把中学错配成小学（如 'Gan Eng Seng School' 是中学，'Gan Eng Seng Primary School' 才是小学）。

规则：
  1) 先用"完整名字"精确匹配（来源：MOE 名录里的小学官方名、sgschooling 短名 + Primary [School]、别名表）
  2) 精确不中时，只有名字里含 Primary / Junior 才允许去掉 Primary/School 等词宽松匹配
  3) 名字含 Secondary / Independent / College 等一律不匹配
"""
from __future__ import annotations

import re
import unicodedata

import pandas as pd

from common import PROCESSED

STOP = {"primary", "school", "the", "pri", "sch", "ps"}
NON_PRIMARY = re.compile(r"secondary|independent|college|barker road|integrated|specialised|polytechnic", re.I)
ALIASES = {
    "st andrews junior": "st-andrew-junior",
    "st andrews junior school": "st-andrew-junior",
    "chij primary toa payoh": "chij-toa-payoh",
    "maris stella high": "maris-stella-high",
    "catholic high": "catholic-high",
    "st josephs institution junior": "st-joseph-institution-junior",
    "sji junior": "st-joseph-institution-junior",
    "acs junior": "anglo-chinese-junior",
    "acs primary": "anglo-chinese-primary",
}


def norm(s: str, drop_stop: bool = False) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = s.lower().replace("'", "").replace("’", "").replace(".", " ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    toks = s.split()
    if drop_stop:
        toks = [t for t in toks if t not in STOP]
    return " ".join(toks)


class SchoolMatcher:
    def __init__(self):
        sch = pd.read_csv(PROCESSED / "schools.csv", dtype=str)
        hist = pd.read_csv(PROCESSED / "p1_school_year.csv", usecols=["slug", "school"], dtype=str).drop_duplicates()
        self.exact: dict[str, str] = {}
        self.loose: dict[str, str] = {}

        def add(name, slug):
            self.exact.setdefault(norm(name), slug)
            self.loose.setdefault(norm(name, drop_stop=True), slug)

        for _, r in sch.dropna(subset=["school_name"]).iterrows():
            add(r["school_name"], r["slug"])
        for _, r in hist.iterrows():
            add(r["school"] + " Primary School", r["slug"])
            add(r["school"] + " Primary", r["slug"])
            self.exact.setdefault(norm(r["school"]), r["slug"])
        for k, v in ALIASES.items():
            self.exact[norm(k)] = v

    def __call__(self, name) -> str | None:
        if not isinstance(name, str) or not name.strip():
            return None
        if NON_PRIMARY.search(name):
            return None
        n = norm(name)
        if n in self.exact:
            return self.exact[n]
        if re.search(r"primary|junior", name, re.I):
            for cand in (name, re.sub(r"\(.*?\)", " ", name)):
                k = norm(cand, drop_stop=True)
                if k in self.loose:
                    return self.loose[k]
        return None
