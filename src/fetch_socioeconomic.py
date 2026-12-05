"""就业、收入、住房类型（按规划区）+ 全国就业指标。

都来自 data.gov.sg（SingStat 的人口普查 2020 / 住户调查 GHS 2025 / MOM）。
这些是片区层面的"背景特征"，用来刻画学校周边家庭的经济状况。

输出：data/processed/socio_<name>.csv（规划区 × 类别，长表）
      data/processed/labour_national.csv
"""
from __future__ import annotations

import re
import time

import pandas as pd

from common import RAW, datagov_download, log, write_csv

PLANNING_AREA_TABLES = {
    # GHS 2025（最新）
    "hh_income_work_ghs2025": "d_f399acf41f283bc8d666880f31fe1d84",       # 住户月收入（工作收入）
    "emp_income_ghs2025": "d_f5d193789678d799171f08c5e675f219",           # 在职居民月收入（居住地）
    "labour_force_ghs2025": "d_b62044d14a936c751462233bda9b3fbf",         # 劳动力状况（居住地）
    "occupation_ghs2025": "d_8674fb5bcf9858540ad7883fe6d578a0",           # 职业（居住地）
    "qualification_ghs2025": "d_6ba57fb4cc8505f555cdfa04fa4466f2",        # 学历（居住地）
    "hh_dwelling_ghs2025": "d_99563a5fc4623bc0cb8b52951ae7e777",          # 住户住房类型
    # Census 2020（作对照，便于看变化）
    "hh_income_work_c2020": "d_4e150bbd35c3145ea43019212c7b46c2",
    "hh_dwelling_c2020": "d_388f9c61f437a588b47b008a012d13fa",
    "qualification_c2020": "d_90215b2256c68fe94a058cb931d29591",
}

NATIONAL_TABLES = {
    "unemployment_resident_annual": "d_b0fb18418204a0a11930ce44edc34775",
    "unemployment_overall_annual": "d_80effd26c9ca5755a7ff0598fe2e0be6",
}


def tidy_census_table(df: pd.DataFrame) -> pd.DataFrame:
    """普查/住户调查表通常是宽表：第一列是规划区（含 Total），后面每列是一个类别。
    转为长表 planning_area, category, value。"""
    first = df.columns[0]
    long = df.melt(id_vars=[first], var_name="category", value_name="value").rename(columns={first: "planning_area"})
    long["value"] = pd.to_numeric(long["value"].astype(str).str.replace(",", "").replace({"-": "0", "na": None}),
                                  errors="coerce")
    long["planning_area"] = long["planning_area"].astype(str).str.strip()
    # 去掉 "Total"、地区小计等汇总行（规划区名一般不含 "Total"）
    long = long[~long["planning_area"].str.contains(r"^Total|Total$", regex=True)]
    return long


def main(refresh: bool = False):
    for name, did in PLANNING_AREA_TABLES.items():
        try:
            p = datagov_download(did, RAW / "socio" / f"{name}.csv", refresh=refresh)
        except Exception as e:  # noqa: BLE001
            log.warning("下载 %s 失败：%s（稍后重跑即可，已下载的会走缓存）", name, e)
            continue
        df = pd.read_csv(p, encoding="utf-8-sig")
        out = tidy_census_table(df)
        out["source"] = re.sub(r".*_", "", name)
        write_csv(out, f"socio_{name}.csv")
        time.sleep(2)

    frames = []
    for name, did in NATIONAL_TABLES.items():
        try:
            p = datagov_download(did, RAW / "socio" / f"{name}.csv", refresh=refresh)
        except Exception as e:  # noqa: BLE001
            log.warning("下载 %s 失败：%s", name, e)
            continue
        df = pd.read_csv(p, encoding="utf-8-sig")
        df["table"] = name
        frames.append(df)
        time.sleep(2)
    if frames:
        write_csv(pd.concat(frames, ignore_index=True), "labour_national.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
