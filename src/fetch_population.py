"""人口与住房（按规划区 / 小区 subzone）——来自 SingStat 年度人口文件。

抓取的表：
  A. Singapore Residents by Planning Area / Subzone, Single Year of Age and Sex（2011 至今，每年 6 月）
     → 每个小区每岁儿童人数。2028 年入学的孩子在 2026 年 6 月大多 4–5 岁
  B. Singapore Residents by Planning Area / Subzone, Age Group, Sex and Type of Dwelling
     → 各小区 0–4、5–9 岁儿童住在组屋还是私宅
  C. Residential Dwellings by Planning Area / Subzone and Type of Dwelling
     → 各小区组屋 / 公寓 / 有地住宅的住户数

输出：
  data/processed/pop_subzone_age.csv          year, pa, sz, age, sex, pop
  data/processed/pop_subzone_agegrp_dwelling.csv
  data/processed/dwellings_subzone_type.csv
"""
from __future__ import annotations

import io
import re
import zipfile

import pandas as pd

from common import RAW, download, http_get, log, write_csv

PAGE = "https://www.singstat.gov.sg/find-data/explore-data-themes/population/geographic-distribution/latest-news-data"
BASE = "https://www.singstat.gov.sg"



def list_links() -> list[tuple[str, str]]:
    """页面上所有 CSV/ZIP 链接（含折叠在页面 JSON 里的部分）。

    页面是 Next.js 渲染，折叠项的内容只在内嵌 JSON 中，无法可靠地按标题归类，
    所以这里先全部列出，下载后再按"列名"判断是哪张表（见 classify）。
    """
    r = http_get(PAGE)
    r.encoding = "utf-8"  # 否则 &nbsp; 会被错解成 Â
    html = r.text
    html = html.replace("\\u003c", "<").replace("\\u003e", ">").replace('\\"', '"').replace("\\u0026", "&")
    out: list[tuple[str, str]] = []
    for m in re.finditer(r'<a[^>]+href="(/files/[^"]+\.(?:csv|zip))"[^>]*>(.*?)</a>', html, re.S):
        label = " ".join(re.sub(r"<[^>]+>", " ", m.group(2)).split())
        if label.endswith("in csv") and m.group(1) not in {h for _, h in out}:
            out.append((label[:-7], m.group(1)))
    log.info("页面共 %d 个 CSV/ZIP 文件", len(out))
    return out


def classify(df: pd.DataFrame) -> str | None:
    cols = set(df.columns)
    if {"pa", "sz", "age", "sex", "pop"} <= cols and "dwelling" not in cols and "floor_area" not in cols:
        return "single_age"
    if {"pa", "sz", "age_group", "dwelling", "pop"} <= cols:
        return "agegrp_dwelling"
    if {"pa", "sz", "dwelling"} <= cols and "pop" not in cols:
        return "dwellings_type"
    return None


def _read_csv(buf) -> pd.DataFrame:
    try:
        return pd.read_csv(buf, encoding="utf-8-sig", low_memory=False)
    except UnicodeDecodeError:
        buf.seek(0)
        return pd.read_csv(buf, encoding="latin-1", low_memory=False)


def read_any(path) -> pd.DataFrame:
    """读取 CSV 或 ZIP 里的数据 CSV（跳过 Notes 说明文件；多个则合并）。"""
    if str(path).endswith(".zip"):
        frames = []
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.lower().endswith(".csv") and "note" not in n.lower():
                    frames.append(_read_csv(io.BytesIO(z.read(n))))
        return pd.concat(frames, ignore_index=True)
    with open(path, "rb") as f:
        return _read_csv(io.BytesIO(f.read()))


def tidy(df: pd.DataFrame) -> pd.DataFrame:
    """统一列名：PA/SZ/Age/Sex/TOD/FA/Pop/Time → 小写；数值化。"""
    df = df.rename(columns={c: c.strip() for c in df.columns})
    ren = {"PA": "pa", "SZ": "sz", "Age": "age", "AG": "age_group", "Sex": "sex", "TOD": "dwelling",
           "FA": "floor_area", "Pop": "pop", "HSE": "dwellings", "Time": "year", "Hse": "dwellings"}
    df = df.rename(columns={k: v for k, v in ren.items() if k in df.columns})
    for c in ("pop", "dwellings", "year"):
        if c in df:
            df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", "").replace({"-": "0"}), errors="coerce")
    if "age" in df:
        df["age"] = pd.to_numeric(df["age"].astype(str).str.extract(r"(\d+)")[0], errors="coerce")  # '90_and_over' → 90
    return df


def main(refresh: bool = False):
    groups: dict[str, list[pd.DataFrame]] = {"single_age": [], "agegrp_dwelling": [], "dwellings_type": []}
    for label, href in list_links():
        ext = href.rsplit(".", 1)[-1]
        fid = href.rsplit("/", 1)[-1].split("-")[0]
        name = re.sub(r"[^0-9A-Za-z]+", "_", label).strip("_")
        dest = RAW / "singstat" / "geo_distribution" / f"{name}_{fid}.{ext}"
        download(BASE + href, dest, refresh=refresh)
        try:
            df = tidy(read_any(dest))
        except Exception as e:  # noqa: BLE001
            log.warning("读取失败 %s：%s", dest.name, e)
            continue
        key = classify(df)
        log.info("%s → %s，列 %s", dest.name, key, list(df.columns)[:8])
        if key:
            if "year" not in df:
                m = re.search(r"(\d{4})$", label)
                df["year"] = int(m.group(1)) if m else None
            groups[key].append(df)

    keys_by = {"single_age": ["year", "pa", "sz", "age", "sex"],
               "agegrp_dwelling": ["year", "pa", "sz", "age_group", "sex", "dwelling"],
               "dwellings_type": ["year", "pa", "sz", "dwelling"]}
    names = {"single_age": "pop_subzone_age.csv", "agegrp_dwelling": "pop_subzone_agegrp_dwelling.csv",
             "dwellings_type": "dwellings_subzone_type.csv"}
    for key, frames in groups.items():
        if not frames:
            log.warning("没有找到表 %s", key)
            continue
        df = pd.concat(frames, ignore_index=True)
        df = df[[c for c in df.columns if not str(c).startswith("Notes")]]
        if key == "single_age":  # 只需要儿童年龄段（0–14 岁），控制文件大小
            df = df[df["age"] <= 14]
        if key == "agegrp_dwelling":  # 原表很大，只保留 2010 年后、儿童相关年龄组
            df = df[(df["year"] >= 2010) & df["age_group"].astype(str).str.match(r"^(0_to_4|5_to_9|10_to_14)$")]
        k = [c for c in keys_by[key] if c in df]
        df = df.drop_duplicates(subset=k, keep="first").sort_values(k)
        write_csv(df, names[key])


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
