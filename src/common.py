"""公共工具：路径、带缓存和重试的下载、data.gov.sg / SingStat 接口封装。"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
MANUAL = DATA / "manual"
for _d in (RAW, PROCESSED, MANUAL):
    _d.mkdir(parents=True, exist_ok=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("sgp1")

_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0 (sg-p1-predict research script)"


def http_get(url: str, *, params=None, retries: int = 5, timeout: int = 600, **kw) -> requests.Response:
    """GET，遇到 429/5xx/网络错误时指数退避重试。"""
    delay = 2.0
    for attempt in range(1, retries + 1):
        try:
            r = _session.get(url, params=params, timeout=timeout, **kw)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code is not None and 400 <= code < 500 and code != 429:
                raise
            if attempt == retries:
                raise
            log.warning("GET %s 失败 (%s)，%.0fs 后重试 %d/%d", url[:90], str(e)[:120], delay, attempt, retries)
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")


def download(url: str, dest: Path, *, refresh: bool = False, params=None) -> Path:
    """下载到 dest；已存在则跳过（除非 refresh=True）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not refresh:
        log.info("缓存命中 %s", dest.relative_to(ROOT))
        return dest
    r = http_get(url, params=params)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    log.info("已下载 %s (%.1f KB)", dest.relative_to(ROOT), dest.stat().st_size / 1024)
    return dest


# ---------------- data.gov.sg ----------------

def datagov_download(dataset_id: str, dest: Path, *, refresh: bool = False) -> Path:
    """通过 poll-download 接口下载 data.gov.sg 数据集（CSV / GeoJSON）。"""
    if dest.exists() and dest.stat().st_size > 0 and not refresh:
        log.info("缓存命中 %s", dest.relative_to(ROOT))
        return dest
    base = f"https://api-open.data.gov.sg/v1/public/api/datasets/{dataset_id}"
    initiated = False
    wait = 5.0
    for _ in range(40):
        r = _session.get(f"{base}/poll-download", timeout=60)
        if r.status_code == 429:  # 匿名调用限流：放慢节奏
            log.info("data.gov.sg 限流，等待 %.0fs", wait)
            time.sleep(wait)
            wait = min(wait * 1.5, 60)
            continue
        data = (r.json() or {}).get("data") or {}
        # CSV 返回 status=DOWNLOAD_SUCCESS；GeoJSON 只返回 url
        if data.get("url") and data.get("status", "DOWNLOAD_SUCCESS") == "DOWNLOAD_SUCCESS":
            return download(data["url"], dest, refresh=True)
        if not initiated:  # 大文件需要先 initiate-download，生成后再 poll
            r2 = _session.get(f"{base}/initiate-download", timeout=60)
            initiated = True
            if r2.ok and ((r2.json() or {}).get("data") or {}).get("url"):
                return download(r2.json()["data"]["url"], dest, refresh=True)
        time.sleep(wait)
    raise RuntimeError(f"data.gov.sg 数据集 {dataset_id} 下载未就绪（可稍后重跑）")


# ---------------- SingStat Table Builder ----------------

def singstat_table(table_id: str, dest: Path, *, refresh: bool = False) -> dict:
    """下载 SingStat Table Builder 表格 JSON。"""
    if dest.exists() and not refresh:
        log.info("缓存命中 %s", dest.relative_to(ROOT))
        return json.loads(dest.read_text())
    r = http_get(f"https://tablebuilder.singstat.gov.sg/api/table/tabledata/{table_id}", params={"limit": 5000})
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(r.text)
    log.info("已下载 SingStat %s", table_id)
    return r.json()


def singstat_to_long(js: dict):
    """把 Table Builder 的 JSON 摊平成长表：series, level, key(年份/类别), value。"""
    import pandas as pd

    rows = []
    names: dict[str, str] = {}  # seriesNo → rowText，用来拼出 "父 | 子" 的完整名字
    for it in js["Data"]["row"]:
        no = str(it.get("seriesNo", ""))
        names[no] = it.get("rowText")
        parts = no.split(".")
        path = [names.get(".".join(parts[:i + 1]), "") for i in range(len(parts))]
        series = " | ".join(p for p in path if p)
        for c in it.get("columns") or []:
            rows.append({"series_no": no, "series": series, "unit": it.get("uoM"),
                         "key": c.get("key"), "value": c.get("value")})
    df = pd.DataFrame(rows)
    df["value"] = pd.to_numeric(df["value"].replace({"na": None, "-": None}), errors="coerce")
    return df


def write_csv(df, name: str) -> Path:
    path = PROCESSED / name
    df.to_csv(path, index=False)
    log.info("写出 %s（%d 行）", path.relative_to(ROOT), len(df))
    return path
