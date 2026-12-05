"""用 OneMap 反向地理编码，给学校 2km 内的公寓地块补上楼盘名和邮编。

需要 OneMap token（免费注册）。只从环境变量读取，不写入任何文件：
    export ONEMAP_TOKEN=...        # 或 ONEMAP_EMAIL / ONEMAP_PASSWORD
没有 token 时直接跳过，不影响其他步骤。

输出：data/processed/condo_parcel_names.csv（pid, building_name, postal_code, road, n_buildings）
缓存：data/raw/onemap/revgeo/<pid>.json（已查过的地块不重复请求）
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter

import numpy as np
import pandas as pd
import requests

from common import PROCESSED, RAW, log, write_csv
from onemap import token

URL = "https://www.onemap.gov.sg/api/public/revgeocode"
# 反向地理编码会返回附近所有建筑，包括寺庙、地铁站、商场等；这些不是住宅楼盘名，排除
NON_RES = re.compile(r"\b(SCHOOL|PRE-?SCHOOL|KINDERGARTEN|CHILD ?CAR[DE]|CHURCH|TEMPLE|MOSQUE|MASJID|MRT|LRT|STATION|"
                     r"CLINIC|HOSPITAL|POLYCLINIC|SUBSTATION|SHOPPING|MALL|PLAZA|COMMUNITY CLUB|CC|MARKET|HAWKER|"
                     r"FOOD CENTRE|POLICE|FIRE|CENTRE|CENTER|COMPLEX|HOTEL|OFFICE|INDUSTRIAL|FACTORY|WAREHOUSE|"
                     r"CARPARK|CAR PARK|PETROL|SHELL|ESSO|CALTEX|SPC|BUS|INTERCHANGE|LIBRARY|STADIUM|SPORTS|"
                     r"HDB|NURSING|HOME FOR|ASSOCIATION|CLAN|HALL|BUILDING|TOWER|MEDICAL|DENTAL)\b")
CACHE = RAW / "onemap" / "revgeo"


def lookup(tk: str, pid: int, lat: float, lon: float, buffer: int) -> list[dict]:
    f = CACHE / f"{pid}.json"
    if f.exists():
        return json.loads(f.read_text())
    for k in range(5):
        r = requests.get(URL, params={"location": f"{lat},{lon}", "buffer": buffer, "addressType": "All",
                                      "otherFeatures": "N"}, headers={"Authorization": tk}, timeout=30)
        if r.status_code == 429:
            time.sleep(10 * (k + 1)); continue
        r.raise_for_status()
        res = r.json().get("GeocodeInfo", [])
        f.write_text(json.dumps(res))
        time.sleep(0.9)  # 4 个并发 × 每个约 1 次/秒 ≈ 240 次/分钟，不超过 OneMap 限速（250 次/分钟）
        return res
    return []


def main(refresh: bool = False):
    tk = token()
    if not tk:
        log.warning("没有 OneMap token，跳过公寓楼盘名补全")
        return
    CACHE.mkdir(parents=True, exist_ok=True)
    near = pd.read_csv(PROCESSED / "school_nearby_housing.csv", usecols=["kind", "pid"])
    pids = set(near.loc[near["kind"] == "condo", "pid"].dropna().astype(int))
    par = pd.read_csv(PROCESSED / "res_parcels.csv")
    par = par[par["pid"].isin(pids)]
    log.info("待查公寓地块 %d 块（已缓存 %d）", len(par), sum((CACHE / f"{p}.json").exists() for p in par["pid"]))
    from concurrent.futures import ThreadPoolExecutor

    def one(r):
        buf = int(np.clip(np.sqrt(r.area_m2) / 2, 30, 300))
        try:
            return r.pid, lookup(tk, r.pid, r.lat, r.lon, buf)
        except requests.RequestException as e:
            log.warning("OneMap 请求失败（pid=%s；token 过期时会全部失败）：%s", r.pid, e)
            return r.pid, None

    rows, failed = [], 0
    with ThreadPoolExecutor(4) as ex:
        for i, (pid, res) in enumerate(ex.map(one, par.itertuples())):
            if res is None:
                failed += 1
                continue
            names = [g.get("BUILDINGNAME") for g in res if g.get("BUILDINGNAME") not in (None, "", "NIL")
                     and not NON_RES.search(g.get("BUILDINGNAME"))]
            if names:
                top = Counter(names).most_common(1)[0][0]
                g = next(g for g in res if g.get("BUILDINGNAME") == top)
                rows.append({"pid": pid, "building_name": top, "postal_code": g.get("POSTALCODE"),
                             "road": g.get("ROAD"), "n_buildings": len(set(names))})
            if i % 500 == 0:
                log.info("… %d / %d", i, len(par))
    log.info("有楼盘名 %d / %d 块；请求失败 %d", len(rows), len(par), failed)
    write_csv(pd.DataFrame(rows), "condo_parcel_names.csv")


if __name__ == "__main__":
    main()
