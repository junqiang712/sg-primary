"""数据质量检查：每次抓取 / 整理之后跑一遍，生成 data/processed/QA_REPORT.md。

每条检查分三级：
  FAIL  必须修（会让训练结果出错）
  WARN  已知的数据特点或来源缺陷，已在代码里标记或处理，需要知道
  OK    符合预期

    python src/qa.py
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from common import PROCESSED, RAW, log

RESULTS: list[tuple[str, str, str, str]] = []


def check(table: str, name: str, ok: bool, detail: str = "", level_if_bad: str = "FAIL"):
    RESULTS.append((table, name, "OK" if ok else level_if_bad, detail))


def rd(name, **kw):
    return pd.read_csv(PROCESSED / name, low_memory=False, **kw)


# ---------------------------------------------------------------- 标签

def qa_labels():
    h = rd("p1_phase_history.csv")
    check("p1_phase_history", "主键 (slug, year, phase) 不重复", not h.duplicated(["slug", "year", "phase"]).any())
    k = h[h["phase"].isin(["1", "2A", "2A1", "2A2", "2B", "2C", "2CS"])]
    check("p1_phase_history", "人数不为负（来源负数已置空并标记 negative_value）", not (k[["vacancy", "applied", "taken"]] < 0).any().any())
    yrs = sorted(h["year"].unique())
    check("p1_phase_history", "年份连续 2009–今", yrs == list(range(2009, max(yrs) + 1)), f"{yrs[0]}–{yrs[-1]}")
    n = h.groupby("year")["slug"].nunique()
    check("p1_phase_history", "每年 165–190 所学校", n.between(165, 190).all(), f"{n.min()}–{n.max()}")

    f = h["qa_flag"].fillna("")
    for flag, why in [("taken_gt_applied", "录取 > 报名；集中在 2011–2013 年 2C(S)，不作为标签使用"),
                      ("total_mismatch", "录取合计远超总学位（来源列错位）"),
                      ("pr_cap_ballot", "PR 名额上限触发的抽签（真实情况，模拟器暂未建模）"),
                      ("negative_value", "来源中的负数，已置空")]:
        m = f.str.contains(flag)
        detail = why + f"：{m.sum()} 行"
        if flag != "pr_cap_ballot":
            detail += "，" + ", ".join(f"{y} {p}" for (y, p), _ in h[m].groupby(["year", "phase"]).size().nlargest(4).items())
        check("p1_phase_history", f"已标记 {flag}", m.sum() == 0, detail, "WARN")

    # 2B / 2C 主标签不应再有异常（被标记的整行由 label_ok 排除）
    y = rd("p1_school_year.csv")
    ok = y[y["label_ok"]]
    for ph in ("2B", "2C"):
        bad = (ok[f"taken_{ph}"] > ok[f"applied_{ph}"]) | (ok[f"taken_{ph}"] > ok[f"vacancy_{ph}"] + 3)
        check("p1_school_year", f"label_ok 行的 {ph}：录取 ≤ 报名、录取 ≤ 学位(+3)", not bad.any(), f"{bad.sum()} 行")
    check("p1_school_year", "label_ok=False 的行很少", (~y["label_ok"]).sum() <= 10,
          f"{(~y['label_ok']).sum()} 行：{y.loc[~y['label_ok'], ['slug', 'year']].values.tolist()}", "WARN")
    pre = y[y["year"] < 2019]
    check("p1_school_year", "2019 年前没有 Phase 1 / 2A 的报名人数和学位", pre["applied_1"].isna().all(),
          "来源（MOE）2019 年前只公布录取人数；2B、2C 每年都完整", "WARN")
    r = y["ratio_2C"].dropna()
    check("p1_school_year", "2C 超额比在 0–8 之间", r.between(0, 8).all(), f"{r.min():.2f}–{r.max():.2f}")

    # 与 MOE 官方 2025 比对
    m = rd("moe_official_phase.csv")
    j = m.merge(h[h["year"] == 2025], left_on=["slug", "phase"], right_on=["slug", "phase"])
    same = (j["total_vacancies"] == j["vacancy"]) | j["vacancy"].isna()
    check("moe_official_phase", "2025 学位与 sgschooling 一致", same.mean() > 0.99, f"{same.mean():.1%}，{len(j)} 行")

    b = rd("sim_validation_bands.csv")
    check("sim_validation_bands", "模拟器复现抽签档位", b["band_ok"].mean() > 0.99, f"{b['band_ok'].mean():.1%}")
    fl = rd("sim_validation_flow.csv")
    acc = (fl["ballot_sim"] == fl["ballot_actual"]).mean()
    check("sim_validation_flow", "模拟器复现是否抽签", acc > 0.98, f"{acc:.1%}")


# ---------------------------------------------------------------- 学校

def qa_schools():
    s = rd("schools.csv")
    y = rd("p1_school_year.csv")
    check("schools", "slug 唯一", s["slug"].is_unique)
    check("schools", "历史表里的学校都在学校表里", set(y["slug"]) <= set(s["slug"]))
    cur = set(y.loc[y["year"] == y["year"].max(), "slug"])
    miss = sorted(cur - set(s.dropna(subset=["lat"])["slug"]))
    check("schools", "当前在招的学校都有坐标", not miss, str(miss))
    nob = sorted(cur - set(s.loc[s["has_boundary"] == True, "slug"]))  # noqa: E712
    check("schools", "当前在招的学校都有校园边界", not nob, f"无边界、用中心点近似：{nob}", "WARN")
    gone = s[s["lat"].isna()]["slug"].tolist()
    check("schools", "无坐标的只有已关闭学校", set(gone).isdisjoint(cur), str(gone), "WARN" if set(gone).isdisjoint(cur) else "FAIL")
    tt = pd.read_csv(PROCESSED.parent / "manual" / "two_track_schools_2027.csv")
    check("schools", "双轨制 12 所学校都能对上", len(tt) == 12 and set(tt["slug"]) <= cur and s["two_track_from_2027"].sum() == 12)
    from names import ALIASES
    bad = {k: v for k, v in ALIASES.items() if v not in set(s["slug"])}
    check("schools", "校名别名表指向的 slug 都存在", not bad, str(bad))
    ex = rd("school_extras_summary.csv")
    check("school_extras", "每校 CCA 数量合理（≥5）", (ex.loc[ex["slug"].isin(cur), "n_cca"] >= 5).all(),
          f"最少 {ex.loc[ex['slug'].isin(cur), 'n_cca'].min()}")


# ---------------------------------------------------------------- 住房 / 人口

SG_BOX = (1.15, 1.48, 103.6, 104.1)


def in_sg(d):
    return d["lat"].between(SG_BOX[0], SG_BOX[1]) & d["lon"].between(SG_BOX[2], SG_BOX[3])


def qa_housing():
    hb = rd("hdb_blocks.csv")
    res = hb[hb["residential"] == "Y"]
    check("hdb_blocks", "住宅楼栋全部有坐标", res["lat"].notna().all(), f"{res['lat'].notna().mean():.1%}")
    check("hdb_blocks", "坐标都在新加坡范围内", in_sg(res).all())
    check("hdb_blocks", "(门牌, 街道) 不重复", not res.duplicated(["blk_no", "street"]).any())
    check("hdb_blocks", "住宅总户数约 110–125 万", 1.10e6 <= res["total_dwelling_units"].sum() <= 1.25e6,
          f"{res['total_dwelling_units'].sum():,.0f}")
    check("hdb_blocks", "都分到了小区", res["subzone"].notna().all())

    p = rd("res_parcels.csv")
    check("res_parcels", "pid 唯一", p["pid"].is_unique)
    check("res_parcels", "没有 < 20 m² 的碎片", (p["area_m2"] >= 20).all())
    check("res_parcels", "坐标都在新加坡", in_sg(p).all())
    check("res_parcels", "都分到了小区", p["subzone"].notna().all(), f"{p['subzone'].isna().sum()} 块没有")
    c = p[p["kind"] == "condo"]
    check("res_parcels", "公寓容积率缺失的比例 < 5%", c["gpr"].isna().mean() < 0.05,
          f"{c['gpr'].isna().mean():.1%}（缺失用 2.1 代替）", "WARN")

    uc = rd("hdb_under_construction.csv")
    check("hdb_under_construction", "在建组屋估算总户数 8–20 万", 8e4 <= uc["est_units"].sum() <= 2e5, f"{uc['est_units'].sum():,.0f}")
    check("hdb_under_construction", "与已建成楼栋邮编不重叠",
          set(uc["postal_code"].astype(str)).isdisjoint(set(hb["postal_code"].astype(str).str.zfill(6))))

    r = rd("hdb_rentals.csv")
    check("hdb_rentals", "接上楼栋坐标 ≥ 99%", r["lat"].notna().mean() >= 0.99, f"{r['lat'].notna().mean():.2%}")
    check("hdb_rentals", "月租在 300–10,000 之间", r["monthly_rent"].between(300, 10000).all(),
          f"{r['monthly_rent'].min()}–{r['monthly_rent'].max()}")
    d = r.duplicated().sum()
    check("hdb_rentals", "完全相同的行", d == 0,
          f"{d} 行。源数据没有单元号，同楼同月同户型同租金的多套房会完全相同，属正常，保留", "WARN")
    rs = rd("hdb_resale.csv")
    d = rs.duplicated().sum()
    check("hdb_resale", "完全相同的行", d == 0, f"{d} 行。同上，源数据没有单元号，保留", "WARN")
    check("hdb_resale", "价格和面积合理", rs["resale_price"].between(1e5, 2.5e6).all() and rs["floor_area_sqm"].between(25, 400).all())

    pop = rd("pop_subzone_age.csv")
    k = pop[pop["age"].isin([4, 5])].groupby("year")["pop"].sum() / 2
    check("pop_subzone_age", "每年 4–5 岁人口均值 3.3–4.5 万（与居民出生数同量级）", k.between(33000, 45000).all(),
          f"{k.min():,.0f}–{k.max():,.0f}")
    yrs = sorted(pop["year"].unique())
    check("pop_subzone_age", "年份 2011–最新连续", yrs == list(range(2011, max(yrs) + 1)), f"{yrs[0]}–{yrs[-1]}")
    ad = rd("pop_subzone_agegrp_dwelling.csv")
    t1 = pop[pop["age"] <= 4].groupby("year")["pop"].sum()
    t2 = ad[ad["age_group"] == "0_to_4"].groupby("year")["pop"].sum()
    j = pd.concat([t1, t2], axis=1, keys=["a", "b"]).dropna()
    gap = (j["a"] / j["b"] - 1).abs().max()
    check("pop_subzone_agegrp_dwelling", "0–4 岁总数与单岁表一致（±2%）", gap < 0.02, f"最大差 {gap:.2%}")
    sz = set(rd("subzones.csv")["subzone"])
    latest = set(pop.loc[pop["year"] == pop["year"].max(), "sz"].str.upper().str.strip())
    check("pop_subzone_age", "最新一年的小区名都能对上 MP2019 边界", latest <= sz, str(sorted(latest - sz)[:5]))

    n = rd("condo_parcel_names.csv")
    from fetch_onemap_names import NON_RES
    bad = n["building_name"].str.contains(NON_RES)
    check("condo_parcel_names", "没有寺庙 / 地铁站 / 商场等非住宅名", not bad.any(), f"{bad.sum()} 个")
    near = rd("school_nearby_housing.csv")
    cn = near[near["kind"] == "condo"]
    named = cn["pid"].isin(n["pid"]).mean()
    check("school_nearby_housing", "公寓地块有楼盘名的比例", named > 0.6, f"{named:.1%}（其余多为空地或在建）", "WARN")
    check("school_nearby_housing", "距离都在 0–2,000 米", near["dist_m"].between(0, 2000).all())
    check("school_nearby_housing", "每所在招学校都有清单", near["slug"].nunique() >= 179, f"{near['slug'].nunique()} 所")


# ---------------------------------------------------------------- 训练表

def qa_train():
    d = rd("train_school_year.csv")
    check("train_school_year", "主键 (slug, reg_year) 不重复", not d.duplicated(["slug", "reg_year"]).any())
    num = d.select_dtypes("number")
    inf = [c for c in num if np.isinf(num[c]).any()]
    check("train_school_year", "没有无穷大", not inf, str(inf))
    const = [c for c in d.columns if d[c].nunique(dropna=True) <= 1 and c not in ("phase_2a_split",)]
    check("train_school_year", "没有常数列（特征失效）", not const, str(const))
    nxt = d[d["reg_year"] == d["reg_year"].max()]
    check("train_school_year", "预测年（2027）每所在招学校一行", len(nxt) >= 175, f"{len(nxt)} 行")
    check("train_school_year", "预测年标签为空（不偷看答案）", nxt["y_2C_ratio"].isna().all())
    r = nxt.set_index("slug")["phase_2c_reserved"]
    prev = d[d["reg_year"] == d["reg_year"].max() - 1].set_index("slug")["total_vacancy"]
    exp = np.where(prev.reindex(r.index) < 180, 40, 60)
    check("train_school_year", "2027 年 2C 预留：学位 < 180 的学校 40，其余 60", (r.values == exp).all(),
          f"40 个的学校 {int((exp == 40).sum())} 所")
    check("train_school_year", "双轨制 2027 年 12 所", nxt["two_track_active"].sum() == 12 and
          d.loc[d["reg_year"] < 2027, "two_track_active"].sum() == 0)
    sch = rd("schools.csv")
    nocoord = set(sch.loc[sch["lat"].isna(), "slug"])
    for c in ("kids_r1", "kids_r12", "hdb_units_r1"):
        z = d.loc[d["reg_year"].between(2012, 2027) & ~d["slug"].isin(nocoord), c]
        check("train_school_year", f"{c} 2012 年起无缺失（有坐标的学校）", z.notna().all(), f"缺 {z.isna().sum()}")
    nz = d[d["slug"].isin(nocoord) & d["reg_year"].between(2012, 2027)]
    check("train_school_year", "已关闭学校没有周边特征", nz.empty,
          f"{sorted(nocoord)} 共 {len(nz)} 行：没有坐标，周边特征为空；LightGBM 能处理缺失，也可在训练时剔除", "WARN")
    s = d.loc[d["reg_year"] == 2027].set_index("slug")["private_kid_share_2km"]
    tt = pd.read_csv(PROCESSED.parent / "manual" / "two_track_schools_2027.csv")["slug"]
    check("train_school_year", "双轨制学校 2km 私宅儿童占比都 > 55%（MOE：组屋 < 40%）", (s.reindex(tt) > 0.55).all(),
          f"最低 {s.reindex(tt).min():.2f}；全国中位数 {s.median():.2f}")
    check("train_school_year", "y_2C_band 只在 2019 年起有具体档位", (d.loc[d["reg_year"] < 2019, "y_2C_band"]
          .isin(["none", "ballot_unknown_band"]) | d.loc[d["reg_year"] < 2019, "y_2C_band"].isna()).all(),
          "2019 年前来源不公布档位", "WARN")
    check("train_school_year", "label_ok / pr_cap_2C 列存在", {"label_ok", "pr_cap_2C"} <= set(d.columns))
    pas = d["pa_private_hh_share"].dropna()
    check("train_school_year", "规划区私宅住户占比在 0–1", pas.between(0, 1).all() and pas.nunique() > 10,
          f"{pas.min():.2f}–{pas.max():.2f}")


def qa_composition():
    c = rd("school_composition.csv")
    sh = c[[f"share_{g}" for g in ["SC<1", "SC1-2", "SC>2", "PR<1", "PR1-2", "PR>2"]]].sum(axis=1)
    check("school_composition", "6 组占比之和 = 1", (sh - 1).abs().max() < 0.01, f"最大偏差 {(sh - 1).abs().max():.4f}")
    n = c[(c["year"] == c["year"].max()) & (c["phase"] == "2C")]
    check("school_composition", "预测年每所在招学校都有 2C 结构", len(n) >= 175, f"{len(n)} 所")
    v = rd("composition_validation.csv")
    e = v[(v["phase"] == "2C") & (v["test_year"] >= 2022)].groupby("model")["ok"].mean()
    check("composition_validation", "2C 档位命中率（2022–2026，按时间往前）胜过照搬去年",
          e.get("总体+学校偏移", 0) > e.get("照搬去年档位", 1),
          "；".join(f"{k} {x:.1%}" for k, x in e.sort_values(ascending=False).items()))


def qa_text():
    k = rd("kp_articles.csv")
    check("kp_articles", "标题都解析到了", k["title"].notna().all(), f"{k['title'].notna().sum()} / {len(k)}")
    check("moe_official_phase", "不再有全空列", not rd("moe_official_phase.csv").isna().all().any())


def main():
    for f in (qa_labels, qa_schools, qa_housing, qa_train, qa_composition, qa_text):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            check(f.__name__, "检查本身出错", False, repr(e)[:200])
    df = pd.DataFrame(RESULTS, columns=["table", "check", "status", "detail"])
    cnt = df["status"].value_counts().to_dict()
    lines = ["# 数据质量报告（自动生成：python src/qa.py）", "",
             f"共 {len(df)} 项：OK {cnt.get('OK', 0)}，WARN {cnt.get('WARN', 0)}，FAIL {cnt.get('FAIL', 0)}", "",
             "WARN = 已知的数据特点或来源缺陷，已在代码里标记或处理；FAIL = 必须修。", "",
             "| 状态 | 表 | 检查 | 说明 |", "|---|---|---|---|"]
    order = {"FAIL": 0, "WARN": 1, "OK": 2}
    for r in df.sort_values("status", key=lambda s: s.map(order)).itertuples():
        lines.append(f"| {r.status} | `{r.table}` | {r.check} | {str(r.detail).replace('|', '/')} |")
    (PROCESSED / "QA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("QA：%s，报告写到 data/processed/QA_REPORT.md", cnt)
    for r in df[df["status"] == "FAIL"].itertuples():
        log.warning("FAIL %s：%s %s", r.table, r.check, r.detail)
    return df


if __name__ == "__main__":
    main()
