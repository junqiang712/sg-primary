"""KiasuParents 小一注册系列文章（2006 年至今）。

用途：
  - 交叉核对 sgschooling / MOE 的数字
  - 补充"阶段内逐日报名"数据（day-1 / day-2 文章），可用于实时预测
  - 文章里的 "Cohort" 列 = 当年学位相对上年的增减，"TUR" = 已录取比例

做法：从网站 articles-sitemap 找到所有标题含 p1 / primary-1 的文章，下载 HTML，
把文章里的每一张表格原样抽成长表；不做语义解析（各年表头不同），交给后续清洗。

输出：
  data/processed/kp_articles.csv   文章清单（年份、阶段、标题、表格数）
  data/processed/kp_tables.csv     所有表格单元：article, table_idx, row_idx, column, value
"""
from __future__ import annotations

import re
import time

import pandas as pd
from bs4 import BeautifulSoup

from common import RAW, download, http_get, log, write_csv

SITEMAP = "https://www.kiasuparents.com/articles-sitemap.xml"
PAT = re.compile(r"/article/[^/]*(p1-|primary-1|primary-one|primary1)[^/]*$", re.I)
PHASE_PAT = [("2cs", "2CS"), ("2c", "2C"), ("2b", "2B"), ("2a2", "2A2"), ("2a1", "2A1"), ("2a", "2A"),
             ("phase-1", "1"), ("balloting-risk", "risk"), ("oversubscription", "risk"), ("vacanc", "vacancy")]


def article_meta(url: str) -> dict:
    slug = url.rsplit("/", 1)[-1]
    y = re.match(r"(\d{4})", slug)
    s = slug.lower().replace("_", "-")
    phase = next((p for k, p in PHASE_PAT if k in s), None)
    day = re.search(r"day-?(\d)", s)
    return {"url": url, "slug": slug, "year": int(y.group(1)) if y else None, "phase": phase,
            "day": int(day.group(1)) if day else None,
            "kind": "final" if re.search(r"result|completed|final|ballot", s) else ("daily" if day else "other")}


def main(refresh: bool = False):
    xml = http_get(SITEMAP).text
    urls = sorted({u for u in re.findall(r"<loc>([^<]+)</loc>", xml) if PAT.search(u)})
    log.info("KiasuParents 小一相关文章 %d 篇", len(urls))

    arts, cells = [], []
    for url in urls:
        meta = article_meta(url)
        dest = RAW / "kiasuparents" / f"{meta['slug']}.html"
        try:
            fresh = refresh or not dest.exists()
            download(url, dest, refresh=refresh)
            if fresh:
                time.sleep(1.5)
        except Exception as e:  # noqa: BLE001
            log.warning("下载失败 %s：%s", meta["slug"], str(e)[:80])
            continue
        soup = BeautifulSoup(dest.read_text(encoding="utf-8", errors="ignore"), "lxml")
        h1 = soup.find("h1") or soup.find("title")
        meta["title"] = h1.get_text(" ", strip=True).removesuffix("| KiasuParents").strip() if h1 else None
        # 页面里只有 CMS 迁移时间（2015 年的文章显示 2024 年），不是真实发布日期，所以不保存
        tables = soup.find_all("table")
        meta["n_tables"] = len(tables)
        arts.append(meta)
        for ti, t in enumerate(tables):
            rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in t.find_all("tr")]
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            header = rows[0]
            for ri, r in enumerate(rows[1:], start=1):
                for ci, v in enumerate(r):
                    col = header[ci] if ci < len(header) and header[ci] else f"col{ci}"
                    cells.append({"article": meta["slug"], "year": meta["year"], "phase": meta["phase"],
                                  "table_idx": ti, "row_idx": ri, "col_idx": ci, "column": col, "value": v})
    write_csv(pd.DataFrame(arts), "kp_articles.csv")
    write_csv(pd.DataFrame(cells), "kp_tables.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    main(ap.parse_args().refresh)
