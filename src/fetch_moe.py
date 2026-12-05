"""MOE 官方数据：
  1) 往年学位与抽签数据页面（官网只挂最近一年）→ 每校每阶段：学位、报名、是否抽签、抽签档位、抽签人数
  2) 当年实时页面（报名期间每阶段更新）→ 每次运行存一份带时间戳的快照，报名期间可定时运行
  3) Wayback Machine 历史快照（可选；补齐 MOE 官网已撤下的年份）
  4) 与小一注册相关的新闻稿 / 国会答复全文 → 存文本，并抽出带数字的句子，供人工整理全局统计

页面是 Next.js，数据嵌在页面内的 JSON 里（school_name / phase / total_vacancies ...），直接解析。

输出：
  data/processed/moe_official_phase.csv      官方逐校逐阶段数据（含 Wayback 补到的年份）
  data/processed/moe_statements.csv          新闻稿/国会答复中含数字的句子
  data/raw/moe/live/<时间戳>.html             实时页面快照
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re
import time

import pandas as pd

from common import RAW, http_get, log, write_csv

PAST_URL = "https://www.moe.gov.sg/primary/p1-registration/past-vacancies-and-balloting-data"
LIVE_URL = "https://www.moe.gov.sg/primary/p1-registration/vacancies-and-balloting"
WAYBACK_CDX = "https://web.archive.org/cdx/search/cdx"

# 与小一注册相关的新闻稿 / 国会答复（可继续往里加）
MOE_TEXT_PAGES = [
    "https://www.moe.gov.sg/news/press-releases/20260910-enhancing-the-primary-one-registration-framework-for-greater-access-and-inclusivity",
    "https://www.moe.gov.sg/news/press-releases/20260429-2026-primary-one-registration-exercise",
    "https://www.moe.gov.sg/primary/p1-registration/changes-to-p1-registration-framework",
    "https://www.moe.gov.sg/primary/p1-registration/understand-balloting",
    "https://www.moe.gov.sg/primary/p1-registration/cap-on-pr-intake",
    "https://www.moe.gov.sg/news/parliamentary-replies/20260707-impact-of-reduced-primary-1-intake-on-home-school-distance-balloting-at-oversubscribed-schools",
    "https://www.moe.gov.sg/news/parliamentary-replies/20260804-basis-for-reducing-vacancies-in-primary-schools-in-sengkang-for-primary-1-registration-exercise",
    "https://www.moe.gov.sg/news/parliamentary-replies/20261103-explanation-for-offsetting-vacancies-in-primary-1-registration-exercise-for-students-living-beyond-two-kilometres-with-that-for-those-living-within-one-kilometre",
    "https://www.moe.gov.sg/news/parliamentary-replies/20261103-adequacy-of-public-housing-proxy-for-school-selection-under-two-track-primary-1-registration-framework-for-socioeconomic-diversity-in-schools",
    "https://www.moe.gov.sg/news/parliamentary-replies/20261007-update-on-review-of-primary-1-registration-framework",
    "https://www.moe.gov.sg/news/parliamentary-replies/20260909-reviewing-priority-pathways-to-primary-1-admission-and-publishing-outcomes-to-promote-equitable-access",
    "https://www.moe.gov.sg/news/parliamentary-replies/20260908-automatic-primary-1-placement-for-children-from-single-parent-or-financially-disadvantaged-families-and-standardising-school-parent-volunteer-criteria",
    "https://www.moe.gov.sg/news/parliamentary-replies/20260204-successful-applicants-of-phase-2b-with-no-prior-school-affiliation-and-proportion-of-children-of-alumni",
    "https://www.moe.gov.sg/news/parliamentary-replies/20260204-correlation-between-higher-phase-2a-take-up-rates-in-primary-1-registration-exercise-and-socio-economic-clustering-in-schools",
    "https://www.moe.gov.sg/news/parliamentary-replies/20250924-data-on-unsuccessful-applicants-of-phase-2c-supplementary-primary-one-registration-exercise-and-engaging-parents-in-school-allocation",
    "https://www.moe.gov.sg/news/parliamentary-replies/20250205-balloting-for-primary-1-registration",
    "https://www.moe.gov.sg/news/parliamentary-replies/20250108-number-of-applicants-and-successful-admissions-to-primary-one-under-phases-2a-and-2b-of-registration-exercises-from-2020-to-2024",
    "https://www.moe.gov.sg/news/parliamentary-replies/20230207-primary-1-registrations",
    "https://www.moe.gov.sg/news/parliamentary-replies/20230207-primary-schools-that-required-balloting-in-phase-2b-during-the-2022-p1-registration-exercise",
    "https://www.moe.gov.sg/news/parliamentary-replies/20230223-p1-registration",
    "https://www.moe.gov.sg/news/parliamentary-replies/20221004-primary-1-registration-framework--changes-in-home-school-distances",
    "https://www.moe.gov.sg/news/parliamentary-replies/20220912-changes-to-the-primary-one-registration-framework",
    "https://www.moe.gov.sg/news/parliamentary-replies/20210913-primary-1-registration-framework",
    "https://www.moe.gov.sg/news/parliamentary-replies/20201006-distance-based-criterion-for-registration-of-primary-1-places",
]

OBJ_RE = re.compile(r'\{"id":\d+,"status":"published"[^{}]*?"school_name":[^{}]*?"balloting_content_copy":"(?:[^"\\]|\\.)*"\}')


def parse_next_payload(html: str) -> list[dict]:
    """从 Next.js 页面里抽出逐校逐阶段的记录。"""
    t = html.replace('\\"', '"')
    recs = []
    for o in OBJ_RE.findall(t):
        try:
            recs.append(json.loads(o))
        except json.JSONDecodeError:
            continue
    return recs


def records_to_df(recs: list[dict], source: str) -> pd.DataFrame:
    if not recs:
        return pd.DataFrame()
    df = pd.DataFrame(recs)
    keep = ["school_name", "year", "phase", "total_vacancies", "total_applicants",
            "balloting_required", "vacancies_balloted", "applicants_balloted", "balloting_content_copy",
            "remarks", "date_updated"]
    df = df[[c for c in keep if c in df]].copy()
    for c in ("total_vacancies", "total_applicants", "vacancies_balloted", "applicants_balloted"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["phase"] = df["phase"].replace({"0": "TOTAL"})  # phase 0 = 学校总学位
    txt = df["balloting_content_copy"].fillna("")
    df["ballot_citizenship"] = txt.str.extract(r"(Singapore Citizen|Permanent Resident)")[0].map(
        {"Singapore Citizen": "SC", "Permanent Resident": "PR"})
    df["ballot_distance"] = None
    df.loc[txt.str.contains(r"within 1km", case=False), "ballot_distance"] = "<1km"
    df.loc[txt.str.contains(r"between 1km and 2km", case=False), "ballot_distance"] = "1-2km"
    df.loc[txt.str.contains(r"outside 2km|beyond 2km", case=False), "ballot_distance"] = ">2km"
    df.loc[txt.str.contains(r"within 2km", case=False) & df["ballot_distance"].isna(), "ballot_distance"] = "<2km"
    df["ballot_chance"] = df["vacancies_balloted"] / df["applicants_balloted"].where(df["applicants_balloted"] > 0)
    df["source"] = source
    return df


def fetch_past(refresh: bool) -> pd.DataFrame:
    dest = RAW / "moe" / "past_vacancies_and_balloting.html"
    if refresh or not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(http_get(PAST_URL).text, encoding="utf-8")
    df = records_to_df(parse_next_payload(dest.read_text(encoding="utf-8")), "moe_past_page")
    log.info("MOE 往年页面：%d 条记录，年份 %s", len(df), sorted(df["year"].unique()) if len(df) else [])
    return df


def fetch_live() -> pd.DataFrame:
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    dest = RAW / "moe" / "live" / f"{stamp}.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    html = http_get(LIVE_URL).text
    dest.write_text(html, encoding="utf-8")
    df = records_to_df(parse_next_payload(html), f"moe_live_{stamp}")
    log.info("MOE 实时页面快照 %s：%d 条记录（非报名期间为 0 属正常）", dest.name, len(df))
    return df


def fetch_wayback(max_snapshots: int = 40) -> pd.DataFrame:
    """可选：从 Wayback Machine 取历年快照（每月最多一份）。网络不通时跳过。"""
    frames = []
    for url in (PAST_URL, LIVE_URL):
        try:
            r = http_get(WAYBACK_CDX, params={"url": url.replace("https://www.", ""), "output": "json",
                                              "fl": "timestamp,statuscode", "filter": "statuscode:200",
                                              "collapse": "timestamp:6"}, retries=2, timeout=60)
            rows = r.json()[1:]
        except Exception as e:  # noqa: BLE001
            log.warning("Wayback Machine 无法访问（%s），跳过历史快照。可换网络后重跑 python fetch_moe.py",
                        str(e)[:100])
            return pd.DataFrame()
        for ts, _ in rows[-max_snapshots:]:
            dest = RAW / "moe" / "wayback" / f"{url.rsplit('/', 1)[-1]}_{ts}.html"
            if not dest.exists():
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(http_get(f"https://web.archive.org/web/{ts}id_/{url}", retries=2).text,
                                    encoding="utf-8")
                    time.sleep(2)
                except Exception as e:  # noqa: BLE001
                    log.warning("快照 %s 下载失败：%s", ts, str(e)[:100])
                    continue
            df = records_to_df(parse_next_payload(dest.read_text(encoding="utf-8")), f"wayback_{ts}")
            if len(df):
                frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def fetch_texts(refresh: bool) -> pd.DataFrame:
    """下载新闻稿 / 国会答复全文，抽出含数字的句子。"""
    rows = []
    for url in MOE_TEXT_PAGES:
        slug = url.rstrip("/").rsplit("/", 1)[-1][:150]
        dest = RAW / "moe" / "texts" / f"{slug}.txt"
        if refresh or not dest.exists():
            try:
                html = http_get(url, retries=3).text
            except Exception as e:  # noqa: BLE001
                log.warning("下载失败 %s：%s", slug, str(e)[:80])
                continue
            body = re.sub(r"(?s)<(script|style).*?</\1>", "", html)
            body = htmllib.unescape(re.sub(r"<[^>]+>", " ", body))
            body = re.sub(r"\s+", " ", body)
            i = max(body.find("Published on"), body.find("Last Updated"), 0)
            j = body.find("Ministry of Education Contact Feedback")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body[i:j if j > 0 else None], encoding="utf-8")
            time.sleep(1)
        text = dest.read_text(encoding="utf-8")
        date = re.search(r"(\d{8})-", slug)
        for sent in re.split(r"(?<=[.;])\s+(?=[A-Z0-9])", text):
            if re.search(r"\d", sent) and re.search(r"(%|per cent|places|schools|applicants|registrants|cohort|ballot|vacanc)", sent, re.I):
                rows.append({"date": date.group(1) if date else None, "page": slug, "url": url, "sentence": sent.strip()[:600]})
    return pd.DataFrame(rows)


def main(refresh: bool = False, wayback: bool = True):
    frames = [fetch_past(refresh)]
    live = fetch_live()
    if len(live):
        frames.append(live)
    if wayback:
        frames.append(fetch_wayback())
    df = pd.concat([f for f in frames if len(f)], ignore_index=True)

    try:
        from names import SchoolMatcher
        m = SchoolMatcher()
        df["slug"] = df["school_name"].map(m)
        miss = df.loc[df["slug"].isna(), "school_name"].unique()
        if len(miss):
            log.warning("%d 个校名没对上 slug：%s", len(miss), list(miss)[:10])
    except FileNotFoundError:
        log.warning("先运行 fetch_p1_history.py / fetch_schools.py 才能把校名映射到 slug")
    # 同一年同一阶段多份快照时，保留最新更新的
    df = df.sort_values("date_updated").drop_duplicates(["school_name", "year", "phase"], keep="last")
    write_csv(df.sort_values(["year", "school_name", "phase"]), "moe_official_phase.csv")
    write_csv(fetch_texts(refresh), "moe_statements.csv")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--no-wayback", action="store_true", help="跳过 Wayback Machine")
    a = ap.parse_args()
    main(a.refresh, wayback=not a.no_wayback)
