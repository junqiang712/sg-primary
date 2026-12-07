# 新加坡小一录取预测：数据项目

目标：预测 **2027 年报名、2028 年入学**的小一录取竞争情况。粒度是"学校 × 年份 × 阶段"：会不会抽签、抽签落在哪一档、中签率多少。再结合家长的身份、住址和所在阶段，换算成个人的录取概率。

训练方案见 **[TRAINING_PLAN.md](TRAINING_PLAN.md)**；训练表的字段说明见 [data/processed/FEATURES.md](data/processed/FEATURES.md)。

数据质量报告见 [data/processed/QA_REPORT.md](data/processed/QA_REPORT.md)（`python src/qa.py` 或 `run_all.py` 最后一步自动生成）。训练时请只用 `label_ok == True` 的行；`pr_cap_2C == True` 表示该校当年 2C 触发了永久居民名额上限。

## 快速开始

```bash
pip install -r requirements.txt
python run_all.py                 # 抓取并整理全部数据；已下载的文件走缓存
python run_all.py --only moe      # 只跑某一步
```

全量首次运行约 10–15 分钟，大部分时间花在 KiasuParents 文章（160 篇，抓取时有礼貌间隔）。原始文件放在 `data/raw/`（约 190 MB，不进 git），整理好的表放在 `data/processed/`。

## 年份约定（重要）

| 字段 | 含义 | 例子 |
|---|---|---|
| `reg_year` | 报名年份（MOE、sgschooling、KiasuParents 都按这个年份称呼） | 2027 |
| `p1_year` | 入学年份 = reg_year + 1 | 2028 |
| `birth_year` | 这一届孩子的出生年 = reg_year − 6（1 月 2 日至次年 1 月 1 日出生） | 2021 |

## 数据目录（按用途分类）

### A. 标签：要预测的东西

| 文件 | 内容 | 来源 | 年份 | 可信度 |
|---|---|---|---|---|
| `p1_phase_history.csv` | 每校、每年、每阶段的学位、报名、录取，以及抽签档位、抽签人数、中签率 | [sgschooling](https://sgschooling.com/year/2026/)（整理自 MOE） | 2009–2026 | 与 MOE 官方 2025 年数据逐项比对，100% 一致 |
| `p1_school_year.csv` | 上表转成宽表，每校每年一行，带 2B、2C 的超额比和是否抽签 | 同上 | 2009–2026 | |
| `moe_official_phase.csv` | MOE 官方逐校逐阶段数据，含抽签说明原文 | [MOE 往年页](https://www.moe.gov.sg/primary/p1-registration/past-vacancies-and-balloting-data)、[实时页](https://www.moe.gov.sg/primary/p1-registration/vacancies-and-balloting)、Wayback（可选） | 2025（官网只挂一年） | 官方。2025 年 Phase 1 未公布报名人数 |
| `kp_tables.csv` / `kp_articles.csv` | KiasuParents 160 篇小一文章里的全部表格：逐日报名、学位增减（Cohort）、已录取比例（TUR） | [KiasuParents](https://www.kiasuparents.com/kiasu/article/2025-p1-registration-phase-1-results) | 2006–2026 | 第三方。2025 年 Phase 1 与 sgschooling 100% 一致 |

### B. 学校属性

| 文件 | 内容 | 来源 |
|---|---|---|
| `schools.csv` | 坐标、地址、SAP、自主学校、GEP、男女校、政府或政府辅助学校、区域、是否实行双轨制 | sgschooling 地理接口 + [data.gov.sg MOE 名录](https://data.gov.sg/datasets/d_688b934f82c1059ed0a6993d2a829089/view) |
| `school_boundaries.geojson` | 179 所学校的**校园边界**。MOE 的 1km/2km 从边界量起，不是从中心点量起 | sgschooling |
| `school_cca.csv`、`school_subjects.csv`、`school_distinctive_programmes.csv`、`school_moe_programmes.csv`、`school_extras_summary.csv` | CCA、科目、ALP/LLP、MOE 项目 | data.gov.sg |

### C. 需求侧：周边住房与人口

| 文件 | 内容 | 来源 |
|---|---|---|
| `hdb_blocks.csv` | 10,817 栋组屋住宅楼：坐标、户数、户型、建成年份、所在小区（全部匹配到坐标） | HDB Property Information + HDB Existing Building |
| `pop_subzone_age.csv` | 每个小区、每岁儿童人数（0–14 岁） | SingStat，2011–2026 年每年 6 月 |
| `pop_subzone_agegrp_dwelling.csv` | 小区 × 年龄组 × 住房类型（儿童住组屋还是私宅） | SingStat |
| `dwellings_subzone_type.csv` | 小区 × 住房类型的住户数 | SingStat |
| `hdb_resale.csv` | 24.6 万条组屋转售成交，2017 年至今 | data.gov.sg |
| `res_parcels.csv` | 8.4 万块住宅用地：中心点、类型（公寓 / 有地 / 组屋）、面积、容积率、可建面积、所在小区 | [URA 2025 总体规划土地用途](https://data.gov.sg/datasets/d_a8c3546b26712e35021f3a681d0353ae/view) |
| `hdb_under_construction.csv` | 862 栋在建组屋，按占地面积估算约 12.7 万户 | HDB Under Construction Buildings |
| `hdb_rentals.csv` | 21.9 万笔组屋整套出租（2021-01 至今）：月份、门牌、户型、月租，已接上楼栋坐标 | [HDB Renting Out of Flats](https://data.gov.sg/datasets/d_c9f57187485a850908655db0e8cfe651/view) |
| `subzones.csv` + `data/raw/boundaries/` | 2019 年总体规划（MP2019）的小区和规划区边界 | data.gov.sg（URA） |

### D. 片区经济与就业

| 文件 | 内容 | 来源 |
|---|---|---|
| `socio_*_ghs2025.csv` | 规划区的住户收入、在职收入、劳动力状况、职业、学历、住房类型 | 2025 年住户调查（GHS 2025） |
| `socio_*_c2020.csv` | 同上，2020 年人口普查版，用来看变化 | 2020 年人口普查 |
| `labour_national.csv` | 全国失业率时间序列 | MOM / SingStat |

### E. 全国人口与政策

| 文件 | 内容 |
|---|---|
| `births_national.csv` | 总出生、居民出生、公民出生、生育率、二胎及以上占比（1960 年起）。2028 年入学这一届：居民出生 34,183 人，公民出生 31,713 人 |
| `data/manual/policy_timeline.csv` | 规则变化：2C 保留学位 20 → 40 → 60，2A 分拆与合并，双轨制 |
| `data/manual/two_track_schools_2027.csv` | 12 所双轨制学校（MOE 附件 A） |
| `data/manual/moe_global_stats.csv` | MOE 公布的全局数字，每条都附出处和核对状态 |
| `moe_statements.csv` | 24 篇新闻稿和国会答复里所有含数字的句子，供人工查阅 |
| `primary_*_national.csv` | 全国小学在校生、教师和学校数量 |

### F. 整合与核对

| 文件 | 内容 |
|---|---|
| `train_school_year.csv` | **训练主表**：每校每年一行（2009–2027，共 3,409 行，134 列）。2027 那一行就是要预测的 |
| `school_rings_yearly.csv` | 每校每年 1km 内、1–2km 内的组屋户数、近 6 年新落成户数、未来 3 年将落成户数、适龄儿童估计（组屋 / 公寓 / 有地分开）、出租量、转售溢价 |
| `school_nearby_housing.csv` | **每校周边住宅清单**（2027 届）：2km 内每栋组屋（门牌、邮编、距离、户数、近 12 个月出租笔数和月租中位数、适龄儿童估计）、每栋在建组屋、每块公寓地（坐标、容积率、儿童估计）、有地住宅按小区汇总 |
| `global_stats_check.csv` | 多来源交叉核对，以及各阶段"无需抽签的学校比例"复算 |
| `sim_validation_flow.csv` / `sim_validation_bands.csv` | 模拟器复现检验：各阶段学位、是否抽签、抽签档位和中签率；后者还反推了抽签组前 / 中 / 后的人数，是训练"距离档人数结构"的标签 |
| `sim_what_if_2027.csv` | 2026 年真实报名人数套用 2027 年规则的情景 |
| `school_composition.csv` | 每校每年每阶段报名者的 6 组占比（公民 / 永久居民 × 1km 内 / 1–2km / 2km 外），2019–2027 |
| `composition_validation.csv` | 上面模型的逐行检验（按时间往前预测抽签档位） |

## 已知限制

- **Wayback Machine** 在当前云端环境连不上（代理断开连接），脚本会自动跳过。历史年份已有 sgschooling 覆盖；换个网络再运行 `python src/fetch_moe.py` 就会补抓。
- **OneMap** 的地址搜索需要 token。训练用不到它，只有"给家长地址算距离"时才需要。组屋地址可以直接用本地 `hdb_blocks.csv` 查到，例如 `python src/onemap.py 762338`。
- **URA 私宅 API** 需要申请 key，没有接入。私宅位置改用 URA 总体规划土地用途图层（不需要 key）。
- **儿童位置是估算，不是普查**：SingStat 只给到"小区 × 住房类型"。组屋部分按楼栋户数分，公寓按地块可建面积分，有地按地块面积分。假设同一小区内每户孩子密度相同；新落成楼盘（年轻家庭多）会被低估。
- **土地用途是 2025 年版本**，用于历史年份时会把后来才建成的公寓也算进去（组屋有逐栋建成年份，没有这个问题）。
- **出租记录没有租客身份**。租客如果是外籍人士，不参与小一公民、永久居民的报名竞争；出租多也可能代表房东搬走。所以出租量只能当作"人口流动强度"的信号，不能直接当成适龄儿童。
- **公寓名称**：土地用途图层没有楼盘名。设置环境变量 `ONEMAP_TOKEN` 后，`fetch_onemap_names.py` 用 OneMap 反向地理编码补上楼盘名和邮编（`condo_parcel_names.csv`，结果有缓存）；没有 token 时清单里显示地块编号。token 有效期约 3 天，不要写进任何文件。
- **学校附属关系和校友会规模**（影响 2A、2B）没有公开的结构化数据。目前用"往年 2A 报名比"这一滞后特征间接反映。
- 人口表 2011–2019 年用的是旧版（MP2014）小区名，其中 3 个名字在 MP2019 边界里不存在，这部分人口按所属规划区的面积分配。

## 代码结构

```
run_all.py                一键运行
src/common.py             下载、缓存、重试、data.gov.sg / SingStat 接口
src/geo.py                纯 numpy 几何：点在多边形内、点到边界距离、质心
src/names.py              各来源校名 → 统一 slug（避免把中学错配成小学）
src/fetch_*.py            各数据源抓取
src/build_features.py     生成训练表
src/validate.py           交叉核对
src/onemap.py             地址 → 坐标 → 到各校边界的距离与距离档
src/fetch_housing_detail.py  私宅地块 / 在建组屋 / 组屋出租
src/fetch_onemap_names.py    OneMap 补公寓楼盘名（可选，需 token）
src/simulator.py          小一报名规则模拟器（含 2027 双轨制）与历史复现检验
src/composition.py        第 1 步：各校报名者的身份 × 距离档结构
src/qa.py                 数据质量检查
```
