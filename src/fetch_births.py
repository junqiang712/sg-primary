"""全国出生人数与生育率（SingStat Table Builder）。

  M810091  Births And Fertility Rates, Annual      总出生 / 居民出生 / 公民出生 / TFR
  M810761  Resident And Citizen Live-Births By Birth Order, Annual   按胎次（一胎、二胎……）

输出 data/processed/births_national.csv（宽表，一行一年），并附上"对应小一入学年"：
  出生年 Y 的孩子（1 月 2 日到次年 1 月 1 日出生）在 Y+7 年读小一，在 Y+6 年报名。
"""
from __future__ import annotations

import pandas as pd

from common import RAW, log, singstat_table, singstat_to_long, write_csv

SERIES = {
    ("M810091", "Total Live-Births"): "births_total",
    ("M810091", "Resident Live-Births"): "births_resident",
    ("M810091", "Citizen Live-Births"): "births_citizen",
    ("M810091", "Total Fertility Rate (TFR)"): "tfr_resident",
    ("M810091", "Crude Birth Rate"): "crude_birth_rate",
    ("M810761", "Resident Live-Births By Birth Order | 1st Order"): "births_resident_1st",
    ("M810761", "Resident Live-Births By Birth Order | 2nd Order"): "births_resident_2nd",
    ("M810761", "Resident Live-Births By Birth Order | 3rd Order"): "births_resident_3rd",
    ("M810761", "Citizen Live-Births By Birth Order | 1st Order"): "births_citizen_1st",
    ("M810761", "Citizen Live-Births By Birth Order | 2nd Order"): "births_citizen_2nd",
}


def main(refresh: bool = False):
    frames = []
    for tid in sorted({t for t, _ in SERIES}):
        df = singstat_to_long(singstat_table(tid, RAW / "singstat" / f"{tid}.json", refresh=refresh))
        df["table"] = tid
        frames.append(df)
    long = pd.concat(frames)
    out = None
    for (tid, series), col in SERIES.items():
        s = long[(long.table == tid) & (long.series == series)][["key", "value"]]
        if s.empty:
            log.warning("找不到序列 %s / %s", tid, series)
            continue
        s = s.rename(columns={"key": "birth_year", "value": col})
        s["birth_year"] = s["birth_year"].astype(int)
        out = s if out is None else out.merge(s, on="birth_year", how="outer")
    out = out.sort_values("birth_year")
    out["p1_year"] = out["birth_year"] + 7
    out["registration_year"] = out["birth_year"] + 6
    # 二胎及以上占比：二胎以上家庭多数走 Phase 1（兄姐在校），影响后面阶段的剩余学位
    if {"births_citizen", "births_citizen_1st"} <= set(out.columns):
        out["share_citizen_not_first"] = 1 - out["births_citizen_1st"] / out["births_citizen"]
    write_csv(out, "births_national.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
