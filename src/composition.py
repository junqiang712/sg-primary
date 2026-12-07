"""第 1 步：估计每校每阶段报名者的"身份 × 距离档"结构。

为什么需要：模拟器要算出抽签卡在哪一档、双轨制两条轨道各有多少人，就得知道报名者里
公民 1km 内 / 1–2km / 2km 外、永久居民 1km 内 / 1–2km / 2km 外 各占多少。MOE 不公布这个结构。

能用的信息（都来自 MOE 公布的抽签结果）：
  精确行  抽签档内人数已公布（2024–2025 年为主）→ 能反推"抽签档之前 / 档内 / 档后"三段的准确人数
          例：2C 在"公民 1km 内"抽签，档内 60 人 → 公民 1km 内正好 60 人，其余档合计 = 报名 − 60
          "X#"（这一组刚好录满）→ 这一组及之前合计 = 学位数，之后合计 = 报名 − 学位
  区间行  只公布抽签落在哪一档（2019–2023、2026 年）→ 只知道"档之前 < 学位 ≤ 档及之前"，用来做样本外检验

模型（每个阶段单独拟合）：
  6 组的占比 = softmax(η)，η_g = a_g + x·b_g + u_school,g
  x：周边 1km / 1–2km 适龄儿童数（对数）、本阶段报名人数（对数）、2km 内私宅儿童占比、去年 2C 超额比
  u_school：学校自身偏移（只作用在"公民 1km 内"和"永久居民"两个方向上），带收缩，
            有精确观测的学校会被拉向自己的历史，没有的回到总体模型
  似然：分组多项分布（每段人数 × log 该段占比之和），每行按 min(报名, 100)/报名 降权，防止大校主导

输出：
  data/processed/composition_params.json     模型参数
  data/processed/school_composition.csv      每校 × 年 × 阶段的 6 组占比（2019–2027）
  data/processed/composition_validation.csv  逐行检验：给定真实报名人数和学位，预测的抽签档位 vs 真实档位

    python src/composition.py
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from common import PROCESSED, log, write_csv
from simulator import GROUPS, allocate

PHASES = ["2A", "2B", "2C"]
FEATS = ["lk1", "lk12", "lN", "priv", "lagr"]
SCHOOL_DIRS = [0, 3]   # 学校偏移作用的方向：对"公民 1km 内"相对其他组、对"永久居民"整体
CODE_ALIAS = {"SC<2": "SC1-2", "PR<2": "PR1-2", "SC": "SC>2"}


def norm_code(code: str) -> tuple[str, bool]:
    exact_full = code.endswith("#")
    g = code.rstrip("#")
    return CODE_ALIAS.get(g, g), exact_full


# ---------------------------------------------------------------- 数据

def load() -> pd.DataFrame:
    h = pd.read_csv(PROCESSED / "p1_phase_history.csv")
    h = h[h["phase"].isin(PHASES) & (h["year"] >= 2019)].copy()
    t = pd.read_csv(PROCESSED / "train_school_year.csv")
    t = t.rename(columns={"reg_year": "year"})
    cols = ["slug", "year", "kids_r1", "kids_r12", "private_kid_share_2km", "ratio_2C_lag1", "label_ok"]
    h = h.merge(t[cols], on=["slug", "year"], how="left")
    h = h[h["label_ok"].fillna(True).astype(bool) & h["applied"].gt(0) & h["vacancy"].notna()]
    return h


def features(d: pd.DataFrame, stats: dict | None = None) -> tuple[np.ndarray, dict]:
    x = pd.DataFrame({
        "lk1": np.log1p(d["kids_r1"]),
        "lk12": np.log1p(d["kids_r12"]),
        "lN": np.log(d["applied"].clip(lower=1)),
        "priv": d["private_kid_share_2km"],
        "lagr": d["ratio_2C_lag1"].clip(upper=5),
    })
    if stats is None:
        stats = {c: (float(x[c].median()), float(x[c].std() or 1.0)) for c in FEATS}
    for c in FEATS:
        m, s = stats[c]
        x[c] = (x[c].fillna(m) - m) / s
    return x[FEATS].to_numpy(float), stats


def segments(r) -> list[tuple[list[int], float]] | None:
    """把一条抽签记录变成"若干组 → 人数"的分段观测（只对精确行）。"""
    g, full = norm_code(str(r.ballot_code))
    if g not in GROUPS:
        return None
    i = GROUPS.index(g)
    if full:  # 这一组刚好录满：前 i+1 组合计 = 学位
        a = float(r.vacancy)
        b = float(r.applied) - a
        segs = [(list(range(0, i + 1)), a)]
        if i < 5:
            segs.append((list(range(i + 1, 6)), max(b, 0.0)))
        return segs
    if pd.isna(r.ballot_applicants) or pd.isna(r.ballot_vacancies):
        return None
    ahead = float(r.vacancy - r.ballot_vacancies)
    inb = float(r.ballot_applicants)
    behind = float(r.applied) - ahead - inb
    if behind < -1:
        return None
    segs = []
    if i > 0:
        segs.append((list(range(0, i)), ahead))
    segs.append(([i], inb))
    if i < 5:
        segs.append((list(range(i + 1, 6)), max(behind, 0.0)))
    return segs


def censored(r) -> tuple[list[int], list[int]] | None:
    """只知道档位的行：返回（档之前的组，档及之前的组）。约束：前者人数 < 学位 ≤ 后者人数。"""
    if not isinstance(r.ballot_code, str):
        return None
    g, full = norm_code(r.ballot_code)
    if g not in GROUPS or full:
        return None
    i = GROUPS.index(g)
    return list(range(0, i)), list(range(0, i + 1))


# ---------------------------------------------------------------- 模型

class CompModel:
    def __init__(self, lam: float = 1.0, lam_school: float = 2.0):
        self.lam, self.lam_school = lam, lam_school

    def _unpack(self, w, ns):
        k = len(FEATS)
        a = np.concatenate([[0.0], w[:5]])
        B = np.vstack([np.zeros(k), w[5:5 + 5 * k].reshape(5, k)])
        U = w[5 + 5 * k:].reshape(ns, len(SCHOOL_DIRS)) if ns else np.zeros((0, len(SCHOOL_DIRS)))
        return a, B, U

    def _eta(self, X, sidx, a, B, U):
        eta = a[None, :] + X @ B.T
        if U.shape[0]:
            has = sidx >= 0
            # 方向 0：公民 1km 内（加在第 0 组）；方向 1：永久居民（加在 3/4/5 组）
            eta[has, 0] += U[sidx[has], 0]
            eta[has, 3:] += U[sidx[has], 1][:, None]
        return eta

    def fit(self, d: pd.DataFrame, use_school: bool = True, use_censored: bool = True,
            w_cens: float = 3.0, phi: float = 4.0):
        d = d.reset_index(drop=True)
        seg_all = d.apply(segments, axis=1)
        is_exact = seg_all.notna().to_numpy()
        cen_all = d.apply(censored, axis=1) if use_censored else pd.Series([None] * len(d))
        is_cen = (~is_exact) & cen_all.notna().to_numpy()
        dc = d[is_cen].reset_index(drop=True)
        cens = [c for c, k in zip(cen_all, is_cen) if k]
        rows = [(i, s) for i, s in enumerate(seg_all) if s]
        d = d.iloc[[i for i, _ in rows]].reset_index(drop=True)
        segs = [s for _, s in rows]
        X, self.stats = features(pd.concat([d, dc]))
        X, Xc = X[:len(d)], X[len(d):]
        self.schools = sorted(set(d["slug"]) | set(dc["slug"])) if use_school else []
        smap = {s: j for j, s in enumerate(self.schools)}
        sidx = d["slug"].map(smap).fillna(-1).astype(int).to_numpy()
        sidx_c = dc["slug"].map(smap).fillna(-1).astype(int).to_numpy()
        Mb = np.zeros((len(cens), 6))
        Mt = np.zeros((len(cens), 6))
        for r, (b, t) in enumerate(cens):
            Mb[r, b] = 1
            Mt[r, t] = 1
        Nc = dc["applied"].to_numpy(float)
        Vc = dc["vacancy"].to_numpy(float)
        from scipy.stats import norm
        wrow = (np.minimum(d["applied"], 100) / d["applied"]).to_numpy()
        # 把分段观测展开成矩阵：M[r, seg, g] = 1 表示该段包含 g 组
        S = max([len(s) for s in segs] + [1])
        M = np.zeros((len(segs), S, 6))
        C = np.zeros((len(segs), S))
        for r, s in enumerate(segs):
            for j, (gs, n) in enumerate(s):
                M[r, j, gs] = 1
                C[r, j] = n
        C *= wrow[:, None]
        ns, k = len(self.schools), len(FEATS)

        def nll(w):
            a, B, U = self._unpack(w, ns)
            eta = self._eta(X, sidx, a, B, U)
            eta -= eta.max(axis=1, keepdims=True)
            p = np.exp(eta)
            p /= p.sum(axis=1, keepdims=True)
            q = np.einsum("rsg,rg->rs", M, p) if len(segs) else np.zeros((0, 1))
            ll = (C * np.log(np.clip(q, 1e-12, None))).sum()
            if len(cens):
                ec = self._eta(Xc, sidx_c, a, B, U)
                ec -= ec.max(axis=1, keepdims=True)
                pc = np.exp(ec)
                pc /= pc.sum(axis=1, keepdims=True)
                qb, qt = (Mb * pc).sum(1), (Mt * pc).sum(1)
                sb = np.sqrt(phi * Nc * qb * (1 - qb) + 1.0)
                st = np.sqrt(phi * Nc * qt * (1 - qt) + 1.0)
                pr = norm.cdf((Vc - 0.5 - Nc * qb) / sb) - norm.cdf((Vc - 0.5 - Nc * qt) / st)
                ll += w_cens * np.log(np.clip(pr, 1e-6, None)).sum()
            pen = self.lam * (B[1:] ** 2).sum() + 0.01 * (a ** 2).sum() + self.lam_school * (U ** 2).sum()
            return -ll + pen

        w0 = np.zeros(5 + 5 * k + ns * len(SCHOOL_DIRS))
        w0[:5] = [-0.5, -0.5, -2.5, -2.5, -2.5]
        res = minimize(nll, w0, method="L-BFGS-B", options={"maxiter": 3000})
        self.a, self.B, self.U = self._unpack(res.x, ns)
        self.n_obs = len(segs) + len(cens)
        log.debug("拟合 %d 条精确 + %d 条区间观测、%d 所学校偏移：%s", len(segs), len(cens), ns,
                  "收敛" if res.success else res.message)
        return self

    def predict(self, d: pd.DataFrame) -> np.ndarray:
        X, _ = features(d, self.stats)
        smap = {s: j for j, s in enumerate(self.schools)}
        sidx = d["slug"].map(smap).fillna(-1).astype(int).to_numpy()
        eta = self._eta(X, sidx, self.a, self.B, self.U)
        eta -= eta.max(axis=1, keepdims=True)
        p = np.exp(eta)
        return p / p.sum(axis=1, keepdims=True)

    def to_json(self) -> dict:
        return {"groups": GROUPS, "features": FEATS, "feature_stats": self.stats, "intercept": self.a.tolist(),
                "coef": self.B.tolist(), "school_effects": dict(zip(self.schools, self.U.tolist())),
                "lam": self.lam, "lam_school": self.lam_school, "n_obs": self.n_obs}


# ---------------------------------------------------------------- 检验

def band_of(vacancy, applied, shares) -> str:
    """给定学位、报名总数和占比 → 用期望人数跑模拟器的排序逻辑，得到抽签档位。"""
    r = allocate(vacancy, dict(zip(GROUPS, applied * shares)))
    return r.band or "none"


def actual_band(code) -> str:
    if not isinstance(code, str):
        return "none"
    g, full = norm_code(code)
    return g + ("#" if full else "")


def same_band(pred: str, act: str) -> bool:
    """"X#"（刚好录满）与"下一组抽签""X 组抽签"之间只差一两个人，按档位本身比较：只看卡在哪一组。"""
    return pred.rstrip("#") == act.rstrip("#")


def predict_bands(m: CompModel, test: pd.DataFrame) -> pd.DataFrame:
    test = test[test["ballot_code"].notna()].copy()   # 只看真实抽签的行（档位只对抽签行有意义）
    P = m.predict(test)
    test["band_pred"] = [band_of(v, n, p) for v, n, p in zip(test["vacancy"], test["applied"], P)]
    test["band_actual"] = test["ballot_code"].map(actual_band)
    test["ok"] = [same_band(p, a) for p, a in zip(test["band_pred"], test["band_actual"])]
    for j, g in enumerate(GROUPS):
        test[f"p_{g}"] = P[:, j]
    return test


def main():
    d = load()
    out = []
    # 按时间往前预测：预测 Y 年只用 Y 年之前的数据（2019 起）。给定真实报名人数和学位，看档位是否算对
    for ph in PHASES:
        dp = d[d["phase"] == ph]
        last = dp[dp["ballot_code"].notna()].set_index(["slug", "year"])["ballot_code"].map(actual_band)
        for Y in range(2021, 2027):
            trn, tst = dp[dp["year"] < Y], dp[dp["year"] == Y]
            variants = [("全国平均占比", dict(lam=1e6), dict(use_school=False, use_censored=True)),
                        ("总体模型", dict(), dict(use_school=False, use_censored=True)),
                        ("总体+学校偏移", dict(), dict(use_school=True, use_censored=True))]
            for lab, kw_m, kw_f in variants:
                e = predict_bands(CompModel(**kw_m).fit(trn, **kw_f), tst)
                e["model"], e["test_year"] = lab, Y
                out.append(e)
            # 对照：去年这一阶段抽签卡在哪一档，今年就猜哪一档（去年没抽签的行记为猜错）
            e = tst[tst["ballot_code"].notna()].copy()
            e["band_actual"] = e["ballot_code"].map(actual_band)
            e["band_pred"] = [last.get((s_, Y - 1), "none") for s_ in e["slug"]]
            e["ok"] = [same_band(p, a) for p, a in zip(e["band_pred"], e["band_actual"])]
            e["model"], e["test_year"] = "照搬去年档位", Y
            out.append(e)
    v = pd.concat(out, ignore_index=True)
    keep = ["slug", "year", "phase", "vacancy", "applied", "ballot_code", "band_actual", "band_pred", "ok", "model",
            "test_year"] + [f"p_{g}" for g in GROUPS]
    write_csv(v[keep], "composition_validation.csv")
    summ = v.pivot_table(index=["phase", "model"], columns="test_year", values="ok", aggfunc="mean").round(3)
    summ["2022–2026"] = v[v["test_year"] >= 2022].groupby(["phase", "model"])["ok"].mean().round(3)
    log.info("抽签档位命中率（只看抽签的行；给定真实报名人数和学位；只用之前年份训练）：\n%s", summ.to_string())

    # 最终模型：每阶段用全部精确观测拟合，输出 2019–2027 每校占比
    t = pd.read_csv(PROCESSED / "train_school_year.csv").rename(columns={"reg_year": "year"})
    params, rows = {}, []
    for ph in PHASES:
        m = CompModel().fit(d[d["phase"] == ph], use_school=True, use_censored=True)
        params[ph] = m.to_json()
        g = t[t["year"] >= 2018][["slug", "year", "kids_r1", "kids_r12", "private_kid_share_2km", "ratio_2C_lag1",
                                  f"applied_{ph}"]].sort_values(["slug", "year"]).copy()
        # 预测年还没有报名人数：用该校去年的报名人数代入（第 2 步会换成模型预测值）
        g["applied"] = g[f"applied_{ph}"].fillna(g.groupby("slug")[f"applied_{ph}"].shift(1))
        g = g[(g["year"] >= 2019) & g["applied"].notna() & g["kids_r1"].notna()]
        P = m.predict(g)
        r = g[["slug", "year"]].assign(phase=ph, applied_used=g["applied"])
        for j, gr in enumerate(GROUPS):
            r[f"share_{gr}"] = P[:, j].round(4)
        r["share_le2km_SC"] = (P[:, 0] + P[:, 1]).round(4)
        r["share_gt2km_SC"] = P[:, 2].round(4)
        r["share_PR"] = P[:, 3:].sum(axis=1).round(4)
        r["school_effect"] = g["slug"].isin(m.schools).to_numpy()
        rows.append(r)
    (PROCESSED / "composition_params.json").write_text(json.dumps(params, ensure_ascii=False, indent=1))
    sc = pd.concat(rows, ignore_index=True).sort_values(["slug", "year", "phase"])
    write_csv(sc, "school_composition.csv")
    return v, sc


if __name__ == "__main__":
    main()
