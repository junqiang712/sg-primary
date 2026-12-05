"""数据核对：不同来源互相比对 + 用历史数据复算全局统计，结果写到 data/processed/global_stats_check.csv。

  1) MOE 官方（2025）vs sgschooling：每校每阶段的学位、报名
  2) KiasuParents 2025 Phase 1 文章 vs sgschooling：Phase 1 报名人数
  3) 每年各阶段"无需抽签的学校比例"、抽签学校数 —— 和 MOE 公布的数字对照
"""
from __future__ import annotations

import re

import pandas as pd

from common import MANUAL, PROCESSED, log, write_csv
from names import SchoolMatcher


def main():
    h = pd.read_csv(PROCESSED / "p1_phase_history.csv")
    h["phase"] = h["phase"].astype(str)
    rows = []

    # 3) 每年各阶段：有学位的学校里，无需抽签的比例
    hh = h[(h["vacancy"] > 0) & h["applied"].notna() & h["phase"].isin(["2A", "2A1", "2A2", "2B", "2C", "2CS"])]
    g = hh.assign(ballot=hh["applied"] > hh["vacancy"]).groupby(["year", "phase"])
    for (y, ph), d in g:
        rows.append({"check": "share_schools_no_ballot", "reg_year": y, "phase": ph,
                     "value": round(1 - d["ballot"].mean(), 3), "n": len(d), "note": "sgschooling 复算"})
        rows.append({"check": "n_schools_balloted", "reg_year": y, "phase": ph,
                     "value": int(d["ballot"].sum()), "n": len(d), "note": "sgschooling 复算"})

    # 1) MOE vs sgschooling
    m = pd.read_csv(PROCESSED / "moe_official_phase.csv")
    m["phase"] = m["phase"].astype(str)
    x = m.merge(h, left_on=["slug", "year", "phase"], right_on=["slug", "year", "phase"])
    for a, b in (("total_vacancies", "vacancy"), ("total_applicants", "applied")):
        valid = x[x[a].notna() & x[b].notna() & ~((x["phase"] == "1") & (x[a] == 0))]
        rows.append({"check": f"moe_vs_sgschooling_{b}_match", "reg_year": 2025, "phase": "all",
                     "value": round((valid[a] == valid[b]).mean(), 4), "n": len(valid),
                     "note": "2025 年 MOE 未公布 Phase 1 报名人数（记为 0），已排除"})

    # 2) KiasuParents 2025 Phase 1 vs sgschooling
    kp = pd.read_csv(PROCESSED / "kp_tables.csv", dtype=str)
    t = kp[(kp["article"] == "2025-p1-registration-phase-1-results")]
    if len(t):
        wide = t.pivot_table(index=["table_idx", "row_idx"], columns="column", values="value", aggfunc="first").reset_index()
        if {"School", "2025 Phase 1"} <= set(wide.columns):
            mt = SchoolMatcher()
            wide["slug"] = wide["School"].map(mt)
            wide["kp"] = pd.to_numeric(wide["2025 Phase 1"].str.replace(r"[^0-9-]", "", regex=True), errors="coerce")
            p1 = h[(h["year"] == 2025) & (h["phase"] == "1")].set_index("slug")["applied"]
            wide["sgs"] = wide["slug"].map(p1)
            v = wide.dropna(subset=["kp", "sgs"])
            rows.append({"check": "kiasuparents_vs_sgschooling_phase1_applied_match", "reg_year": 2025, "phase": "1",
                         "value": round((v["kp"] == v["sgs"]).mean(), 4), "n": len(v),
                         "note": f"未匹配校名 {wide['slug'].isna().sum()} 个"})
    out = pd.DataFrame(rows)
    write_csv(out, "global_stats_check.csv")
    ref = pd.read_csv(MANUAL / "moe_global_stats.csv")
    for _, r in ref[ref["metric"].str.startswith("share_schools_no_ballot")].iterrows():
        ph = r["metric"].rsplit("_", 1)[-1]
        mine = out[(out["check"] == "share_schools_no_ballot") & (out["reg_year"] == int(r["reg_year"])) & (out["phase"] == ph)]
        log.info("%s %s：笔记中 %.3f，复算 %s", r["reg_year"], ph, float(r["value"]), mine["value"].tolist())


if __name__ == "__main__":
    main()
