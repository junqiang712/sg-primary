"""一键抓取 + 整理全部数据。

    python run_all.py              # 全部（已下载的走缓存）
    python run_all.py --refresh    # 强制重新下载
    python run_all.py --only moe kiasuparents   # 只跑某几步

顺序有依赖：p1_history → schools 必须先跑（后面靠它们做校名映射）；features 必须最后跑。
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

STEPS = [
    ("p1_history", "fetch_p1_history", "历年小一各校各阶段数据（sgschooling，2009–今）"),
    ("schools", "fetch_schools", "学校坐标 / 校园边界 / MOE 名录属性"),
    ("moe", "fetch_moe", "MOE 官方往年与实时页面、Wayback（可选）、新闻稿与国会答复"),
    ("kiasuparents", "fetch_kiasuparents", "KiasuParents 小一系列文章表格"),
    ("births", "fetch_births", "全国出生与生育率（SingStat）"),
    ("population", "fetch_population", "小区 × 单岁人口、住房类型（SingStat）"),
    ("hdb", "fetch_hdb", "组屋楼栋坐标 / 户数 / 建成年份；小区边界"),
    ("socio", "fetch_socioeconomic", "规划区收入 / 就业 / 学历 / 住房（GHS 2025、普查 2020）"),
    ("extras", "fetch_school_extras", "CCA / 特色项目 / 科目 / 教师 / 转售价格"),
    ("housing", "fetch_housing_detail", "私宅地块（URA 土地用途）/ 在建组屋 / 组屋出租记录"),
    ("features", "build_features", "整合成训练表"),
    ("onemap_names", "fetch_onemap_names", "OneMap 补公寓楼盘名（需 ONEMAP_TOKEN，可选）"),
    ("features2", "build_features", "带楼盘名重新生成住宅清单"),
    ("validate", "validate", "多来源交叉核对"),
    ("simulator", "simulator", "规则模拟器：历史复现检验 + 2027 规则情景"),
    ("composition", "composition", "第 1 步：各校报名者的身份 × 距离档结构"),
    ("qa", "qa", "数据质量检查 → data/processed/QA_REPORT.md"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    failed = []
    for key, mod, desc in STEPS:
        if a.only and key not in a.only:
            continue
        print(f"\n===== {key}: {desc} =====", flush=True)
        t0 = time.time()
        try:
            m = importlib.import_module(mod)
            if key == "p1_history":
                sys.argv = [mod] + (["--refresh"] if a.refresh else [])
                m.main()
            elif key in ("features", "features2", "validate", "onemap_names", "simulator", "composition", "qa"):
                m.main()
            else:
                m.main(a.refresh)
        except Exception as e:  # noqa: BLE001
            failed.append(key)
            print(f"[失败] {key}: {e}", flush=True)
        print(f"----- {key} 用时 {time.time() - t0:.0f}s", flush=True)
    if failed:
        print("\n以下步骤失败，可单独重跑：", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()
