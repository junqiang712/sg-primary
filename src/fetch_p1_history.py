"""抓取历年（2009 至今）小一注册各校、各阶段的学位、报名、录取和抽签情况。

数据来源：sgschooling.com 的年度汇总页（整理自 MOE 每年公布的数据）。
注意：这是第三方网站，不是 MOE 官方；关键数字建议抽查 MOE 页面核对。

输出：
  data/processed/p1_phase_history.csv   长表，一行 = 学校 × 年份 × 阶段
  data/processed/p1_school_year.csv     宽表，一行 = 学校 × 年份
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import time

import numpy as np
import pandas as pd
from bs4 import BeautifulSoup

from common import RAW, download, log, write_csv

BASE = "https://sgschooling.com/year/{year}/"
FIRST_YEAR = 2009

PHASE_MAP = {
    "Phase 1": "1",
    "2A": "2A",
    "2A(1)": "2A1",
    "2A(2)": "2A2",
    "2B": "2B",
    "2C": "2C",
    "2C(S)": "2CS",
    "3": "3",
}

# 抽签分组代码 → (身份, 距离档)
GROUP_RE = re.compile(r"^(SC|PR)\s*(<1|1-2|>2|<2)?")
DIST_MAP = {"<1": "<1km", "1-2": "1-2km", ">2": ">2km", "<2": "<2km", None: "all"}


def to_int(x: str):
    x = (x or "").strip().replace(",", "")
    return int(x) if re.fullmatch(r"-?\d+", x) else None


def parse_taken_cell(td) -> dict:
    """录取格里可能带抽签标记，例如 '52 SC<1 74/52' + tooltip。"""
    out = {"taken": None, "ballot_code": None, "ballot_desc": None,
           "ballot_applicants": None, "ballot_vacancies": None, "ballot_chance": None}
    span = td.find("span", class_="tt")
    if span is not None:
        out["ballot_code"] = span.get("data-tt-title") or span.get_text(strip=True)
        tt = span.get("data-tt") or ""
        out["ballot_desc"] = tt.split("\n")[0].strip()
        m = re.search(r"Applicants:\s*(\d+)", tt)
        out["ballot_applicants"] = int(m.group(1)) if m else None
        m = re.search(r"Vacancies:\s*(\d+)", tt)
        out["ballot_vacancies"] = int(m.group(1)) if m else None
        m = re.search(r"Ballot Chance:\s*(\d+)%", tt)
        out["ballot_chance"] = int(m.group(1)) / 100 if m else None
    first = td.find(string=True, recursive=False) or td.get_text(" ", strip=True)
    m = re.match(r"\s*(-?\d+)", str(first))
    out["taken"] = int(m.group(1)) if m else None
    if out["ballot_applicants"] is None:  # 没有 tooltip 时尝试从 '74/52' 文本解析
        m = re.search(r"(\d+)\s*/\s*(\d+)", td.get_text(" ", strip=True))
        if m and out["ballot_code"]:
            out["ballot_applicants"], out["ballot_vacancies"] = int(m.group(1)), int(m.group(2))
    return out


def parse_year(html: str, year: int) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    table = None
    for t in soup.find_all("table"):
        heads = [th.get_text(strip=True) for th in t.find_all("th")]
        if heads and heads[0] == "School" and "Total Vacancy" not in heads:
            table = t
            break
    if table is None:
        raise ValueError(f"{year} 年页面找不到主表格")
    heads = [th.get_text(strip=True) for th in table.find_all("th")]
    phases = [PHASE_MAP.get(h, h) for h in heads[1:]]

    rows, cur = [], None
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        a = tds[0].find("a")
        if a is not None:  # 学校标题行
            cur = {
                "school": a.get_text(strip=True),
                "slug": a["href"].rstrip("/").split("/")[-1],
                "area": a.get("data-area"),
                "total_vacancy": None,
                "metrics": {},
            }
            rows.append(cur)
            continue
        if cur is None:
            continue
        label = tds[0].get_text(" ", strip=True)
        m = re.search(r"Vacancy\s*\((\d+)\)", label)
        if m:
            cur["total_vacancy"] = int(m.group(1))
            cur["metrics"]["vacancy"] = [to_int(td.get_text(" ", strip=True)) for td in tds[1:]]
        elif "Applied" in label:
            cur["metrics"]["applied"] = [to_int(td.get_text(" ", strip=True)) for td in tds[1:]]
        elif "Taken" in label:
            cur["metrics"]["taken"] = [parse_taken_cell(td) for td in tds[1:]]

    out = []
    for r in rows:
        vac = r["metrics"].get("vacancy", [None] * len(phases))
        app = r["metrics"].get("applied", [None] * len(phases))
        tak = r["metrics"].get("taken", [{}] * len(phases))
        for i, ph in enumerate(phases):
            t = tak[i] if i < len(tak) else {}
            code = t.get("ballot_code")
            gm = GROUP_RE.match(code or "")
            out.append({
                "year": year,
                "school": r["school"],
                "slug": r["slug"],
                "area": r["area"],
                "total_vacancy": r["total_vacancy"],
                "phase": ph,
                "vacancy": vac[i] if i < len(vac) else None,
                "applied": app[i] if i < len(app) else None,
                "taken": t.get("taken"),
                "ballot_code": code,
                "ballot_citizenship": gm.group(1) if gm else None,
                "ballot_distance": DIST_MAP.get(gm.group(2)) if gm else None,
                "ballot_desc": t.get("ballot_desc"),
                "ballot_applicants": t.get("ballot_applicants"),
                "ballot_vacancies": t.get("ballot_vacancies"),
                "ballot_chance": t.get("ballot_chance"),
            })
    return out


def add_qa_flags(long: pd.DataFrame) -> pd.DataFrame:
    """给可疑行打标记（不删除，保留原样，训练时按标记过滤）。

    taken_gt_applied   录取 > 报名。2011–2013 年的 2C(S) 大量出现，推测来源把后续阶段录取也算进去了
    pr_cap_ballot      永久居民抽签但报名 ≤ 学位：是 PR 名额上限触发的，属真实情况，模拟器未建模
    total_mismatch     全年各阶段录取合计超过总学位 15% 以上（如 Oasis 2017 列错位），整校整年标记
    """
    long = long.copy()
    flags = pd.Series("", index=long.index)
    for c in ("vacancy", "applied", "taken"):  # 来源偶有负数（如 West Spring 2015 2A2 = -1），置空
        m = long[c] < 0
        flags[m] += "negative_value;"
        long.loc[m, c] = np.nan
    m = long["taken"] > long["applied"]
    flags[m] += "taken_gt_applied;"
    m = long["ballot_code"].astype(str).str.startswith("PR") & (long["applied"] <= long["vacancy"])
    flags[m] += "pr_cap_ballot;"
    main_ph = long["phase"].isin(["1", "2A", "2A1", "2A2", "2B", "2C", "2CS"])
    tot = long[main_ph].groupby(["year", "slug"])["taken"].sum()
    cap = long.groupby(["year", "slug"])["total_vacancy"].first()
    bad = (tot > cap * 1.15)
    bad_keys = set(bad[bad].index)
    m = pd.Series([k in bad_keys for k in zip(long["year"], long["slug"])], index=long.index)
    flags[m] += "total_mismatch;"
    long["qa_flag"] = flags.str.rstrip(";").replace("", pd.NA)
    if bad_keys:
        log.warning("录取合计远超总学位（来源数据错位），已标记：%s", sorted(bad_keys))
    return long


def build_wide(long: pd.DataFrame) -> pd.DataFrame:
    """每校每年一行：各阶段 vacancy/applied/taken + 2C 抽签信息 + 超额比。"""
    piv = long.pivot_table(index=["year", "slug"], columns="phase",
                           values=["vacancy", "applied", "taken"], aggfunc="first")
    piv.columns = [f"{m}_{p}" for m, p in piv.columns]
    piv = piv.reset_index()
    meta = long.groupby(["year", "slug"]).agg(school=("school", "first"), area=("area", "first"),
                                              total_vacancy=("total_vacancy", "first")).reset_index()
    wide = meta.merge(piv, on=["year", "slug"], how="left")

    # 2A(1)+2A(2) 合并为 2A，方便和 2022 年后的口径比较
    for m in ("vacancy", "applied", "taken"):
        if f"{m}_2A" not in wide:
            wide[f"{m}_2A"] = pd.NA
        both = wide[[c for c in (f"{m}_2A1", f"{m}_2A2") if c in wide]]
        if not both.empty:
            wide[f"{m}_2A"] = wide[f"{m}_2A"].fillna(both.sum(axis=1, min_count=1))

    b = long[long["phase"].isin(["2B", "2C"])].copy()
    for ph in ("2B", "2C"):
        s = b[b["phase"] == ph].set_index(["year", "slug"])
        add = s[["ballot_code", "ballot_citizenship", "ballot_distance", "ballot_applicants",
                 "ballot_vacancies", "ballot_chance"]].add_prefix(f"p{ph}_")
        wide = wide.merge(add.reset_index(), on=["year", "slug"], how="left")

    wide["ratio_2C"] = wide["applied_2C"] / wide["vacancy_2C"].where(wide["vacancy_2C"] > 0)
    wide["ballot_2C"] = (wide["applied_2C"] > wide["vacancy_2C"]).astype("Int64")
    wide["ratio_2B"] = wide["applied_2B"] / wide["vacancy_2B"].where(wide["vacancy_2B"] > 0)
    wide["ballot_2B"] = (wide["applied_2B"] > wide["vacancy_2B"]).astype("Int64")
    # 2B / 2C 标签是否可信（2C(S) 的问题不影响这两个标签）
    q = long[long["phase"].isin(["2B", "2C"])]
    badq = q[q["qa_flag"].fillna("").str.contains("taken_gt_applied|total_mismatch")]
    bad = set(zip(badq["year"], badq["slug"]))
    wide["label_ok"] = [(y, s) not in bad for y, s in zip(wide["year"], wide["slug"])]
    prc = long[(long["phase"] == "2C") & long["qa_flag"].fillna("").str.contains("pr_cap")]
    wide["pr_cap_2C"] = [(y, s) in set(zip(prc["year"], prc["slug"])) for y, s in zip(wide["year"], wide["slug"])]
    return wide.sort_values(["slug", "year"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-year", type=int, default=FIRST_YEAR)
    ap.add_argument("--to-year", type=int, default=dt.date.today().year)
    ap.add_argument("--refresh", action="store_true", help="重新下载（默认使用缓存）")
    args = ap.parse_args()

    all_rows = []
    for y in range(args.from_year, args.to_year + 1):
        dest = RAW / "sgschooling" / f"year_{y}.html"
        try:
            # 当年数据报名期间会变化，最新一年默认刷新
            download(BASE.format(year=y), dest, refresh=args.refresh or y == args.to_year)
        except Exception as e:  # noqa: BLE001
            log.warning("%d 年下载失败：%s", y, e)
            continue
        rows = parse_year(dest.read_text(encoding="utf-8"), y)
        log.info("%d 年：%d 所学校", y, len({r['slug'] for r in rows}))
        all_rows += rows
        time.sleep(1.0)  # 礼貌抓取

    long = add_qa_flags(pd.DataFrame(all_rows))
    write_csv(long, "p1_phase_history.csv")
    write_csv(build_wide(long), "p1_school_year.csv")


if __name__ == "__main__":
    main()
