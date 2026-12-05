"""学校周边"住宅细节"：私宅地块、在建组屋、组屋出租记录。

为什么需要：SingStat 只公布"每个小区有多少儿童、住什么类型的房子"，不告诉你儿童具体住哪栋楼。
组屋我们已经精确到楼栋（hdb_blocks.csv）；私宅原先只能按小区面积平均分，误差大。
这里用 URA 总体规划的土地用途图层，把公寓和有地住宅精确到"地块"，再按地块的可建面积分配儿童。

来源（data.gov.sg，都不需要 token）：
  Master Plan 2025 Land Use Layer     每块用地的用途和容积率（GPR）；LND = 有地住宅
  HDB Under Construction Buildings    在建组屋楼栋（未来 2–4 年的新增需求）
  Renting Out of Flats from Jan 2021  每一笔组屋整套出租：月份、门牌、街道、户型、租金

输出：
  data/processed/res_parcels.csv          住宅地块：中心点、所在小区、类型（condo / landed / hdb）、面积、GPR、可建面积
  data/processed/hdb_under_construction.csv  在建组屋：中心点、所在小区、估算户数
  data/processed/hdb_rentals.csv          组屋出租记录（已接上楼栋坐标）
"""
from __future__ import annotations

import json
from collections import defaultdict

import numpy as np
import pandas as pd

from common import PROCESSED, RAW, datagov_download, log, write_csv
from geo import assign_polygons, centroid, load_features, points_in_polygon, rings_of, to_xy

LANDUSE_ID = "d_a8c3546b26712e35021f3a681d0353ae"
HDB_UC_ID = "d_e4aaf26891bfe398666f7a96fe81a972"
RENT_ID = "d_c9f57187485a850908655db0e8cfe651"

RES_LU = {"RESIDENTIAL", "RESIDENTIAL WITH COMMERCIAL AT 1ST STOREY", "RESIDENTIAL / INSTITUTION",
          "COMMERCIAL & RESIDENTIAL"}


def _gpr(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return np.nan


def build_parcels(refresh: bool) -> pd.DataFrame:
    p = datagov_download(LANDUSE_ID, RAW / "landuse" / "mp2025_land_use.geojson", refresh=refresh)
    feats = [f for f in json.loads(p.read_text())["features"] if f["properties"].get("LU_DESC") in RES_LU]
    rows = []
    for i, f in enumerate(feats):
        pr = f["properties"]
        lon, lat = centroid(f["geometry"])
        rows.append({"pid": i, "lu_desc": pr["LU_DESC"], "gpr_raw": pr.get("GPR"), "gpr": _gpr(pr.get("GPR")),
                     "area_m2": pr.get("SHAPE.AREA") or 0.0, "lon": lon, "lat": lat})
    df = pd.DataFrame(rows)
    n0 = len(df)
    df = df[df["area_m2"] >= 20].reset_index(drop=True)  # < 20 m² 的是边界碎片，不是真实地块
    feats = [feats[i] for i in df["pid"]]  # 保留原 pid（OneMap 缓存按 pid 存），只让 feats 与行对齐
    log.info("去掉 %d 块面积 < 20 m² 的碎片地块", n0 - len(df))
    # 有地住宅：GPR 标 LND；或低容积率（≤1.4）的小地块（排屋 / 半独立式）；EVA = 有地住宅的高度控制区
    df["kind"] = np.where((df["gpr_raw"] == "LND") | (df["gpr_raw"] == "EVA") |
                          ((df["gpr"] <= 1.4) & (df["area_m2"] < 1500)), "landed", "nonlanded")

    # 非有地地块里包含组屋楼栋的 → 组屋地块（不参与私宅分配）
    hdb = pd.read_csv(PROCESSED / "hdb_blocks.csv")
    hdb = hdb[hdb["lat"].notna()]
    uc = pd.read_csv(PROCESSED / "hdb_under_construction.csv") if (PROCESSED / "hdb_under_construction.csv").exists() else None
    pts = pd.concat([hdb[["lon", "lat"]], uc[["lon", "lat"]] if uc is not None else None])
    hx, hy = to_xy(pts["lon"].values, pts["lat"].values)
    cell = 300.0
    bins = defaultdict(list)
    for j, (a, b) in enumerate(zip((hx // cell).astype(int), (hy // cell).astype(int))):
        bins[(a, b)].append(j)
    is_hdb = np.zeros(len(df), dtype=bool)
    for i in np.where(df["kind"] == "nonlanded")[0]:
        geom = feats[i]["geometry"]
        allp = np.vstack([r[0] for r in rings_of(geom)])
        x, y = to_xy(allp[:, 0], allp[:, 1])
        cand = [j for a in range(int(x.min() // cell), int(x.max() // cell) + 1)
                for b in range(int(y.min() // cell), int(y.max() // cell) + 1) for j in bins.get((a, b), [])]
        if cand and points_in_polygon(hx[cand], hy[cand], geom).any():
            is_hdb[i] = True
    df.loc[is_hdb, "kind"] = "hdb"
    df.loc[df["kind"] == "nonlanded", "kind"] = "condo"
    # SDP（特别详细规划区）没有统一容积率；大块的多是成片有地住宅区（如 Hillcrest）或尚未开发的新镇，
    # 按"有地、按面积"处理，避免几十万平米 × 默认容积率吞掉整个小区的公寓儿童
    df.loc[(df["kind"] == "condo") & (df["gpr_raw"] == "SDP") & (df["area_m2"] >= 20000), "kind"] = "landed"
    # 可建面积：公寓 = 面积 × GPR（缺 GPR 用 2.1）；有地 = 地块面积
    df["floor_cap_m2"] = np.where(df["kind"] == "condo", df["area_m2"] * df["gpr"].fillna(2.1), df["area_m2"])

    sz = load_features(RAW / "boundaries" / "mp2019_subzone.geojson")
    df["subzone"] = assign_polygons(df["lon"].values, df["lat"].values, sz, lambda p: p["SUBZONE_N"])
    log.info("住宅地块：%s", df["kind"].value_counts().to_dict())
    return df


def build_under_construction(refresh: bool) -> pd.DataFrame:
    p = datagov_download(HDB_UC_ID, RAW / "hdb" / "hdb_under_construction.geojson", refresh=refresh)
    feats = load_features(p)
    rows = []
    for f in feats:
        pr = f["properties"]
        lon, lat = centroid(f["geometry"])
        rows.append({"blk_no": pr.get("BLK_NO"), "st_cod": pr.get("ST_COD"), "postal_code": str(pr.get("POSTAL_COD") or ""),
                     "footprint_m2": pr.get("SHAPE.AREA") or 0.0, "lon": lon, "lat": lat})
    df = pd.DataFrame(rows).groupby(["blk_no", "st_cod"], as_index=False).agg(
        postal_code=("postal_code", "first"), footprint_m2=("footprint_m2", "sum"), lon=("lon", "mean"), lat=("lat", "mean"))
    # 估算户数：用近年落成组屋的"户数 / 占地面积"中位数
    hdb = pd.read_csv(PROCESSED / "hdb_blocks.csv")
    recent = hdb[(hdb["year_completed"] >= 2018) & (hdb["footprint_m2"] > 0) & (hdb["residential"] == "Y")]
    ratio = float((recent["total_dwelling_units"] / recent["footprint_m2"]).median()) if len(recent) else 0.12
    df["est_units"] = (df["footprint_m2"] * ratio).round()
    sz = load_features(RAW / "boundaries" / "mp2019_subzone.geojson")
    df["subzone"] = assign_polygons(df["lon"].values, df["lat"].values, sz, lambda p: p["SUBZONE_N"])
    log.info("在建组屋 %d 栋，估算 %d 户（每平米占地 %.3f 户）", len(df), df["est_units"].sum(), ratio)
    return df


def build_rentals(refresh: bool) -> pd.DataFrame:
    p = datagov_download(RENT_ID, RAW / "hdb" / "renting_out_of_flats_2021.csv", refresh=refresh)
    r = pd.read_csv(p, dtype={"block": str})
    r["block"] = r["block"].str.strip().str.upper()
    r["street_name"] = r["street_name"].str.strip().str.upper()
    hdb = pd.read_csv(PROCESSED / "hdb_blocks.csv", dtype={"blk_no": str})
    key = hdb.drop_duplicates(["blk_no", "street"]).set_index(["blk_no", "street"])[["lat", "lon", "subzone"]]
    r = r.join(key, on=["block", "street_name"])
    log.info("组屋出租记录 %d 条，接上楼栋坐标 %.1f%%", len(r), 100 * r["lat"].notna().mean())
    return r


def main(refresh: bool = False):
    write_csv(build_under_construction(refresh), "hdb_under_construction.csv")
    write_csv(build_parcels(refresh), "res_parcels.csv")
    write_csv(build_rentals(refresh), "hdb_rentals.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
