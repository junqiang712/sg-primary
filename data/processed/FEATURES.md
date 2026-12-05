# 训练表字段说明（自动生成）

| 字段 | 含义 | 非空比例 |
|---|---|---|
| `reg_year` | 报名年份（2027 = 2028 年入学） | 100% |
| `slug` |  | 100% |
| `school` |  | 100% |
| `area` |  | 100% |
| `total_vacancy` | 当年总学位（报名前公布，预测时已知或可假设情景） | 95% |
| `applied_1` |  | 43% |
| `applied_2A` |  | 43% |
| `applied_2A1` |  | 16% |
| `applied_2A2` |  | 16% |
| `applied_2B` |  | 95% |
| `applied_2C` |  | 95% |
| `applied_2CS` |  | 92% |
| `taken_1` |  | 95% |
| `taken_2A` |  | 95% |
| `taken_2A1` |  | 68% |
| `taken_2A2` |  | 68% |
| `taken_2B` |  | 95% |
| `taken_2C` |  | 95% |
| `taken_2CS` |  | 92% |
| `vacancy_1` |  | 43% |
| `vacancy_2A` |  | 43% |
| `vacancy_2A1` |  | 16% |
| `vacancy_2A2` |  | 16% |
| `vacancy_2B` |  | 95% |
| `vacancy_2C` |  | 95% |
| `vacancy_2CS` |  | 95% |
| `vacancy_3` |  | 92% |
| `p2B_ballot_code` |  | 7% |
| `p2B_ballot_citizenship` |  | 7% |
| `p2B_ballot_distance` |  | 7% |
| `p2B_ballot_applicants` |  | 2% |
| `p2B_ballot_vacancies` |  | 2% |
| `p2B_ballot_chance` |  | 2% |
| `p2C_ballot_code` |  | 21% |
| `p2C_ballot_citizenship` |  | 21% |
| `p2C_ballot_distance` |  | 21% |
| `p2C_ballot_applicants` |  | 5% |
| `p2C_ballot_vacancies` |  | 5% |
| `p2C_ballot_chance` |  | 5% |
| `ratio_2C` |  | 95% |
| `ballot_2C` |  | 95% |
| `ratio_2B` |  | 95% |
| `ballot_2B` |  | 95% |
| `label_ok` |  | 95% |
| `pr_cap_2C` |  | 95% |
| `y_2C_ballot` | 【标签】2C 是否抽签（报名 > 学位） | 95% |
| `y_2C_ratio` | 【标签】2C 报名 / 学位 | 95% |
| `y_2C_band` | 【标签】2C 抽签发生在哪一档（none / SC>2 / SC1-2 / SC<1 / PR…） | 95% |
| `y_2C_chance` | 【标签】2C 抽签档的中签率 = 抽签学位 / 抽签人数（2025 年起有） | 5% |
| `y_2B_ballot` | 【标签】2B 是否抽签 | 95% |
| `y_2B_band` | 【标签】2B 抽签档 | 95% |
| `y_2A_ratio` | 【标签】2A 报名 / 学位 | 43% |
| `phase1_share` | Phase 1（兄姐在校）录取占总学位比例 | 95% |
| `total_vacancy_change` | 总学位比上年增减（MOE 削减学位的信号） | 89% |
| `ratio_2C_lag1` | ratio_2C（滞后 1 年） | 95% |
| `ballot_2C_lag1` | ballot_2C（滞后 1 年） | 95% |
| `applied_2C_lag1` | applied_2C（滞后 1 年） | 95% |
| `vacancy_2C_lag1` | vacancy_2C（滞后 1 年） | 95% |
| `ratio_2B_lag1` | ratio_2B（滞后 1 年） | 95% |
| `ballot_2B_lag1` | ballot_2B（滞后 1 年） | 95% |
| `applied_2B_lag1` | applied_2B（滞后 1 年） | 95% |
| `phase1_share_lag1` | Phase 1（兄姐在校）录取占总学位比例（滞后 1 年） | 95% |
| `y_2A_ratio_lag1` | 【标签】2A 报名 / 学位（滞后 1 年） | 42% |
| `total_vacancy_lag1` | 当年总学位（报名前公布，预测时已知或可假设情景）（滞后 1 年） | 95% |
| `p2C_ballot_chance_lag1` | p2C_ballot_chance（滞后 1 年） | 5% |
| `ratio_2C_lag2` | ratio_2C（滞后 2 年） | 89% |
| `ballot_2C_lag2` | ballot_2C（滞后 2 年） | 89% |
| `applied_2C_lag2` | applied_2C（滞后 2 年） | 89% |
| `vacancy_2C_lag2` | vacancy_2C（滞后 2 年） | 89% |
| `ratio_2B_lag2` | ratio_2B（滞后 2 年） | 89% |
| `ballot_2B_lag2` | ballot_2B（滞后 2 年） | 89% |
| `applied_2B_lag2` | applied_2B（滞后 2 年） | 89% |
| `phase1_share_lag2` | Phase 1（兄姐在校）录取占总学位比例（滞后 2 年） | 89% |
| `y_2A_ratio_lag2` | 【标签】2A 报名 / 学位（滞后 2 年） | 37% |
| `total_vacancy_lag2` | 当年总学位（报名前公布，预测时已知或可假设情景）（滞后 2 年） | 89% |
| `p2C_ballot_chance_lag2` | p2C_ballot_chance（滞后 2 年） | 5% |
| `ratio_2C_lag3` | ratio_2C（滞后 3 年） | 84% |
| `ballot_2C_lag3` | ballot_2C（滞后 3 年） | 84% |
| `applied_2C_lag3` | applied_2C（滞后 3 年） | 84% |
| `vacancy_2C_lag3` | vacancy_2C（滞后 3 年） | 84% |
| `ratio_2B_lag3` | ratio_2B（滞后 3 年） | 84% |
| `ballot_2B_lag3` | ballot_2B（滞后 3 年） | 84% |
| `applied_2B_lag3` | applied_2B（滞后 3 年） | 84% |
| `phase1_share_lag3` | Phase 1（兄姐在校）录取占总学位比例（滞后 3 年） | 84% |
| `y_2A_ratio_lag3` | 【标签】2A 报名 / 学位（滞后 3 年） | 32% |
| `total_vacancy_lag3` | 当年总学位（报名前公布，预测时已知或可假设情景）（滞后 3 年） | 84% |
| `p2C_ballot_chance_lag3` | p2C_ballot_chance（滞后 3 年） | 3% |
| `band_rank_2C` |  | 68% |
| `band_rank_2C_lag1` | band_rank_2C（滞后 1 年） | 68% |
| `band_rank_2C_lag2` | band_rank_2C（滞后 2 年） | 62% |
| `ratio_2C_mean3` |  | 95% |
| `years_ballot_2C_last5` |  | 100% |
| `hdb_units_r1` | 学校边界 1km 内组屋户数（截至该年已落成） | 99% |
| `hdb_units_r12` | 1–2km 内组屋户数 | 99% |
| `hdb_4rm_plus_r1` | 1km 内四房及以上组屋户数 | 99% |
| `hdb_4rm_plus_r12` |  | 99% |
| `hdb_new6y_r1` | 1km 内近 6 年新落成组屋户数（年轻家庭集中） | 99% |
| `hdb_new6y_r12` |  | 99% |
| `hdb_pipeline3y_r1` | 1km 内未来 3 年将落成的组屋户数（已知落成年份 + 在建楼栋估算户数） | 99% |
| `hdb_pipeline3y_r12` | 1–2km 内未来 3 年将落成的组屋户数 | 99% |
| `kids_hdb_r1` | 其中住组屋（按楼栋户数分配） | 99% |
| `kids_hdb_r12` |  | 99% |
| `kids_condo_r1` | 其中住公寓（含 HUDC；按地块可建面积 = 面积 × 容积率分配） | 99% |
| `kids_condo_r12` |  | 99% |
| `kids_landed_r1` | 其中住有地住宅（按地块面积分配） | 99% |
| `kids_landed_r12` |  | 99% |
| `kids_other_r1` | 兜底：小区里找不到对应住宅地块的部分，按面积均摊（通常接近 0） | 99% |
| `kids_other_r12` |  | 99% |
| `kids_private_r1` | 其中住私宅 = 公寓 + 有地 + 兜底 | 99% |
| `kids_r1` | 1km 内本届适龄儿童估计（报名前一年 6 月 4、5 岁人口均值） | 99% |
| `kids_private_r12` |  | 99% |
| `kids_r12` | 1–2km 内本届适龄儿童估计 | 99% |
| `private_kid_share_2km` | 2km 内儿童住私宅的比例（双轨制划分依据的近似） | 84% |
| `rent_family_share_r1` | 1km 内出租的组屋里四房及以上的比例（适合带孩子的家庭） | 31% |
| `rent_family_share_r12` |  | 32% |
| `rent_n_pm_r1` | 1km 内组屋整套出租：报名前一年平均每月获批笔数（2022 起有值） | 32% |
| `rent_n_pm_r12` | 1–2km 内同上 | 32% |
| `rent_premium_r1` | 1km 内租金相对同镇同户型中位数的溢价 | 31% |
| `rent_premium_r12` |  | 32% |
| `rent_n_pm_r1_chg` | 出租笔数比上一年的变化率 | 26% |
| `rent_n_pm_r12_chg` |  | 26% |
| `resale_psm_r1` | 1km 内组屋转售每平米中位价 | 52% |
| `resale_n_r1` |  | 52% |
| `resale_premium_r1` | 相对全国中位价的溢价（名校效应代理） | 52% |
| `kids_r1_chg` |  | 93% |
| `hdb_units_r1_chg` |  | 93% |
| `hdb_new6y_r1_chg` |  | 93% |
| `area_sch` |  | 100% |
| `zone_code` |  | 99% |
| `type_code` |  | 99% |
| `nature_code` |  | 99% |
| `sap_ind` |  | 99% |
| `autonomous_ind` |  | 99% |
| `gifted_ind` |  | 99% |
| `two_track_from_2027` |  | 100% |
| `first_p1_year` |  | 100% |
| `school_age` | 建校年数（按首次出现在小一数据的年份） | 100% |
| `n_cca` |  | 99% |
| `planning_area` |  | 99% |
| `pa_hh_income_15k_plus_share` | 学校所在规划区住户月收入 ≥ 1.5 万占比（GHS 2025） | 97% |
| `pa_university_share` | 规划区大学学历占比 | 97% |
| `pa_private_hh_share` | 规划区私宅住户占比 | 97% |
| `births_resident` | 全国这一届居民出生数 | 100% |
| `births_citizen` | 全国这一届公民出生数 | 100% |
| `share_citizen_not_first` | 公民出生中二胎及以上占比（影响 Phase 1 人数） | 100% |
| `phase_2b_reserved` |  | 100% |
| `phase_2c_reserved` | 2C 预留学位（2022 前 20，之后 40，2027 起 60） | 100% |
| `two_track_2c` |  | 100% |
| `phase_2a_split` |  | 100% |
| `two_track_active` | 该校该年实行双轨制 | 100% |
| `p1_year` | 入学年份 | 100% |
| `birth_year` | 这一届孩子的出生年 | 100% |