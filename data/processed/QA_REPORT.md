# 数据质量报告（自动生成：python src/qa.py）

共 69 项：OK 62，WARN 7，FAIL 0

WARN = 已知的数据特点或来源缺陷，已在代码里标记或处理；FAIL = 必须修。

| 状态 | 表 | 检查 | 说明 |
|---|---|---|---|
| WARN | `p1_phase_history` | 已标记 negative_value | 来源中的负数，已置空：2 行，2015 2A2, 2016 2A2 |
| WARN | `p1_phase_history` | 已标记 pr_cap_ballot | PR 名额上限触发的抽签（真实情况，模拟器暂未建模）：10 行 |
| WARN | `p1_phase_history` | 已标记 total_mismatch | 录取合计远超总学位（来源列错位）：7 行，2017 1, 2017 2A1, 2017 2A2, 2017 2B |
| WARN | `p1_phase_history` | 已标记 taken_gt_applied | 录取 > 报名；集中在 2011–2013 年 2C(S)，不作为标签使用：167 行，2013 2CS, 2011 2CS, 2012 2CS, 2009 2CS |
| WARN | `hdb_resale` | 完全相同的行 | 318 行。同上，源数据没有单元号，保留 |
| WARN | `train_school_year` | 已关闭学校没有周边特征 | ['eunos', 'guangyang', 'juying', 'stamford'] 共 36 行：没有坐标，周边特征为空；LightGBM 能处理缺失，也可在训练时剔除 |
| WARN | `hdb_rentals` | 完全相同的行 | 1742 行。源数据没有单元号，同楼同月同户型同租金的多套房会完全相同，属正常，保留 |
| OK | `p1_phase_history` | 每年 165–190 所学校 | 168–186 |
| OK | `p1_school_year` | label_ok 行的 2B：录取 ≤ 报名、录取 ≤ 学位(+3) | 0 行 |
| OK | `p1_school_year` | label_ok 行的 2C：录取 ≤ 报名、录取 ≤ 学位(+3) | 0 行 |
| OK | `p1_school_year` | label_ok=False 的行很少 | 7 行：[['cedar', 2010], ['corporation', 2012], ['east-spring', 2013], ['elias-park', 2012], ['marymount-convent', 2013], ['oasis', 2017], ['tanjong-katong', 2010]] |
| OK | `p1_school_year` | 2019 年前没有 Phase 1 / 2A 的报名人数和学位 | 来源（MOE）2019 年前只公布录取人数；2B、2C 每年都完整 |
| OK | `p1_school_year` | 2C 超额比在 0–8 之间 | 0.03–6.82 |
| OK | `p1_phase_history` | 年份连续 2009–今 | 2009–2026 |
| OK | `p1_phase_history` | 人数不为负（来源负数已置空并标记 negative_value） |  |
| OK | `p1_phase_history` | 主键 (slug, year, phase) 不重复 |  |
| OK | `schools` | slug 唯一 |  |
| OK | `schools` | 历史表里的学校都在学校表里 |  |
| OK | `schools` | 当前在招的学校都有坐标 | [] |
| OK | `schools` | 当前在招的学校都有校园边界 | 无边界、用中心点近似：[] |
| OK | `schools` | 无坐标的只有已关闭学校 | ['eunos', 'guangyang', 'juying', 'stamford'] |
| OK | `schools` | 双轨制 12 所学校都能对上 |  |
| OK | `schools` | 校名别名表指向的 slug 都存在 | {} |
| OK | `school_extras` | 每校 CCA 数量合理（≥5） | 最少 10.0 |
| OK | `hdb_blocks` | 住宅楼栋全部有坐标 | 100.0% |
| OK | `hdb_blocks` | 坐标都在新加坡范围内 |  |
| OK | `hdb_blocks` | (门牌, 街道) 不重复 |  |
| OK | `hdb_blocks` | 住宅总户数约 110–125 万 | 1,179,156 |
| OK | `hdb_blocks` | 都分到了小区 |  |
| OK | `moe_official_phase` | 2025 学位与 sgschooling 一致 | 100.0%，894 行 |
| OK | `sim_validation_bands` | 模拟器复现抽签档位 | 100.0% |
| OK | `sim_validation_flow` | 模拟器复现是否抽签 | 99.7% |
| OK | `res_parcels` | 坐标都在新加坡 |  |
| OK | `res_parcels` | 没有 < 20 m² 的碎片 |  |
| OK | `res_parcels` | pid 唯一 |  |
| OK | `res_parcels` | 都分到了小区 | 0 块没有 |
| OK | `hdb_under_construction` | 与已建成楼栋邮编不重叠 |  |
| OK | `hdb_under_construction` | 在建组屋估算总户数 8–20 万 | 127,016 |
| OK | `hdb_rentals` | 月租在 300–10,000 之间 | 300–9200 |
| OK | `res_parcels` | 公寓容积率缺失的比例 < 5% | 1.1%（缺失用 2.1 代替） |
| OK | `hdb_resale` | 价格和面积合理 |  |
| OK | `pop_subzone_age` | 每年 4–5 岁人口均值 3.3–4.5 万（与居民出生数同量级） | 35,975–41,705 |
| OK | `pop_subzone_age` | 年份 2011–最新连续 | 2011–2026 |
| OK | `pop_subzone_agegrp_dwelling` | 0–4 岁总数与单岁表一致（±2%） | 最大差 0.45% |
| OK | `pop_subzone_age` | 最新一年的小区名都能对上 MP2019 边界 | [] |
| OK | `condo_parcel_names` | 没有寺庙 / 地铁站 / 商场等非住宅名 | 0 个 |
| OK | `school_nearby_housing` | 公寓地块有楼盘名的比例 | 67.0%（其余多为空地或在建） |
| OK | `hdb_rentals` | 接上楼栋坐标 ≥ 99% | 99.91% |
| OK | `school_nearby_housing` | 距离都在 0–2,000 米 |  |
| OK | `school_nearby_housing` | 每所在招学校都有清单 | 182 所 |
| OK | `train_school_year` | 没有无穷大 | [] |
| OK | `train_school_year` | 主键 (slug, reg_year) 不重复 |  |
| OK | `train_school_year` | 预测年（2027）每所在招学校一行 | 179 行 |
| OK | `train_school_year` | 预测年标签为空（不偷看答案） |  |
| OK | `train_school_year` | 2027 年 2C 预留：学位 < 180 的学校 40，其余 60 | 40 个的学校 27 所 |
| OK | `train_school_year` | 没有常数列（特征失效） | [] |
| OK | `train_school_year` | 双轨制 2027 年 12 所 |  |
| OK | `train_school_year` | kids_r1 2012 年起无缺失（有坐标的学校） | 缺 0 |
| OK | `train_school_year` | kids_r12 2012 年起无缺失（有坐标的学校） | 缺 0 |
| OK | `train_school_year` | hdb_units_r1 2012 年起无缺失（有坐标的学校） | 缺 0 |
| OK | `train_school_year` | 双轨制学校 2km 私宅儿童占比都 > 55%（MOE：组屋 < 40%） | 最低 0.66；全国中位数 0.19 |
| OK | `train_school_year` | y_2C_band 只在 2019 年起有具体档位 | 2019 年前来源不公布档位 |
| OK | `train_school_year` | label_ok / pr_cap_2C 列存在 |  |
| OK | `train_school_year` | 规划区私宅住户占比在 0–1 | 0.00–0.91 |
| OK | `school_composition` | 6 组占比之和 = 1 | 最大偏差 0.0002 |
| OK | `school_composition` | 预测年每所在招学校都有 2C 结构 | 179 所 |
| OK | `composition_validation` | 2C 档位命中率（2022–2026，按时间往前）胜过照搬去年 | 总体+学校偏移 83.9%；总体模型 80.4%；全国平均占比 75.5%；照搬去年档位 70.8% |
| OK | `kp_articles` | 标题都解析到了 | 160 / 160 |
| OK | `moe_official_phase` | 不再有全空列 |  |
