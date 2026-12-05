"""把所有原始数据整合成"学校 × 报名年份"的训练表。

年份约定（全项目统一）：
  reg_year  = 报名年份（MOE / sgschooling / KiasuParents 的"2026 年 P1 注册"= 2026）
  p1_year   = reg_year + 1（入学年）
  birth_year= reg_year - 6（这一届孩子的出生年，1/2 至次年 1/1 出生）

输出：
  data/processed/school_rings_yearly.csv   每校每年：周边 1km / 1–2km 的组屋户数、新落成户数、适龄儿童估计、转售价
  data/processed/train_school_year.csv     训练主表（标签 + 滞后特征 + 周边特征 + 学校属性 + 政策 + 全国出生）
  data/processed/FEATURES.md               字段说明（自动生成）
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from common import MANUAL, PROCESSED, ROOT, log, write_csv
from geo import dist_to_polygon, load_features, points_in_polygon, rings_of, to_xy

R1, R2 = 1000.0, 2000.0
GRID = 100.0  # 网格步长（米），用于把私宅人口按面积分配到距离圈


# ---------------------------------------------------------------- 几何准备

def school_geoms() -> dict[str, dict]:
    sch = pd.read_csv(PROCESSED / "schools.csv")
    geoms = {f["properties"]["slug"]: f["geometry"] for f in load_features(PROCESSED / "school_boundaries.geojson")}
    for _, r in sch.dropna(subset=["lat"]).iterrows():
        if r["slug"] not in geoms:  # 无边界 → 用中心点的极小方块近似
            d = 0.0002
            geoms[r["slug"]] = {"type": "Polygon", "coordinates": [[
                [r.lon - d, r.lat - d], [r.lon + d, r.lat - d], [r.lon + d, r.lat + d], [r.lon - d, r.lat + d], [r.lon - d, r.lat - d]]]}
    return geoms


def subzone_grid() -> pd.DataFrame:
    """每个小区内铺 100m 网格点（用于按面积分配非组屋人口）。"""
    feats = load_features(ROOT / "data/raw/boundaries/mp2019_subzone.geojson")
    rows = []
    for f in feats:
        allpts = np.vstack([p[0] for p in rings_of(f["geometry"])])
        x, y = to_xy(allpts[:, 0], allpts[:, 1])
        gx, gy = np.meshgrid(np.arange(x.min(), x.max() + GRID, GRID), np.arange(y.min(), y.max() + GRID, GRID))
        gx, gy = gx.ravel(), gy.ravel()
        inside = points_in_polygon(gx, gy, f["geometry"])
        if inside.sum() == 0:  # 很小的小区：用质心
            gx, gy, inside = np.array([x.mean()]), np.array([y.mean()]), np.array([True])
        for px, py in zip(gx[inside], gy[inside]):
            rows.append((f["properties"]["SUBZONE_N"], px, py))
    g = pd.DataFrame(rows, columns=["subzone", "x", "y"])
    g["w"] = 1.0 / g.groupby("subzone")["x"].transform("size")
    return g


def ring_weights(points: pd.DataFrame, geoms: dict) -> pd.DataFrame:
    """对每所学校，返回每个点所在的距离档（<1km / 1–2km），只保留 2km 内的点。"""
    out = []
    for slug, g in geoms.items():
        allpts = np.vstack([p[0] for p in rings_of(g)])
        bx, by = to_xy(allpts[:, 0], allpts[:, 1])
        m = ((points["x"] > bx.min() - R2) & (points["x"] < bx.max() + R2) &
             (points["y"] > by.min() - R2) & (points["y"] < by.max() + R2))
        sub = points[m]
        if sub.empty:
            continue
        d = dist_to_polygon(sub["x"].values, sub["y"].values, g)
        keep = d <= R2
        o = sub[keep].copy()
        o["dist"] = d[keep]
        o["ring"] = np.where(o["dist"] <= R1, "r1", "r12")
        o["slug"] = slug
        out.append(o)
    return pd.concat(out, ignore_index=True)


# ---------------------------------------------------------------- 周边特征（逐年）

FAMILY_FLATS = ("4-ROOM", "5-ROOM", "EXECUTIVE")


def dwelling_shares() -> pd.DataFrame:
    """每个小区每年：0–9 岁儿童住组屋 / 公寓 / 有地的比例。HUDC 和"其他"并入公寓。"""
    ad = pd.read_csv(PROCESSED / "pop_subzone_agegrp_dwelling.csv")
    ad = ad[ad["age_group"].isin(["0_to_4", "5_to_9"])].copy()
    ad["subzone"] = ad["sz"].str.upper().str.strip()
    ad["cat"] = np.select([ad["dwelling"].str.startswith("HDB"), ad["dwelling"].eq("Landed Properties")],
                          ["hdb", "landed"], "condo")
    t = ad.groupby(["year", "subzone", "cat"])["pop"].sum().unstack(fill_value=0)
    t = t.div(t.sum(axis=1).where(lambda v: v > 0), axis=0).reset_index()
    t["reg_year"] = t["year"] + 1
    return t


def rental_features(hdb: pd.DataFrame, geoms: dict):
    """学校周边组屋整套出租：报名前一年的出租笔数、家庭户型占比、租金溢价。

    出租记录只有 2021 年起，所以 reg_year ≥ 2022 才有值。用"报名前一个日历年"避免偷看当年。
    """
    r = pd.read_csv(PROCESSED / "hdb_rentals.csv", dtype={"block": str})
    r = r[r["lat"].notna()].copy()
    r["yr"] = r["rent_approval_date"].str[:4].astype(int)
    r["family"] = r["flat_type"].isin(FAMILY_FLATS)
    med = r.groupby(["yr", "town", "flat_type"])["monthly_rent"].transform("median")
    r["rel_rent"] = r["monthly_rent"] / med
    months = r.groupby("yr")["rent_approval_date"].nunique()

    blocks = r.drop_duplicates(["block", "street_name"])[["block", "street_name", "lon", "lat"]].copy()
    blocks["x"], blocks["y"] = to_xy(blocks["lon"], blocks["lat"])
    blocks["rbid"] = np.arange(len(blocks))
    bw = ring_weights(blocks[["rbid", "x", "y"]], geoms).merge(blocks[["rbid", "block", "street_name"]], on="rbid")
    rr = r.merge(bw[["block", "street_name", "slug", "ring", "dist"]], on=["block", "street_name"])

    g = rr.groupby(["slug", "ring", "yr"]).agg(n=("monthly_rent", "size"), fam=("family", "mean"),
                                               rel=("rel_rent", "median")).reset_index()
    g["n_per_month"] = g["n"] / g["yr"].map(months)
    w = g.pivot_table(index=["slug", "yr"], columns="ring", values=["n_per_month", "fam", "rel"])
    w.columns = [{"n_per_month": "rent_n_pm", "fam": "rent_family_share", "rel": "rent_premium"}[a] + f"_{b}"
                 for a, b in w.columns]
    w = w.reset_index()
    for c in [c for c in w if c.startswith("rent_premium")]:
        w[c] = w[c] - 1
    w = w.sort_values(["slug", "yr"])
    for rg in ("r1", "r12"):
        c = f"rent_n_pm_{rg}"
        if c in w:
            w[c] = w[c].fillna(0)
            w[f"{c}_chg"] = w.groupby("slug")[c].pct_change(fill_method=None)
    w["reg_year"] = w["yr"] + 1
    w = w.drop(columns="yr")

    # 出租强度 = 每月出租笔数 / 周边组屋户数（千户）
    last12 = sorted(r["rent_approval_date"].unique())[-12:]
    lst = rr[rr["rent_approval_date"].isin(last12)].groupby(["slug", "block", "street_name"]).agg(
        rentals_12m=("monthly_rent", "size"), median_rent_12m=("monthly_rent", "median")).reset_index()
    return w, lst


def write_nearby_housing(alloc, hdb, uc, ucw, rent_list):
    """每所学校 2km 内的"住宅清单"：组屋逐栋、在建组屋逐栋、公寓逐块地、有地按小区汇总。"""
    ry, hb_k, pk = alloc
    h = hb_k.merge(hdb[["bid", "blk_no", "street", "postal_code", "max_floor_lvl"]], on="bid")
    h = h.merge(rent_list.rename(columns={"block": "blk_no", "street_name": "street"}),
                on=["slug", "blk_no", "street"], how="left")
    h = pd.DataFrame({
        "slug": h["slug"], "kind": "hdb", "name": "BLK " + h["blk_no"] + " " + h["street"],
        "postal_code": h["postal_code"].astype(str).str.zfill(6), "subzone": h["subzone"],
        "dist_m": h["dist"].round(), "ring": h["ring"], "year_completed": h["year_completed"],
        "units": h["total_dwelling_units"], "units_4rm_plus": h["units_4rm_plus"],
        "rentals_12m": h["rentals_12m"].fillna(0).astype(int), "median_rent_12m": h["median_rent_12m"],
        "kids_est": h["kids"].round(2)})
    u = ucw.merge(uc[["uid", "blk_no", "postal_code", "subzone"]], on="uid")
    u = pd.DataFrame({"slug": u["slug"], "kind": "hdb_under_construction", "name": "BLK " + u["blk_no"].astype(str),
                      "postal_code": u["postal_code"].astype(str), "subzone": u["subzone"], "dist_m": u["dist"].round(),
                      "ring": u["ring"], "units": u["est_units"]})
    par = pd.read_csv(PROCESSED / "res_parcels.csv")
    c = pk[pk["kind"] == "condo"].merge(par[["pid", "lon", "lat", "gpr", "area_m2", "floor_cap_m2"]], on="pid")
    c = pd.DataFrame({"slug": c["slug"], "kind": "condo", "pid": c["pid"], "name": "PARCEL " + c["pid"].astype(str),
                      "subzone": c["subzone"], "dist_m": c["dist"].round(), "ring": c["ring"],
                      "lat": c["lat"].round(6), "lon": c["lon"].round(6), "gpr": c["gpr"],
                      "area_m2": c["area_m2"].round(), "floor_cap_m2": c["floor_cap_m2"].round(),
                      "kids_est": c["kids"].round(2)})
    nm = PROCESSED / "condo_parcel_names.csv"
    if nm.exists():  # OneMap 补的楼盘名（可选）
        names = pd.read_csv(nm, dtype={"postal_code": str}).set_index("pid")
        pid = c["pid"]
        c["name"] = pid.map(names["building_name"]).fillna(c["name"])
        c["postal_code"] = pid.map(names["postal_code"])
    l = pk[pk["kind"] == "landed"].merge(par[["pid", "area_m2"]], on="pid")
    l = l.groupby(["slug", "subzone", "ring"]).agg(n_parcels=("pid", "size"), area_m2=("area_m2", "sum"),
                                                    dist_m=("dist", "median"), kids_est=("kids", "sum")).reset_index()
    l = l.assign(kind="landed", name="LANDED IN " + l["subzone"], area_m2=l["area_m2"].round(),
                 dist_m=l["dist_m"].round(), kids_est=l["kids_est"].round(2))
    out = pd.concat([h, u, c, l], ignore_index=True)
    out.insert(1, "reg_year", ry)
    out = out.sort_values(["slug", "ring", "kind", "dist_m"])
    write_csv(out, "school_nearby_housing.csv")
    log.info("周边住宅清单：%d 行（%s）", len(out), out["kind"].value_counts().to_dict())


def build_rings() -> pd.DataFrame:
    geoms = school_geoms()
    hdb = pd.read_csv(PROCESSED / "hdb_blocks.csv", dtype={"blk_no": str})
    hdb = hdb[(hdb["residential"] == "Y") & hdb["lat"].notna()].copy()
    hdb["x"], hdb["y"] = to_xy(hdb["lon"], hdb["lat"])
    hdb["bid"] = np.arange(len(hdb))
    log.info("计算每所学校周边的组屋楼栋 …")
    hb = ring_weights(hdb[["bid", "x", "y"]], geoms).merge(
        hdb[["bid", "subzone", "year_completed", "total_dwelling_units", "units_4rm_plus", "units_rental"]], on="bid")

    log.info("铺小区网格 …")
    grid = subzone_grid()
    gw = ring_weights(grid, geoms)

    pop = pd.read_csv(PROCESSED / "pop_subzone_age.csv")
    pop["subzone"] = pop["sz"].str.upper().str.strip()
    pop = pop[pop["sex"].astype(str).str.lower().str.startswith(("m", "f"))] if pop["sex"].nunique() > 2 else pop
    known = set(grid["subzone"])
    miss = set(pop["subzone"]) - known
    if miss:
        log.info("%d 个人口表小区名不在 MP2019 边界里（旧版小区名，如 %s），按所属规划区面积分配",
                 len(miss), sorted(miss)[:5])
    sz_pa = pd.read_csv(PROCESSED / "subzones.csv").set_index("subzone")["planning_area"]
    gw["pa"] = gw["subzone"].map(sz_pa)
    grid_pa_n = grid["subzone"].map(sz_pa).value_counts()
    gw["w_pa"] = 1.0 / gw["pa"].map(grid_pa_n)
    pop["pa_up"] = pop["pa"].str.upper().str.strip()
    pop_unk = pop[pop["subzone"].isin(miss) & pop["age"].isin([4, 5])]
    kids_unk = pop_unk.groupby(["year", "pa_up"])["pop"].sum().div(2).rename("kids").reset_index()
    kids_unk["reg_year"] = kids_unk["year"] + 1

    # 本届孩子（birth_year）≈ 报名前一年 6 月的 (4 岁 + 5 岁) / 2
    kids = pop[pop["age"].isin([4, 5])].groupby(["year", "subzone"])["pop"].sum().div(2).rename("kids").reset_index()
    kids["reg_year"] = kids["year"] + 1

    # 小区内 0–9 岁儿童的住房类型构成：组屋 / 公寓（含 HUDC、其他）/ 有地住宅
    sh = dwelling_shares()

    # 私宅地块（URA 总规土地用途）：公寓按可建面积、有地按地块面积在小区内分配
    par = pd.read_csv(PROCESSED / "res_parcels.csv")
    par = par[par["kind"].isin(["condo", "landed"])].copy()
    par["x"], par["y"] = to_xy(par["lon"], par["lat"])
    par["wt"] = np.where(par["kind"] == "condo", par["floor_cap_m2"], par["area_m2"])
    par["frac"] = par["wt"] / par.groupby(["subzone", "kind"])["wt"].transform("sum")
    log.info("计算每所学校周边的私宅地块 …")
    pw = ring_weights(par[["pid", "x", "y"]], geoms).merge(par[["pid", "subzone", "kind", "frac"]], on="pid")
    has_kind = {k: set(par.loc[par["kind"] == k, "subzone"]) for k in ("condo", "landed")}

    years = sorted(kids["reg_year"].unique())
    last_ry = max(years)
    all_units_by_year = {}
    for ry in range(2009, last_ry + 1):
        h = hdb[hdb["year_completed"] <= ry]
        all_units_by_year[ry] = h.groupby("subzone")["total_dwelling_units"].sum()

    # 在建组屋（预计未来 2–4 年落成）
    uc = pd.read_csv(PROCESSED / "hdb_under_construction.csv")
    uc["x"], uc["y"] = to_xy(uc["lon"], uc["lat"])
    uc["uid"] = np.arange(len(uc))
    ucw = ring_weights(uc[["uid", "x", "y"]], geoms).merge(uc[["uid", "est_units"]], on="uid")
    uc_ring = ucw.pivot_table(index="slug", columns="ring", values="est_units", aggfunc="sum")
    max_built = int(hdb["year_completed"].max())

    feats = []
    alloc_latest = None
    for ry in range(2009, last_ry + 1):
        hb_y = hb[hb["year_completed"] <= ry]
        f = hb_y.pivot_table(index="slug", columns="ring", values="total_dwelling_units", aggfunc="sum").add_prefix("hdb_units_")
        f4 = hb_y.pivot_table(index="slug", columns="ring", values="units_4rm_plus", aggfunc="sum").add_prefix("hdb_4rm_plus_")
        new = hb[(hb["year_completed"] > ry - 7) & (hb["year_completed"] <= ry)]  # 近 6 年新落成（年轻家庭集中入住）
        fn = new.pivot_table(index="slug", columns="ring", values="total_dwelling_units", aggfunc="sum").add_prefix("hdb_new6y_")
        # 未来 3 年将落成的组屋：已落成的按真实年份；超出已知年份的部分用"在建"楼栋补
        fut = hb[(hb["year_completed"] > ry) & (hb["year_completed"] <= min(ry + 3, max_built))]
        fp = fut.pivot_table(index="slug", columns="ring", values="total_dwelling_units", aggfunc="sum")
        if ry + 3 > max_built:
            fp = fp.add(uc_ring, fill_value=0)
        fp = fp.add_prefix("hdb_pipeline3y_")
        out = pd.concat([f, f4, fn, fp], axis=1)

        # 适龄儿童估计（用报名前一年 6 月的数据；若该年还没有，用最近一年）
        ky = kids[kids["reg_year"] == ry]
        if not ky.empty:
            k = ky.set_index("subzone")["kids"]
            sy = sh[sh["reg_year"] == ry].set_index("subzone").reindex(k.index)
            units = all_units_by_year[ry]
            k_h = k * sy["hdb"].fillna(0)
            k_c = k * sy["condo"].fillna(0)
            k_l = k * sy["landed"].fillna(0)
            # 分不下去的（没有构成数据、或小区里没有该类住宅）→ 按小区面积均摊
            k_g = k * sy["hdb"].isna()
            no_h = ~k.index.isin(units[units > 0].index)
            k_g += k_h.where(no_h, 0); k_h = k_h.where(~no_h, 0)
            for kk, ser in (("condo", k_c), ("landed", k_l)):
                no = ~k.index.isin(list(has_kind[kk]))
                k_g += ser.where(no, 0)
                ser[no] = 0
            # 组屋：按楼栋户数占小区组屋总户数的比例
            hb_k = hb_y.assign(frac=hb_y["total_dwelling_units"] / hb_y["subzone"].map(units))
            hb_k["kids"] = hb_k["frac"] * hb_k["subzone"].map(k_h).fillna(0)
            kh = hb_k.pivot_table(index="slug", columns="ring", values="kids", aggfunc="sum").add_prefix("kids_hdb_")
            # 公寓 / 有地：按地块
            pk = pw.assign(kids=pw["frac"] * np.where(pw["kind"] == "condo", pw["subzone"].map(k_c), pw["subzone"].map(k_l)))
            pk["kids"] = pk["kids"].fillna(0)
            kc = pk[pk["kind"] == "condo"].pivot_table(index="slug", columns="ring", values="kids", aggfunc="sum").add_prefix("kids_condo_")
            kl = pk[pk["kind"] == "landed"].pivot_table(index="slug", columns="ring", values="kids", aggfunc="sum").add_prefix("kids_landed_")
            # 兜底：面积均摊 + 旧版小区名按规划区均摊
            g = gw.assign(kids=gw["w"] * gw["subzone"].map(k_g).fillna(0))
            ku = kids_unk[kids_unk["reg_year"] == ry].set_index("pa_up")["kids"]
            g["kids"] += gw["w_pa"] * gw["pa"].map(ku).fillna(0)
            ko = g.pivot_table(index="slug", columns="ring", values="kids", aggfunc="sum").add_prefix("kids_other_")
            out = pd.concat([out, kh, kc, kl, ko], axis=1)
            alloc_latest = (ry, hb_k, pk)
        out["reg_year"] = ry
        feats.append(out.reset_index())
    rings = pd.concat(feats, ignore_index=True).fillna(0.0)
    for r in ("r1", "r12"):
        for c in ("hdb", "condo", "landed", "other"):
            if f"kids_{c}_{r}" not in rings:
                rings[f"kids_{c}_{r}"] = 0.0
        rings[f"kids_private_{r}"] = rings[f"kids_condo_{r}"] + rings[f"kids_landed_{r}"] + rings[f"kids_other_{r}"]
        rings[f"kids_{r}"] = rings[f"kids_hdb_{r}"] + rings[f"kids_private_{r}"]
    # 2km 内适龄儿童住私宅的比例——双轨制学校的划分依据就是组屋占比
    tot = rings["kids_r1"] + rings["kids_r12"]
    rings["private_kid_share_2km"] = (rings["kids_private_r1"] + rings["kids_private_r12"]) / tot.where(tot > 0)

    # 组屋出租（2021 年起）
    rent, rent_list = rental_features(hdb, geoms)
    rings = rings.merge(rent, on=["slug", "reg_year"], how="left")

    if alloc_latest is not None:
        write_nearby_housing(alloc_latest, hdb, uc, ucw, rent_list)

    # 转售：学校 1km 内组屋的每平米中位价，相对全国中位数的溢价
    rs = pd.read_csv(PROCESSED / "hdb_resale.csv", dtype={"block": str})
    rs["reg_year"] = rs["month"].str[:4].astype(int)
    rs["psm"] = rs["resale_price"] / rs["floor_area_sqm"]
    key = hdb.set_index(["blk_no", "street"])["bid"]
    rs["bid"] = pd.MultiIndex.from_arrays([rs["block"], rs["street_name"]]).map(key)
    log.info("转售记录匹配到楼栋：%.1f%%", 100 * rs["bid"].notna().mean())
    rb = rs.dropna(subset=["bid"]).merge(hb[hb["ring"] == "r1"][["bid", "slug"]].drop_duplicates(), on="bid")
    nat = rs.groupby("reg_year")["psm"].median()
    prem = rb.groupby(["slug", "reg_year"]).agg(resale_psm_r1=("psm", "median"), resale_n_r1=("psm", "size")).reset_index()
    prem["resale_premium_r1"] = prem["resale_psm_r1"] / prem["reg_year"].map(nat) - 1
    rings = rings.merge(prem, on=["slug", "reg_year"], how="left")
    return rings


# ---------------------------------------------------------------- 主表

def lag(df, cols, k):
    g = df.groupby("slug")
    for c in cols:
        df[f"{c}_lag{k}"] = g[c].shift(k)


def build_train(rings: pd.DataFrame) -> pd.DataFrame:
    hist = pd.read_csv(PROCESSED / "p1_school_year.csv").rename(columns={"year": "reg_year"})
    sch = pd.read_csv(PROCESSED / "schools.csv")
    last = int(hist["reg_year"].max())

    # 给"下一年"（要预测的那一年）补一行：标签留空，特征可用滞后值
    nxt = hist[hist["reg_year"] == last][["slug", "school", "area"]].assign(reg_year=last + 1)
    df = pd.concat([hist, nxt], ignore_index=True).sort_values(["slug", "reg_year"])

    # ---- 标签 ----
    def band(row, ph):
        code = row.get(f"p{ph}_ballot_code")
        if pd.isna(row.get(f"applied_{ph}")):
            return np.nan
        if row.get(f"applied_{ph}", 0) <= row.get(f"vacancy_{ph}", 0):
            return "none"
        return code if isinstance(code, str) else "ballot_unknown_band"
    df["y_2C_ballot"] = df["ballot_2C"]
    df["y_2C_ratio"] = df["ratio_2C"]
    df["y_2C_band"] = df.apply(lambda r: band(r, "2C"), axis=1)
    df["y_2C_chance"] = df["p2C_ballot_chance"]
    df["y_2B_ballot"] = df["ballot_2B"]
    df["y_2B_band"] = df.apply(lambda r: band(r, "2B"), axis=1)
    df["y_2A_ratio"] = df["applied_2A"] / df["vacancy_2A"].where(df["vacancy_2A"] > 0)

    # ---- 学位结构（当年已知：MOE 报名前公布）----
    df["phase1_share"] = df["taken_1"] / df["total_vacancy"]
    df["total_vacancy_change"] = df["total_vacancy"] - df.groupby("slug")["total_vacancy"].shift(1)

    # ---- 滞后（上一年 / 前两年）----
    lag_cols = ["ratio_2C", "ballot_2C", "applied_2C", "vacancy_2C", "ratio_2B", "ballot_2B", "applied_2B",
                "phase1_share", "y_2A_ratio", "total_vacancy", "p2C_ballot_chance"]
    for k in (1, 2, 3):
        lag(df, lag_cols, k)
    band_rank = {"none": 0, "SC>2": 1, "SC1-2": 2, "SC<1": 3, "PR>2": 0.3, "PR1-2": 0.5, "PR<1": 0.7}
    df["band_rank_2C"] = df["y_2C_band"].map(lambda b: band_rank.get(b, np.nan) if isinstance(b, str) else np.nan)
    lag(df, ["band_rank_2C"], 1)
    lag(df, ["band_rank_2C"], 2)
    df["ratio_2C_mean3"] = df[[f"ratio_2C_lag{k}" for k in (1, 2, 3)]].mean(axis=1)
    df["years_ballot_2C_last5"] = sum(df.groupby("slug")["ballot_2C"].shift(k).fillna(0) for k in range(1, 6))

    # ---- 周边 ----
    df = df.merge(rings, on=["slug", "reg_year"], how="left").copy()
    for c in ("kids_r1", "hdb_units_r1", "hdb_new6y_r1"):
        if c in df:
            df[f"{c}_chg"] = df[c] - df.groupby("slug")[c].shift(1)

    # ---- 学校属性 ----
    keep = ["slug", "area", "zone_code", "type_code", "nature_code", "sap_ind", "autonomous_ind", "gifted_ind",
            "two_track_from_2027", "first_p1_year"]
    df = df.merge(sch[[c for c in keep if c in sch]].rename(columns={"area": "area_sch"}), on="slug", how="left")
    df["school_age"] = df["reg_year"] - df["first_p1_year"]
    ex = PROCESSED / "school_extras_summary.csv"
    if ex.exists():
        df = df.merge(pd.read_csv(ex)[["slug", "n_cca"]], on="slug", how="left")

    # ---- 片区经济（规划区，GHS 2025）----
    sz = pd.read_csv(PROCESSED / "subzones.csv")
    geo = {s: g for s, g in zip(sch["slug"], zip(sch["lon"], sch["lat"]))}
    from geo import assign_polygons
    feats = load_features(ROOT / "data/raw/boundaries/mp2019_subzone.geojson")
    slugs = [s for s, (lo, la) in geo.items() if pd.notna(lo)]
    pa = assign_polygons([geo[s][0] for s in slugs], [geo[s][1] for s in slugs], feats, lambda p: p["PLN_AREA_N"])
    pa_map = dict(zip(slugs, pa))
    df["planning_area"] = df["slug"].map(pa_map)
    socio = socio_features()
    if socio is not None:
        df = df.merge(socio, left_on=df["planning_area"].str.upper(), right_on=socio.index, how="left").drop(columns=["key_0"], errors="ignore")

    # ---- 全国出生 / 政策 ----
    b = pd.read_csv(PROCESSED / "births_national.csv")
    b = b.rename(columns={"registration_year": "reg_year"})[["reg_year", "births_resident", "births_citizen",
                                                             "share_citizen_not_first"]]
    df = df.merge(b, on="reg_year", how="left")
    pol = pd.read_csv(MANUAL / "policy_timeline.csv").sort_values("registration_year")
    pol_y = pd.merge_asof(df[["reg_year"]].drop_duplicates().sort_values("reg_year"),
                          pol.rename(columns={"registration_year": "reg_year"})[
                              ["reg_year", "phase_2b_reserved", "phase_2c_reserved", "two_track_2c", "phase_2a_split"]],
                          on="reg_year")
    df = df.merge(pol_y, on="reg_year", how="left").copy()
    df["two_track_active"] = ((df["two_track_2c"] == 1) & (df["two_track_from_2027"] == 1)).astype(int)
    tv = df["total_vacancy"].fillna(df.groupby("slug")["total_vacancy"].shift(1))
    small = (df["reg_year"] >= 2027) & (tv < 180)
    df.loc[small, "phase_2c_reserved"] = 40
    df["p1_year"] = df["reg_year"] + 1
    df["birth_year"] = df["reg_year"] - 6
    return df


def socio_features() -> pd.DataFrame | None:
    """规划区：高收入住户占比、大学学历占比、私宅住户占比（GHS 2025）。"""
    out = {}
    try:
        inc = pd.read_csv(PROCESSED / "socio_hh_income_work_ghs2025.csv")
        tot = inc[inc["category"].str.fullmatch(r"Total\d*")].set_index("planning_area")["value"]
        hi = inc[inc["category"].isin(["15_000_17_499", "17_500_19_999", "20_000_24_999", "25_000_29_999",
                                       "30_000_34_999", "35_000andOver"])].groupby("planning_area")["value"].sum()
        out["pa_hh_income_15k_plus_share"] = hi / tot
    except Exception as e:  # noqa: BLE001
        log.warning("收入特征缺失：%s", e)
    try:
        q = pd.read_csv(PROCESSED / "socio_qualification_ghs2025.csv")
        tot = q[q["category"].str.fullmatch(r"Total\d*")].set_index("planning_area")["value"]
        uni = q[q["category"].str.contains("University", case=False)].groupby("planning_area")["value"].sum()
        out["pa_university_share"] = uni / tot
    except Exception as e:  # noqa: BLE001
        log.warning("学历特征缺失：%s", e)
    try:
        d = pd.read_csv(PROCESSED / "socio_hh_dwelling_ghs2025.csv")
        tot = d[d["category"].str.fullmatch(r"Total\d*")].set_index("planning_area")["value"]
        prv = d[d["category"].str.contains("Condo|Landed", case=False)].groupby("planning_area")["value"].sum()
        out["pa_private_hh_share"] = prv / tot
    except Exception as e:  # noqa: BLE001
        log.warning("住房类型特征缺失：%s", e)
    if not out:
        return None
    s = pd.DataFrame(out)
    s.index = s.index.str.upper()
    return s


def write_dictionary(df: pd.DataFrame):
    desc = {
        "reg_year": "报名年份（2027 = 2028 年入学）", "p1_year": "入学年份", "birth_year": "这一届孩子的出生年",
        "y_2C_ballot": "【标签】2C 是否抽签（报名 > 学位）", "y_2C_ratio": "【标签】2C 报名 / 学位",
        "y_2C_band": "【标签】2C 抽签发生在哪一档（none / SC>2 / SC1-2 / SC<1 / PR…）",
        "y_2C_chance": "【标签】2C 抽签档的中签率 = 抽签学位 / 抽签人数（2025 年起有）",
        "y_2B_ballot": "【标签】2B 是否抽签", "y_2B_band": "【标签】2B 抽签档", "y_2A_ratio": "【标签】2A 报名 / 学位",
        "total_vacancy": "当年总学位（报名前公布，预测时已知或可假设情景）",
        "total_vacancy_change": "总学位比上年增减（MOE 削减学位的信号）",
        "phase1_share": "Phase 1（兄姐在校）录取占总学位比例",
        "hdb_units_r1": "学校边界 1km 内组屋户数（截至该年已落成）", "hdb_units_r12": "1–2km 内组屋户数",
        "hdb_new6y_r1": "1km 内近 6 年新落成组屋户数（年轻家庭集中）", "hdb_4rm_plus_r1": "1km 内四房及以上组屋户数",
        "kids_r1": "1km 内本届适龄儿童估计（报名前一年 6 月 4、5 岁人口均值）", "kids_r12": "1–2km 内本届适龄儿童估计",
        "kids_hdb_r1": "其中住组屋（按楼栋户数分配）", "kids_private_r1": "其中住私宅 = 公寓 + 有地 + 兜底",
        "kids_condo_r1": "其中住公寓（含 HUDC；按地块可建面积 = 面积 × 容积率分配）",
        "kids_landed_r1": "其中住有地住宅（按地块面积分配）",
        "kids_other_r1": "兜底：小区里找不到对应住宅地块的部分，按面积均摊（通常接近 0）",
        "hdb_pipeline3y_r1": "1km 内未来 3 年将落成的组屋户数（已知落成年份 + 在建楼栋估算户数）",
        "hdb_pipeline3y_r12": "1–2km 内未来 3 年将落成的组屋户数",
        "rent_n_pm_r1": "1km 内组屋整套出租：报名前一年平均每月获批笔数（2022 起有值）",
        "rent_n_pm_r12": "1–2km 内同上", "rent_n_pm_r1_chg": "出租笔数比上一年的变化率",
        "rent_family_share_r1": "1km 内出租的组屋里四房及以上的比例（适合带孩子的家庭）",
        "rent_premium_r1": "1km 内租金相对同镇同户型中位数的溢价",
        "private_kid_share_2km": "2km 内儿童住私宅的比例（双轨制划分依据的近似）",
        "resale_psm_r1": "1km 内组屋转售每平米中位价", "resale_premium_r1": "相对全国中位价的溢价（名校效应代理）",
        "pa_hh_income_15k_plus_share": "学校所在规划区住户月收入 ≥ 1.5 万占比（GHS 2025）",
        "pa_university_share": "规划区大学学历占比", "pa_private_hh_share": "规划区私宅住户占比",
        "births_resident": "全国这一届居民出生数", "births_citizen": "全国这一届公民出生数",
        "share_citizen_not_first": "公民出生中二胎及以上占比（影响 Phase 1 人数）",
        "phase_2c_reserved": "2C 预留学位（2022 前 20，之后 40，2027 起 60）", "two_track_active": "该校该年实行双轨制",
        "school_age": "建校年数（按首次出现在小一数据的年份）",
    }
    lines = ["# 训练表字段说明（自动生成）", "", "| 字段 | 含义 | 非空比例 |", "|---|---|---|"]
    for c in df.columns:
        base = c.split("_lag")[0]
        d = desc.get(c) or (f"{desc.get(base, base)}（滞后 {c.split('_lag')[1]} 年）" if "_lag" in c else "")
        lines.append(f"| `{c}` | {d} | {df[c].notna().mean():.0%} |")
    (PROCESSED / "FEATURES.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    rings = build_rings()
    write_csv(rings, "school_rings_yearly.csv")
    df = build_train(rings)
    write_csv(df, "train_school_year.csv")
    write_dictionary(df)


if __name__ == "__main__":
    main()
