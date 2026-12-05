"""小一报名规则模拟器：输入每校每阶段的报名人数（按身份 × 距离档分组），输出各阶段学位、录取、抽签档位和中签率。

这是整个预测方案的"地基"：规则是 MOE 公开的、确定的，写成代码比让模型去学更准，而且 2027 年的新规则
（2C 保留 60 个、12 所学校双轨制）历史上从未出现，只能靠代码实现。

规则（2022 年起；2027 年起的变化在 Rules 里开关）：
  · 学位总数 V。Phase 1 先录取；之后给 2B 预留 20 个、给 2C 预留 40 个（2027 起 60 个；P1 学位 < 180 的学校仍为 40）
  · 2A 学位 = V − Phase 1 录取 − 预留
  · 2A 剩下的学位：1/3 给 2B、2/3 给 2C（四舍五入；历史复现 94%）
  · 2B 剩下的全部给 2C；2C 剩下的给 2C(S)
  · 每个阶段内的顺序：公民 1km 内 → 1–2km → 2km 外 → 永久居民 1km 内 → 1–2km → 2km 外
    某一组装不下就在这一组抽签，后面的组全部落选
  · 双轨制（仅 2C）：2C 学位平分给"≤2km"和">2km"两条轨道；轨道内不按距离排序，只分公民 / 永久居民；
    一条轨道公民录完还有剩余，转给另一条轨道的公民；所有公民录完后，剩余学位再平分给两条轨道的永久居民
  · 永久居民名额上限（PR cap）MOE 不公布具体数字，这里不建模

历史数据里 2C 的实际学位通常比公式多 0–4 个（推测是前面阶段有人退出、学位退回），用 slack_2c 参数表示。

用法：
    python src/simulator.py            # 用 2022–2026 年真实报名人数做复现检验，结果写到 data/processed/sim_validation_*.csv
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

GROUPS = ["SC<1", "SC1-2", "SC>2", "PR<1", "PR1-2", "PR>2"]
PHASES = ["1", "2A", "2B", "2C"]


@dataclass
class Rules:
    reserved_2b: int = 20
    reserved_2c: int = 40
    two_track: bool = False
    slack_2a: float = 0.0   # 2A 实际学位比公式多出的部分（历史上偶尔 +1）
    slack_2c: float = 0.0   # 2C 实际学位比公式多出的部分（历史上常见 +0~4）

    @classmethod
    def for_year(cls, reg_year: int, total_vacancy: int, two_track_school: bool = False, **kw) -> "Rules":
        if reg_year < 2014:
            r2b, r2c = 0, 0
        elif reg_year < 2022:
            r2b, r2c = 20, 20
        elif reg_year < 2027:
            r2b, r2c = 20, 40
        else:
            r2b, r2c = 20, (60 if total_vacancy >= 180 else 40)
        return cls(reserved_2b=r2b, reserved_2c=r2c, two_track=two_track_school and reg_year >= 2027, **kw)


@dataclass
class PhaseResult:
    vacancy: float
    applied: float
    taken: float
    band: str | None = None          # 抽签发生在哪一组；"X#" = 这一组刚好录满、后面全部落选（不抽签）
    ballot_applicants: float = 0.0
    ballot_vacancies: float = 0.0
    chance: float | None = None      # 抽签组的中签率
    detail: dict = field(default_factory=dict)  # 双轨制时各轨道的结果

    @property
    def balloted(self) -> bool:
        return self.band is not None and not self.band.endswith("#")


def allocate(vacancy: float, counts: dict[str, float], order: list[str] = GROUPS) -> PhaseResult:
    """按优先顺序逐组录取。counts 可以是小数（期望人数），也可以是整数。"""
    applied = float(sum(counts.get(g, 0) for g in order))
    left = float(vacancy)
    for i, g in enumerate(order):
        n = float(counts.get(g, 0))
        if n <= 0:
            continue
        if n <= left + 1e-9:
            left -= n
            rest = sum(counts.get(h, 0) for h in order[i + 1:])
            if left <= 1e-9 and rest > 0:
                return PhaseResult(vacancy, applied, vacancy, band=g + "#")
            continue
        return PhaseResult(vacancy, applied, vacancy, band=g, ballot_applicants=n, ballot_vacancies=left,
                           chance=left / n)
    return PhaseResult(vacancy, applied, applied)


def allocate_two_track(vacancy: float, counts: dict[str, float]) -> PhaseResult:
    """双轨制 2C。counts 用同样的 6 个组；≤2km = <1 和 1–2 两组之和。"""
    sc = {"near": counts.get("SC<1", 0) + counts.get("SC1-2", 0), "far": counts.get("SC>2", 0)}
    pr = {"near": counts.get("PR<1", 0) + counts.get("PR1-2", 0), "far": counts.get("PR>2", 0)}
    cap = {"near": np.ceil(vacancy / 2), "far": vacancy - np.ceil(vacancy / 2)}
    # 第一轮：各轨道内公民
    adm = {t: min(sc[t], cap[t]) for t in cap}
    spare = {t: cap[t] - adm[t] for t in cap}
    # 一条轨道有剩余 → 给另一条轨道还没录上的公民
    for t, o in (("near", "far"), ("far", "near")):
        extra = min(spare[t], sc[o] - adm[o])
        if extra > 0:
            adm[o] += extra
            spare[t] -= extra
    sc_left = sum(spare.values())
    det = {}
    for t in cap:
        det[f"sc_{t}_applied"] = sc[t]
        det[f"sc_{t}_admitted"] = adm[t]
        det[f"sc_{t}_chance"] = adm[t] / sc[t] if sc[t] > 0 else None
    # 第二轮：剩余学位平分给两条轨道的永久居民；一边用不完给另一边
    pcap = {"near": np.ceil(sc_left / 2), "far": sc_left - np.ceil(sc_left / 2)}
    padm = {t: min(pr[t], pcap[t]) for t in pcap}
    for t, o in (("near", "far"), ("far", "near")):
        extra = min(pcap[t] - padm[t], pr[o] - padm[o])
        if extra > 0:
            padm[o] += extra
            pcap[t] -= extra
    for t in pcap:
        det[f"pr_{t}_applied"] = pr[t]
        det[f"pr_{t}_admitted"] = padm[t]
    taken = sum(adm.values()) + sum(padm.values())
    applied = sum(sc.values()) + sum(pr.values())
    # 汇总成一个"档位"，便于和单轨学校比较：公民没录完 → "SC"；公民录完、永久居民没录完 → "PR"
    if sum(adm.values()) < sum(sc.values()) - 1e-9:
        band = "SC"
        ba, bv = sum(sc.values()), sum(cap.values())
    elif taken < applied - 1e-9:
        band = "PR" if sc_left > 0 else "SC#"
        ba, bv = sum(pr.values()), sc_left
    else:
        band, ba, bv = None, 0.0, 0.0
    chance = (bv / ba) if band in ("SC", "PR") and ba > 0 else None
    return PhaseResult(vacancy, applied, taken, band=band, ballot_applicants=ba if band else 0.0,
                       ballot_vacancies=bv if band else 0.0, chance=chance, detail=det)


def as_counts(x) -> dict[str, float]:
    """允许只给一个总数（全部当作公民 1km 内）——只用于学位流转检验，不影响"是否超额"。"""
    return x if isinstance(x, dict) else {"SC<1": float(x)}


def simulate_school(total_vacancy: float, applicants: dict[str, dict | float], rules: Rules) -> dict[str, PhaseResult]:
    """一所学校一年的完整流程。applicants: {"1": ..., "2A": ..., "2B": ..., "2C": ..., "2CS": ...}"""
    res: dict[str, PhaseResult] = {}
    reserved = rules.reserved_2b + rules.reserved_2c
    res["1"] = allocate(total_vacancy - reserved, as_counts(applicants.get("1", 0)))
    after1 = total_vacancy - res["1"].taken
    v2a = max(0.0, after1 - reserved) + rules.slack_2a
    res["2A"] = allocate(v2a, as_counts(applicants.get("2A", 0)))
    left_2a = v2a - res["2A"].taken
    to_2b = float(np.round(left_2a / 3))
    v2b = min(rules.reserved_2b, after1) + to_2b
    res["2B"] = allocate(v2b, as_counts(applicants.get("2B", 0)))
    v2c = max(0.0, min(rules.reserved_2c, after1 - rules.reserved_2b)) + (left_2a - to_2b) + (v2b - res["2B"].taken) + rules.slack_2c
    c2c = as_counts(applicants.get("2C", 0))
    res["2C"] = allocate_two_track(v2c, c2c) if rules.two_track else allocate(v2c, c2c)
    v2cs = v2c - res["2C"].taken
    res["2CS"] = allocate(v2cs, as_counts(applicants.get("2CS", 0)))
    return res


# ---------------------------------------------------------------- 历史复现检验

def _history() -> pd.DataFrame:
    from common import PROCESSED
    h = pd.read_csv(PROCESSED / "p1_phase_history.csv")
    return h[h["phase"].isin(PHASES + ["2CS"])]


def validate_flow(years=range(2022, 2027)) -> pd.DataFrame:
    """检验 1：给定真实的 Phase 1 / 2A / 2B / 2C 报名人数，模拟出的各阶段学位与真实值是否一致；是否抽签是否一致。

    比较三种 slack：0；固定 +1（历史中位数）；"该校上一年的实际 − 公式"（预测时也能拿到）。
    """
    h = _history()
    w = h.pivot_table(index=["slug", "year", "total_vacancy"], columns="phase",
                      values=["vacancy", "applied", "taken"]).reset_index()
    w.columns = ["_".join(c).strip("_") for c in w.columns]
    rows = []
    prev_slack = {}
    for r in w.sort_values("year").itertuples():
        g = r._asdict()
        if g["year"] not in years and g["year"] != min(years) - 1:
            continue
        app = {p: g.get(f"applied_{p}", 0) for p in ["1", "2A", "2B", "2C", "2CS"]}
        app = {p: (0.0 if pd.isna(v) else v) for p, v in app.items()}
        base = simulate_school(g["total_vacancy"], app, Rules.for_year(g["year"], g["total_vacancy"]))
        slack = g.get("vacancy_2C", np.nan) - base["2C"].vacancy
        sl = prev_slack.get(g["slug"], 0.0)
        prev_slack[g["slug"]] = slack if not pd.isna(slack) else 0.0
        if g["year"] not in years:
            continue
        sim = simulate_school(g["total_vacancy"], app, Rules.for_year(g["year"], g["total_vacancy"], slack_2c=max(sl, 0)))
        sim1 = simulate_school(g["total_vacancy"], app, Rules.for_year(g["year"], g["total_vacancy"], slack_2c=1))
        for p in ["2A", "2B", "2C"]:
            av, aa = g.get(f"vacancy_{p}"), g.get(f"applied_{p}")
            if pd.isna(av):
                continue
            rows.append({"slug": g["slug"], "year": g["year"], "phase": p,
                         "vac_actual": av, "vac_sim": sim[p].vacancy, "vac_sim_noslack": base[p].vacancy,
                         "vac_sim_slack1": sim1[p].vacancy,
                         "applied": aa, "ballot_actual": (aa or 0) > av,
                         "ballot_sim": (aa or 0) > sim[p].vacancy})
    return pd.DataFrame(rows)


def validate_bands(years=range(2022, 2027)) -> pd.DataFrame:
    """检验 2（"神谕"检验）：抽签行里，用公开的"抽签人数"和"抽签学位"反推出抽签组之前的人数，
    再喂给 allocate()，看能否复现 MOE 公布的档位和中签率。它检验的是排序逻辑本身。

    同时输出每行反推的"人数结构"（抽签组之前 / 抽签组 / 之后），这是以后训练"分组占比模型"的标签。
    """
    h = _history()
    h = h[h["year"].isin(years) & h["phase"].isin(["2A", "2B", "2C"]) & h["ballot_code"].notna()].copy()
    rows = []
    for r in h.itertuples():
        code = str(r.ballot_code)
        g = code.rstrip("#")
        if g == "SC<2":
            g = "SC1-2"   # "公民 2km 内全部录取"——在三档体系里相当于 1–2km 这一组刚好录满
        if g == "PR<2":
            g = "PR1-2"
        if g == "SC":
            g = "SC>2"
        if g not in GROUPS:
            continue
        i = GROUPS.index(g)
        if code.endswith("#"):
            ahead = r.vacancy
            counts = {g: ahead, GROUPS[min(i + 1, 5)]: max(r.applied - ahead, 1)} if i < 5 else {g: ahead}
            want = g + "#"
        else:
            if pd.isna(r.ballot_applicants) or pd.isna(r.ballot_vacancies):
                continue
            ahead = r.vacancy - r.ballot_vacancies
            counts = {GROUPS[0] if i > 0 else "x": ahead} if i > 0 else {}
            counts[g] = r.ballot_applicants
            rest = r.applied - ahead - r.ballot_applicants
            if i < 5 and rest > 0:
                counts[GROUPS[i + 1]] = rest
            want = g
        sim = allocate(r.vacancy, counts)
        rows.append({"slug": r.slug, "year": r.year, "phase": r.phase, "code": code, "vacancy": r.vacancy,
                     "applied": r.applied, "ahead_of_band": ahead,
                     "in_band": r.ballot_applicants if not code.endswith("#") else np.nan,
                     "behind_band": (r.applied - ahead - (r.ballot_applicants or 0)) if not code.endswith("#") else np.nan,
                     "band_sim": sim.band, "band_ok": sim.band == want,
                     "chance_actual": r.ballot_chance, "chance_sim": sim.chance})
    return pd.DataFrame(rows)


def monte_carlo(total_vacancy: float, draw_applicants, rules: Rules, n: int = 1000, seed: int = 0) -> pd.DataFrame:
    """蒙特卡洛：draw_applicants(rng) 每次返回一份 {阶段: {组: 人数}}（来自需求模型的预测分布），
    返回每次模拟的 2C 学位、是否抽签、抽签档位、中签率。汇总即得"抽签概率""最可能的档位"等。"""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        r = simulate_school(total_vacancy, draw_applicants(rng), rules)
        for p in ("2A", "2B", "2C"):
            out.append({"phase": p, "vacancy": r[p].vacancy, "applied": r[p].applied, "balloted": r[p].balloted,
                        "band": r[p].band or "none", "chance": r[p].chance})
    return pd.DataFrame(out)


def what_if_2027(year: int = 2026) -> pd.DataFrame:
    """把某一年的真实报名人数，放到 2027 年的规则下重跑（2C 保留 60 个），看各阶段学位和是否抽签怎么变。
    双轨制需要按距离的人数结构，这里不涉及（只看学位流转）。注意：真实情况下家长会因为新规则调整报名策略。"""
    h = _history()
    w = h[h["year"] == year].pivot_table(index=["slug", "total_vacancy"], columns="phase", values="applied").reset_index()
    rows = []
    for g in w.to_dict("records"):
        app = {p: (0.0 if pd.isna(g.get(p)) else g.get(p)) for p in ["1", "2A", "2B", "2C", "2CS"]}
        old = simulate_school(g["total_vacancy"], app, Rules.for_year(year, g["total_vacancy"]))
        new = simulate_school(g["total_vacancy"], app, Rules.for_year(2027, g["total_vacancy"]))
        # 上限情景：2A、2B 因学位变少而"新增的落选者"全部回到本校 2C 再报一次
        extra = sum(max(0, (new[p].applied - new[p].taken) - (old[p].applied - old[p].taken)) for p in ("2A", "2B"))
        app_c = dict(app, **{"2C": app["2C"] + extra})
        cas = simulate_school(g["total_vacancy"], app_c, Rules.for_year(2027, g["total_vacancy"]))
        for p in ("2A", "2B", "2C"):
            rows.append({"slug": g["slug"], "phase": p, "applied": app[p], "vac_old": old[p].vacancy,
                         "vac_new": new[p].vacancy, "ballot_old": app[p] > old[p].vacancy,
                         "ballot_new": app[p] > new[p].vacancy,
                         "applied_cascade": app_c[p], "ballot_new_cascade": app_c[p] > cas[p].vacancy})
    return pd.DataFrame(rows)


def main():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from common import PROCESSED, log, write_csv

    f = validate_flow()
    write_csv(f, "sim_validation_flow.csv")
    for p, d in f.groupby("phase"):
        acc = {k: (100 * (d[c] == d.vac_actual).mean(), 100 * ((d[c] - d.vac_actual).abs() <= 2).mean())
               for k, c in (("slack0", "vac_sim_noslack"), ("slack1", "vac_sim_slack1"), ("上年slack", "vac_sim"))}
        log.info("学位流转 %s：%s；是否抽签一致 %.1f%%", p,
                 "，".join(f"{k} 完全一致 {a:.1f}% / 误差≤2 {b:.1f}%" for k, (a, b) in acc.items()),
                 100 * (d.ballot_sim == d.ballot_actual).mean())
    b = validate_bands()
    write_csv(b, "sim_validation_bands.csv")
    ok = b.dropna(subset=["chance_actual", "chance_sim"])
    log.info("档位复现：%.1f%%（%d 行）；中签率误差中位数 %.3f",
             100 * b.band_ok.mean(), len(b), (ok.chance_sim - ok.chance_actual).abs().median() if len(ok) else np.nan)

    wi = what_if_2027()
    write_csv(wi, "sim_what_if_2027.csv")
    for p, d in wi.groupby("phase"):
        log.info("2026 年报名人数套用 2027 规则 · %s：平均学位 %.1f → %.1f；需要抽签的学校 %d → %d（落选者回流本校 2C 的上限情景：%d）",
                 p, d.vac_old.mean(), d.vac_new.mean(), d.ballot_old.sum(), d.ballot_new.sum(), d.ballot_new_cascade.sum())

    # 双轨制示例：MOE 附件里的例子 —— 60 个学位，≤2km 40 人、>2km 25 人
    ex = allocate_two_track(60, {"SC<1": 40, "SC>2": 25})
    log.info("双轨制示例（MOE）：%s", {k: v for k, v in ex.detail.items() if v is not None})


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    main()
