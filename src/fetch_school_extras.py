"""学校补充属性 + 组屋转售价格（data.gov.sg）。

学校合集（MOE School Directory and Information）：
  CCA、MOE 项目（如双文化 / 英才）、学校特色项目 ALP/LLP、开设科目
全国性：小学教师数、小学各年级入学人数（全国层面）
组屋转售价格（2017 年至今）：学校周边"名校溢价"和成交量的代理变量

输出：
  data/processed/school_cca.csv / school_moe_programmes.csv / school_distinctive_programmes.csv / school_subjects.csv
  data/processed/school_extras_summary.csv     每校一行的汇总特征（CCA 数、是否有 ALP/LLP 等）
  data/processed/primary_teachers_national.csv / primary_enrolment_national.csv
  data/processed/hdb_resale.csv                 转售成交（含门牌和街道，可接到 hdb_blocks 拿坐标）
"""
from __future__ import annotations

import time

import pandas as pd

from common import RAW, datagov_download, log, write_csv

SCHOOL_TABLES = {
    "school_cca": "d_9aba12b5527843afb0b2e8e4ed6ac6bd",
    "school_moe_programmes": "d_b0697d22a7837a4eddf72efb66a36fc2",
    "school_distinctive_programmes": "d_db1faeea02c646fa3abccfa5aba99214",
    "school_subjects": "d_f1d144e423570c9d84dbc5102c2e664d",
}
NATIONAL = {
    "primary_teachers_national": "d_b09a1596075c5d694af7c23bbef87f53",
    "primary_enrolment_national": "d_46914b1374175b074d7d9c26d53e969c",
    "primary_schools_by_type": "d_217c93afee788f476404c42fe4de0249",
}
RESALE_ID = "d_8b84c4ee58e3cfc0ece0d773c8ca6abc"


def main(refresh: bool = False, resale: bool = True):
    from names import SchoolMatcher
    m = SchoolMatcher()
    tabs = {}
    for name, did in {**SCHOOL_TABLES, **NATIONAL}.items():
        try:
            p = datagov_download(did, RAW / "moe" / f"{name}.csv", refresh=refresh)
        except Exception as e:  # noqa: BLE001
            log.warning("下载 %s 失败：%s", name, str(e)[:100])
            continue
        df = pd.read_csv(p, encoding="utf-8-sig")
        df.columns = [c.strip().lower() for c in df.columns]
        if "school_section" in df.columns:  # 混合学制学校只取小学部
            # 混合学制（P1–S4）的学校只有一个合并的 section，也保留（CCA 数会含中学部，略偏多）
            df = df[df["school_section"].astype(str).str.upper().str.contains(r"PRIMARY|MIXED LEVEL \(P1")]
        if "school_name" in df.columns:
            df["slug"] = df["school_name"].map(m)
            df = df[df["slug"].notna()]  # 只保留小学
        tabs[name] = df
        write_csv(df, f"{name}.csv")
        time.sleep(2)

    # 每校汇总
    sch = pd.read_csv(RAW.parent / "processed" / "schools.csv", usecols=["slug"])
    if "school_cca" in tabs and "slug" in tabs["school_cca"]:
        c = tabs["school_cca"]
        sch = sch.merge(c.groupby("slug").size().rename("n_cca").reset_index(), on="slug", how="left")
    if "school_moe_programmes" in tabs and "slug" in tabs["school_moe_programmes"]:
        p = tabs["school_moe_programmes"]
        col = next((x for x in p.columns if "programme" in x.lower() and x != "slug"), None)
        if col:
            sch = sch.merge(p.groupby("slug")[col].apply(lambda s: "; ".join(sorted(set(map(str, s)))))
                            .rename("moe_programmes").reset_index(), on="slug", how="left")
    if "school_distinctive_programmes" in tabs and "slug" in tabs["school_distinctive_programmes"]:
        d = tabs["school_distinctive_programmes"]
        for k in ("alp", "llp"):
            cols = [x for x in d.columns if x.lower().startswith(k)]
            if cols:
                sch = sch.merge(d.groupby("slug")[cols[0]].first().notna().astype(int).rename(f"has_{k}").reset_index(),
                                on="slug", how="left")
    write_csv(sch, "school_extras_summary.csv")

    if resale:
        try:
            p = datagov_download(RESALE_ID, RAW / "hdb" / "resale_2017_onwards.csv", refresh=refresh)
            df = pd.read_csv(p, dtype={"block": str})
            df["block"] = df["block"].str.strip().str.upper()
            df["street_name"] = df["street_name"].str.strip().str.upper()
            write_csv(df, "hdb_resale.csv")
        except Exception as e:  # noqa: BLE001
            log.warning("转售价格下载失败：%s", str(e)[:100])


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--no-resale", action="store_true")
    a = ap.parse_args()
    main(a.refresh, resale=not a.no_resale)
