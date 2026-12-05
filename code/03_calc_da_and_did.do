*===============================================================================
* Project: 外部监管问询与企业盈余管理（全市场真实数据复现）
* Stage 3: 修正琼斯模型测算 |DA| 与多期 DID 基准回归
*===============================================================================
clear all
set more off
capture log close

* 1. 锁定工作根目录（运行前改成你的仓库根目录，其余代码无需改动）
global root "E:/vscode"
cd "$root"
cap mkdir "output"
cap mkdir "output/tables"
log using "output/03_calc_da_and_did.log", replace

* 自动检测并安装经管实证四大核心外部命令（首次运行若无网络可跳过已安装项）
foreach pkg in ftools reghdfe winsor2 estout {
    cap which `pkg'
    if _rc != 0 {
        ssc install `pkg', replace
    }
}

* 2. 载入 Python 清洗导出的面板数据并声明面板结构
use "data/processed/panel_for_stata.dta", clear
xtset Stkcd_num Year

* 3. 测算应计盈余管理（Modified Jones Model）
* 3.1 剔除行业-年度观测值不足 15 个的组别（防止小样本 OLS 自由度不足产生噪声）
egen Ind_Year = group(Ind_Code Year)
bysort Ind_Year: gen ind_yr_n = _N
drop if ind_yr_n < 15

* 3.2 对修正琼斯模型输入项上下 1% 缩尾（防止极端异常值扭曲行业斜率）
winsor2 TA inv_A d_REV d_REV_adj PPE_A, cuts(1 99) replace

* 3.3 分行业-年度循环估计正常应计，提取残差绝对值 |DA|
gen DA = .
levelsof Ind_Year, local(groups)
foreach g of local groups {
    qui reg TA inv_A d_REV PPE_A if Ind_Year == `g', nocons
    tempvar nda_hat
    qui gen `nda_hat' = _b[inv_A]*inv_A + _b[d_REV]*d_REV_adj + _b[PPE_A]*PPE_A if Ind_Year == `g'
    qui replace DA = TA - `nda_hat' if Ind_Year == `g'
}
gen AbsDA = abs(DA)

* 4. 构造前置一期被解释变量（t 年发函 -> 抑制 t+1 年盈余管理）与控制变量缩尾
* 注：xtset 已声明时间步长为 1，若 t+1 年缺失，F.AbsDA 自动记为缺失值，不会跨年错位
xtset Stkcd_num Year
gen F_AbsDA = F.AbsDA

global controls "Size Lev ROA CFO_A Growth Loss"
winsor2 AbsDA F_AbsDA $controls, cuts(1 99) replace

* 锁定主回归统一有效样本（保证表内各列观测值数量严格一致）
quietly reghdfe F_AbsDA Inquiry $controls, absorb(Stkcd_num Ind_Code#Year) vce(cluster Stkcd_num)
gen sample_flag = e(sample)
keep if sample_flag == 1

* 5. 描述性统计（用于后续换算经济显著性！）
estpost summarize F_AbsDA AbsDA Inquiry Treat_Post $controls, detail
esttab using "output/tables/Table1_Summary.rtf", ///
    cells("count mean sd p25 p50 p75") noobs replace title("Table 1: 描述性统计")

* 6. 基准多期 DID 回归（渐进加入控制变量、高维固定效应与共同分母偏误检验）
eststo clear

* Col (1): 当期问询冲击 (Inquiry)，控制公司与年份固定效应
eststo m1: reghdfe F_AbsDA Inquiry, absorb(Stkcd_num Year) vce(cluster Stkcd_num)

* Col (2): 加入企业层面控制变量
eststo m2: reghdfe F_AbsDA Inquiry $controls, absorb(Stkcd_num Year) vce(cluster Stkcd_num)

* Col (3): 升级为"行业×年份"高维固定效应（吸收行业周期与监管松紧变化）
eststo m3: reghdfe F_AbsDA Inquiry $controls, absorb(Stkcd_num Ind_Code#Year) vce(cluster Stkcd_num)

* Col (4): 替换为交叠 DID 吸收态变量 (Treat_Post)
eststo m4: reghdfe F_AbsDA Treat_Post $controls, absorb(Stkcd_num Ind_Code#Year) vce(cluster Stkcd_num)

* Col (5): 共同分母偏误稳健性检验（剔除当年总资产变动超 50% 的重大并购/减值样本）
gen asset_chg = abs(TOTAL_ASSETS / L_TOTAL_ASSETS - 1)
eststo m5: reghdfe F_AbsDA Inquiry $controls if asset_chg <= 0.5, absorb(Stkcd_num Ind_Code#Year) vce(cluster Stkcd_num)

* 7. 导出顶刊标准三线表至 Word (.rtf) 并在屏幕打印
esttab m1 m2 m3 m4 m5, b(%9.4f) se(%9.4f) star(* 0.1 ** 0.05 *** 0.01) ///
    scalars("N 观测值" "r2_a 调整后R2") title("Table 2: 年报问询函与企业次年盈余管理")

esttab m1 m2 m3 m4 m5 using "output/tables/Table2_Baseline_DID.rtf", ///
    b(%9.4f) se(%9.4f) star(* 0.1 ** 0.05 *** 0.01) ///
    scalars("N 观测值" "r2_a 调整后R2") replace title("Table 2: 年报问询函与企业次年盈余管理")

log close