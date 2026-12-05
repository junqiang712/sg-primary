"""小学基本信息 + 坐标 + 校园边界。

来源：
  1) sgschooling /api/v1/schools-geospatial.json：每所学校的经纬度和校园边界多边形
     （MOE 计算 1km/2km 是从"校园边界"量起，所以边界比中心点更准）
  2) data.gov.sg 「General information of schools」(MOE)：学校类型、SAP、自主学校、性别、区域等

两者按邮编匹配。
输出：
  data/processed/schools.csv
  data/processed/school_boundaries.geojson
"""
from __future__ import annotations

import json

import pandas as pd

from common import PROCESSED, RAW, datagov_download, download, log, write_csv

GEO_URL = "https://sgschooling.com/api/v1/schools-geospatial.json"
MOE_DIR_ID = "d_688b934f82c1059ed0a6993d2a829089"


def main(refresh: bool = False):
    geo_path = download(GEO_URL, RAW / "sgschooling" / "schools-geospatial.json", refresh=refresh)
    geo = json.loads(geo_path.read_text())

    rows, feats = [], []
    for slug, g in geo.items():
        rows.append({
            "slug": slug,
            "address": g.get("address"),
            "postal_code": str(g.get("postalCode") or "").zfill(6),
            "lat": g.get("latitude"),
            "lon": g.get("longitude"),
            "has_boundary": bool(g.get("campusBoundary")),
        })
        if g.get("campusBoundary"):
            feats.append({"type": "Feature", "properties": {"slug": slug}, "geometry": g["campusBoundary"]})
    geo_df = pd.DataFrame(rows)
    (PROCESSED / "school_boundaries.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": feats}))
    log.info("学校坐标 %d 所，其中 %d 所有校园边界", len(geo_df), len(feats))

    moe_path = datagov_download(MOE_DIR_ID, RAW / "moe" / "general_information_of_schools.csv", refresh=refresh)
    moe = pd.read_csv(moe_path, dtype=str)
    lvl = moe["mainlevel_code"].str.upper()
    moe = moe[(lvl == "PRIMARY") | lvl.str.contains(r"MIXED LEVEL.*\(P1", regex=True)].copy()
    moe["postal_code"] = moe["postal_code"].str.strip().str.zfill(6)
    keep = ["school_name", "postal_code", "dgp_code", "zone_code", "type_code", "nature_code",
            "session_code", "mainlevel_code", "sap_ind", "autonomous_ind", "gifted_ind", "ip_ind",
            "mothertongue1_code", "mothertongue2_code", "mothertongue3_code", "mrt_desc"]
    moe = moe[keep].drop_duplicates("postal_code")

    df = geo_df.merge(moe, on="postal_code", how="left")

    # 邮编对不上（学校搬迁等）时，用"名字"兜底匹配：slug 的每个词都出现在 MOE 校名里
    def norm(s: str) -> str:
        return " ".join("".join(ch if ch.isalnum() else " " for ch in s.lower()).split())

    moe_norm = {norm(n): i for i, n in moe["school_name"].items()}
    for idx in df.index[df["school_name"].isna()]:
        words = df.at[idx, "slug"].split("-")
        cands = [i for n, i in moe_norm.items() if all(w in n.split() for w in words)]
        if len(cands) == 1:
            for c in keep:
                if c != "postal_code":
                    df.at[idx, c] = moe.at[cands[0], c]
            log.info("名字兜底匹配：%s → %s", df.at[idx, "slug"], moe.at[cands[0], "school_name"])

    # 只保留在小一历史数据中出现过的学校（过滤掉 sgschooling 里的中学 / JC）
    hist_path = PROCESSED / "p1_school_year.csv"
    if hist_path.exists():
        hist = pd.read_csv(hist_path, usecols=["slug", "year", "school", "area"])
        last = hist.sort_values("year").groupby("slug").agg(
            school_short=("school", "last"), area=("area", "last"),
            first_p1_year=("year", "min"), last_p1_year=("year", "max")).reset_index()
        df = last.merge(df, on="slug", how="left")
        miss = df[df["lat"].isna()]
        if len(miss):
            log.warning("%d 所学校缺坐标（多为已合并/关闭的学校）：%s", len(miss), ", ".join(miss.slug[:15]))

    # 政策标记
    tt = pd.read_csv(PROCESSED.parent / "manual" / "two_track_schools_2027.csv")
    df["two_track_from_2027"] = df["slug"].isin(tt["slug"]).astype(int)
    unmatched = df["school_name"].isna() & df["lat"].notna()
    if unmatched.any():
        log.warning("%d 所学校在 MOE 名录中按邮编没匹配上：%s", unmatched.sum(), ", ".join(df.loc[unmatched, "slug"][:15]))
    write_csv(df, "schools.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
