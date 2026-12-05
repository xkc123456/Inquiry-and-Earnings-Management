*===============================================================================
* Project: 外部监管问询与企业盈余管理（全市场真实数据复现）
* Stage 4: 事件研究法（平行趋势检验 + 事前联合F检验）与 PSM 倾向得分匹配
*===============================================================================
clear all
set more off
capture log close

* 锁定工作根目录（运行前改成你的仓库根目录，其余代码无需改动）
global root "E:/vscode"
cd "$root"
cap mkdir "output/figures"
cap mkdir "output/tables"
log using "output/04_event_study_and_psm.log", replace

* 自动检测并安装绘图与匹配命令
foreach pkg in coefplot psmatch2 {
    cap which `pkg'
    if _rc != 0 {
        ssc install `pkg', replace
    }
}

* 载入面板并复用 Stage 3 的样本与变量构造逻辑
use "data/processed/panel_for_stata.dta", clear
xtset Stkcd_num Year

egen Ind_Year = group(Ind_Code Year)
bysort Ind_Year: gen ind_yr_n = _N
drop if ind_yr_n < 15
winsor2 TA inv_A d_REV d_REV_adj PPE_A, cuts(1 99) replace

gen DA = .
levelsof Ind_Year, local(groups)
foreach g of local groups {
    qui reg TA inv_A d_REV PPE_A if Ind_Year == `g', nocons
    tempvar nda_hat
    qui gen `nda_hat' = _b[inv_A]*inv_A + _b[d_REV]*d_REV_adj + _b[PPE_A]*PPE_A if Ind_Year == `g'
    qui replace DA = TA - `nda_hat' if Ind_Year == `g'
}
gen AbsDA = abs(DA)

* 重新声明面板顺序后再用 F. 算子，防止 bysort 打乱排序
xtset Stkcd_num Year
gen F_AbsDA = F.AbsDA
global controls "Size Lev ROA CFO_A Growth Loss"
winsor2 AbsDA F_AbsDA $controls, cuts(1 99) replace

*-------------------------------------------------------------------------------
* Part A: 事件研究法 (Event Study) 检验平行趋势与动态效应
*-------------------------------------------------------------------------------
* 构造相对首次被问询年份的窗口变量（两端缩尾归并至 -3 期及以前、+3 期及以后）
* 以发函前一年 (Rel_Time == -1) 作为基准对照组，避免完全多重共线性
gen pre3  = (Rel_Time <= -3 & Rel_Time != -999)
gen pre2  = (Rel_Time == -2)
gen curr  = (Rel_Time == 0)
gen post1 = (Rel_Time == 1)
gen post2 = (Rel_Time == 2)
gen post3 = (Rel_Time >= 3 & Rel_Time != -999)

reghdfe F_AbsDA pre3 pre2 curr post1 post2 post3 $controls, ///
    absorb(Stkcd_num Ind_Code#Year) vce(cluster Stkcd_num)

* 【审稿人硬性要求】事前多期系数联合显著性 F 检验（p > 0.10 方可支持平行趋势假设）
test pre3 pre2

* 绘制带 95% 置信区间的平行趋势动态效应图
coefplot, keep(pre3 pre2 curr post1 post2 post3) ///
    vertical yline(0, lcolor(red) lpattern(dash)) ///
    xline(2.5, lcolor(gs10) lpattern(shortdash)) ///
    coeflabels(pre3 = "<=-3" pre2 = "-2" curr = "0(发函年)" ///
               post1 = "+1" post2 = "+2" post3 = ">=+3") ///
    title("平行趋势与动态监管效应检验 (基准期: t = -1)") ///
    ytitle("次年应计盈余管理变化 (F_AbsDA)") xtitle("相对首次收到问询函年份") ///
    ciopts(recast(rcap)) graphregion(color(white))
graph export "output/figures/Fig1_Parallel_Trend.png", replace width(2400)

*-------------------------------------------------------------------------------
* Part B: 倾向得分匹配 (PSM-DID) 缓解交易所“专挑问题公司发函”的自选择偏误
*-------------------------------------------------------------------------------
* 使用同期盈余管理 AbsDA 及财务风险特征估计被问询概率，执行 1:2 近邻有放回匹配（卡尺 0.05）
set seed 202604
psmatch2 Inquiry AbsDA $controls, out(F_AbsDA) logit neighbor(2) caliper(0.05) common

* 检验匹配后协变量平衡性（所有变量标准化偏差 %bias 应小于 10%）
pstest AbsDA $controls, both

* 仅保留满足共同支撑假设 (Common Support) 的匹配样本重新运行高维固定效应 DID
eststo psm_did: reghdfe F_AbsDA Inquiry $controls if _weight != ., ///
    absorb(Stkcd_num Ind_Code#Year) vce(cluster Stkcd_num)

esttab psm_did using "output/tables/Table3_PSM_DID.rtf", ///
    b(%9.4f) se(%9.4f) star(* 0.1 ** 0.05 *** 0.01) ///
    scalars("N 观测值" "r2_a 调整后R2") replace title("Table 3: PSM-DID 稳健性检验")

log close