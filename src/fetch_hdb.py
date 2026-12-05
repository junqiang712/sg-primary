"""组屋楼栋：位置 + 户数 + 建成年份 + 户型；并标注所在小区（subzone）/ 规划区。

来源（data.gov.sg，HDB 官方）：
  HDB Property Information   每栋楼的户数、户型、建成年份（但没有坐标和邮编）
  HDB Existing Building      每栋楼的轮廓多边形 + 邮编（但街道只有代码 ST_COD）
  Master Plan 2019 Subzone   小区边界

两张 HDB 表没有共同主键，这里用"同一条街上的门牌号集合最相似"自动推断
「街道名 ↔ 街道代码」的对应关系，再按 (门牌号, 街道) 连接。

输出：
  data/processed/hdb_blocks.csv
  data/processed/subzones.csv（小区中心点、面积、所属规划区）
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from common import PROCESSED, RAW, datagov_download, log, write_csv
from geo import assign_polygons, centroid, load_features, rings_of, to_xy

HDB_INFO_ID = "d_17f5382f26140b1fdae0ba2ef6239d2f"
HDB_BLDG_ID = "d_16b157c52ed637edd6ba1232e026258d"
SUBZONE_ID = "d_8594ae9ff96d0c708bc2af633048edfb"
PA_ID = "d_4765db0e87b9c86336792efe8a1f7a66"

FLAT_COLS = ["1room_sold", "2room_sold", "3room_sold", "4room_sold", "5room_sold", "exec_sold",
             "multigen_sold", "studio_apartment_sold", "1room_rental", "2room_rental", "3room_rental",
             "other_room_rental"]


def match_streets(info: pd.DataFrame, bldg: pd.DataFrame) -> dict[str, str]:
    """street(名字) → ST_COD(代码)，用门牌号集合的 Jaccard 相似度贪心匹配。"""
    s_blocks = info.groupby("street")["blk_no"].apply(set).to_dict()
    c_blocks = bldg.groupby("ST_COD")["BLK_NO"].apply(set).to_dict()
    inv = defaultdict(set)
    for c, bl in c_blocks.items():
        for b in bl:
            inv[b].add(c)
    pairs = []
    for s, bl in s_blocks.items():
        cands = set().union(*(inv[b] for b in bl if b in inv)) if bl else set()
        for c in cands:
            inter = len(bl & c_blocks[c])
            j = inter / len(bl | c_blocks[c])
            pairs.append((j, inter, s, c))
    pairs.sort(reverse=True)
    s2c, used = {}, set()
    for j, inter, s, c in pairs:
        if s in s2c or j < 0.2:
            continue
        # 一个代码通常对应一个街道名；但允许极少数缩写变体共享（交集很大时）
        if c in used and j < 0.6:
            continue
        s2c[s] = c
        used.add(c)
    return s2c


def main(refresh: bool = False):
    info = pd.read_csv(datagov_download(HDB_INFO_ID, RAW / "hdb" / "hdb_property_info.csv", refresh=refresh),
                       dtype={"blk_no": str})
    info["blk_no"] = info["blk_no"].str.strip().str.upper()
    info["street"] = info["street"].str.strip().str.upper()

    feats = load_features(datagov_download(HDB_BLDG_ID, RAW / "hdb" / "hdb_existing_building.geojson", refresh=refresh))
    rows = []
    for f in feats:
        p = f["properties"]
        lon, lat = centroid(f["geometry"])
        rows.append({"BLK_NO": str(p.get("BLK_NO", "")).strip().upper(), "ST_COD": p.get("ST_COD"),
                     "postal_code": str(p.get("POSTAL_COD") or "").zfill(6), "lon": lon, "lat": lat,
                     "footprint_m2": p.get("SHAPE.AREA")})
    bldg = pd.DataFrame(rows)
    # 同一栋楼可能有多个多边形（连体楼），按 (门牌, 街道代码) 汇总
    bldg = bldg.groupby(["BLK_NO", "ST_COD"], as_index=False).agg(
        postal_code=("postal_code", "first"), lon=("lon", "mean"), lat=("lat", "mean"),
        footprint_m2=("footprint_m2", "sum"))

    s2c = match_streets(info, bldg)
    info["ST_COD"] = info["street"].map(s2c)
    df = info.merge(bldg, left_on=["blk_no", "ST_COD"], right_on=["BLK_NO", "ST_COD"], how="left")
    res = df["residential"].eq("Y")
    rate = df.loc[res, "lat"].notna().mean()
    log.info("住宅楼栋匹配到坐标：%.1f%%（%d / %d）", rate * 100, df.loc[res, "lat"].notna().sum(), res.sum())
    miss_units = df.loc[res & df["lat"].isna(), "total_dwelling_units"].sum()
    log.info("未匹配楼栋涉及住户 %d（占住宅总户数 %.1f%%）", miss_units,
             100 * miss_units / df.loc[res, "total_dwelling_units"].sum())

    # 小区 / 规划区
    sz_path = datagov_download(SUBZONE_ID, RAW / "boundaries" / "mp2019_subzone.geojson", refresh=refresh)
    datagov_download(PA_ID, RAW / "boundaries" / "mp2019_planning_area.geojson", refresh=refresh)
    sz_feats = load_features(sz_path)
    ok = df["lat"].notna()
    df.loc[ok, "subzone"] = assign_polygons(df.loc[ok, "lon"], df.loc[ok, "lat"], sz_feats,
                                            lambda p: p["SUBZONE_N"])
    sz_meta = []
    for f in sz_feats:
        p = f["properties"]
        lon, lat = centroid(f["geometry"])
        area = 0.0
        for poly in rings_of(f["geometry"]):
            for k, r in enumerate(poly):
                x, y = to_xy(r[:, 0], r[:, 1])
                a = abs((x[:-1] * y[1:] - x[1:] * y[:-1]).sum() / 2)
                area += -a if k else a
        sz_meta.append({"subzone": p["SUBZONE_N"], "subzone_code": p["SUBZONE_C"], "planning_area": p["PLN_AREA_N"],
                        "region": p["REGION_N"], "lon": lon, "lat": lat, "area_km2": area / 1e6})
    sz_meta = pd.DataFrame(sz_meta)
    write_csv(sz_meta, "subzones.csv")
    df = df.merge(sz_meta[["subzone", "planning_area"]], on="subzone", how="left")

    keep = (["blk_no", "street", "ST_COD", "postal_code", "bldg_contract_town", "planning_area", "subzone",
             "lat", "lon", "footprint_m2", "year_completed", "max_floor_lvl", "residential", "total_dwelling_units"] + FLAT_COLS)
    out = df[keep].copy()
    out["units_sold"] = out[[c for c in FLAT_COLS if c.endswith("_sold")]].sum(axis=1)
    out["units_rental"] = out[[c for c in FLAT_COLS if c.endswith("_rental")]].sum(axis=1)
    out["units_4rm_plus"] = out[["4room_sold", "5room_sold", "exec_sold", "multigen_sold"]].sum(axis=1)
    write_csv(out.sort_values(["bldg_contract_town", "street", "blk_no"]), "hdb_blocks.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
