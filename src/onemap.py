"""OneMap（SLA）工具：地址 → 坐标，以及"某地址到各校边界的距离"。

OneMap 的搜索接口现在需要 token（免费注册：https://www.onemap.gov.sg/apidocs/register）。
设置环境变量后可用：
    export ONEMAP_EMAIL=...  ONEMAP_PASSWORD=...
本项目训练阶段 *不依赖* OneMap（学校坐标来自 sgschooling，组屋坐标来自 HDB 官方楼栋数据）；
它只在"给某个家长地址算个人录取概率"时用到。没有 token 时，组屋地址可直接用 hdb_blocks.csv 查坐标。

用法：
    python onemap.py "Blk 338B Yishun Street 31"
"""
from __future__ import annotations

import os
import sys

import pandas as pd
import requests

from common import PROCESSED, log
from geo import dist_to_polygon, load_features, to_xy

API = "https://www.onemap.gov.sg/api"


def token() -> str | None:
    if os.environ.get("ONEMAP_TOKEN"):
        return os.environ["ONEMAP_TOKEN"]
    email, pw = os.environ.get("ONEMAP_EMAIL"), os.environ.get("ONEMAP_PASSWORD")
    if not (email and pw):
        return None
    r = requests.post(f"{API}/auth/post/getToken", json={"email": email, "password": pw}, timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]


def geocode(address: str) -> tuple[float, float] | None:
    # 先查本地组屋表（邮编或 "门牌 街道"）
    hdb = pd.read_csv(PROCESSED / "hdb_blocks.csv", dtype={"postal_code": str, "blk_no": str})
    a = address.upper()
    hit = hdb[hdb["postal_code"] == a.strip()]
    if hit.empty:
        hit = hdb[[f"{b} {s}" in a for b, s in zip(hdb["blk_no"], hdb["street"])]]
    if len(hit) == 1:
        return float(hit["lat"].iloc[0]), float(hit["lon"].iloc[0])
    tk = token()
    if not tk:
        log.warning("本地组屋表没找到，且没有 OneMap token（见文件头说明）")
        return None
    r = requests.get(f"{API}/common/elastic/search", params={"searchVal": address, "returnGeom": "Y",
                                                             "getAddrDetails": "Y", "pageNum": 1},
                     headers={"Authorization": tk}, timeout=60)
    r.raise_for_status()
    res = r.json().get("results") or []
    return (float(res[0]["LATITUDE"]), float(res[0]["LONGITUDE"])) if res else None


def distances(lat: float, lon: float) -> pd.DataFrame:
    """地址到每所学校"校园边界"的距离（米），以及 MOE 距离档。"""
    x, y = to_xy([lon], [lat])
    rows = []
    for f in load_features(PROCESSED / "school_boundaries.geojson"):
        d = float(dist_to_polygon(x, y, f["geometry"])[0])
        rows.append({"slug": f["properties"]["slug"], "dist_m": round(d),
                     "band": "<1km" if d <= 1000 else ("1-2km" if d <= 2000 else ">2km")})
    return pd.DataFrame(rows).sort_values("dist_m")


if __name__ == "__main__":
    addr = " ".join(sys.argv[1:]) or "738907"
    ll = geocode(addr)
    print(addr, "→", ll)
    if ll:
        print(distances(*ll).head(15).to_string(index=False))
