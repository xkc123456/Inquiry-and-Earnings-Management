import os
import numpy as np
import pandas as pd

def build_empirical_panel():
    fin_path = "data/processed/panel_financials_raw.csv"
    inq_path = "data/processed/annual_inquiry_clean.csv"

    if not os.path.exists(fin_path) or not os.path.exists(inq_path):
        raise FileNotFoundError("请确认 panel_financials_raw.csv 和 annual_inquiry_clean.csv 均已生成！")

    df_fin = pd.read_csv(fin_path, dtype={'Stkcd': str})
    df_inq = pd.read_csv(inq_path, dtype={'Stkcd': str})

    df_fin['Stkcd'] = df_fin['Stkcd'].str.zfill(6)
    df_inq['Stkcd'] = df_inq['Stkcd'].str.zfill(6)

    print(f"【1. 原始数据载入】财务面板: {len(df_fin)} 行 ({df_fin['Stkcd'].nunique()} 家公司) | 有效问询函: {len(df_inq)} 份")

    # ==========================================================================
    # 2. 样本标准清洗（剔除金融业、ST/*ST 及核心财务缺失）
    # ==========================================================================
    # 2.1 剔除金融行业（东方财富行业字段匹配）
    fin_keywords = r'银行|保险|证券|多元金融|信托|期货'
    df_fin = df_fin[~df_fin['Industry'].astype(str).str.contains(fin_keywords, regex=True, na=False)].copy()

    # 2.2 剔除 ST / *ST / PT 样本
    df_fin = df_fin[~df_fin['Stknme'].astype(str).str.contains(r'ST|PT|退', regex=True, na=False)].copy()

    # 2.3 核心会计科目严格非空，次要科目（应收、存货、固定资产）缺失按会计惯例补0
    core_cols = ['TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'OPERATE_INCOME', 'NETPROFIT', 'NETCASH_OPERATE']
    df_fin = df_fin.dropna(subset=core_cols).copy()
    df_fin = df_fin[(df_fin['TOTAL_ASSETS'] > 0) & (df_fin['OPERATE_INCOME'] > 0)].copy()

    for col in ['ACCOUNTS_RECE', 'INVENTORY', 'FIXED_ASSET']:
        if col in df_fin.columns:
            df_fin[col] = df_fin[col].fillna(0.0)

    # 强制按公司-年度排序并去重
    df_fin = df_fin.sort_values(['Stkcd', 'Year']).drop_duplicates(subset=['Stkcd', 'Year'], keep='first').reset_index(drop=True)

    # ==========================================================================
    # 3. 构造滞后期变量（严格校验连续年度 Year - L.Year == 1，严防跨年跳期误算！）
    # ==========================================================================
    df_fin['prev_year'] = df_fin.groupby('Stkcd')['Year'].shift(1)
    is_consecutive = (df_fin['Year'] - df_fin['prev_year']) == 1

    for col in ['TOTAL_ASSETS', 'OPERATE_INCOME', 'ACCOUNTS_RECE']:
        df_fin[f'L_{col}'] = np.where(is_consecutive, df_fin.groupby('Stkcd')[col].shift(1), np.nan)

    # 剔除缺少上一年总资产（无法缩放计算修正琼斯模型）的观测值
    df_fin = df_fin.dropna(subset=['L_TOTAL_ASSETS', 'L_OPERATE_INCOME', 'L_ACCOUNTS_RECE']).copy()
    df_fin = df_fin[df_fin['L_TOTAL_ASSETS'] > 0].copy()

    # ==========================================================================
    # 4. 构造修正琼斯模型基础项与常见控制变量
    # ==========================================================================
    L_A = df_fin['L_TOTAL_ASSETS']
    df_fin['TA']        = (df_fin['NETPROFIT'] - df_fin['NETCASH_OPERATE']) / L_A
    df_fin['inv_A']     = 1.0 / L_A
    df_fin['d_REV']     = (df_fin['OPERATE_INCOME'] - df_fin['L_OPERATE_INCOME']) / L_A
    df_fin['d_REC']     = (df_fin['ACCOUNTS_RECE'] - df_fin['L_ACCOUNTS_RECE']) / L_A
    df_fin['d_REV_adj'] = df_fin['d_REV'] - df_fin['d_REC']
    df_fin['PPE_A']     = df_fin['FIXED_ASSET'] / L_A

    # 常见公司金融控制变量（顶刊标配）
    df_fin['Size']   = np.log(df_fin['TOTAL_ASSETS'])                          # 企业规模
    df_fin['Lev']    = df_fin['TOTAL_LIABILITIES'] / df_fin['TOTAL_ASSETS']    # 资产负债率
    df_fin['ROA']    = df_fin['NETPROFIT'] / df_fin['TOTAL_ASSETS']            # 总资产净利润率
    df_fin['CFO_A']  = df_fin['NETCASH_OPERATE'] / df_fin['TOTAL_ASSETS']      # 经营现金流比率
    df_fin['Growth'] = (df_fin['OPERATE_INCOME'] - df_fin['L_OPERATE_INCOME']) / df_fin['L_OPERATE_INCOME'] # 营收增长率
    df_fin['Loss']   = (df_fin['NETPROFIT'] < 0).astype(int)                   # 是否亏损虚拟变量

    # ==========================================================================
    # 5. 合并年报问询函数据（构造流动变量 Inquiry 与多期 DID 变量 Treat_Post）
    # ==========================================================================
    df_inq['Inquiry'] = 1
    df_panel = df_fin.merge(
        df_inq[['Stkcd', 'Inquiry_Year', 'Inquiry']],
        left_on=['Stkcd', 'Year'],
        right_on=['Stkcd', 'Inquiry_Year'],
        how='left'
    )
    df_panel['Inquiry'] = df_panel['Inquiry'].fillna(0).astype(int)
    df_panel.drop(columns=['Inquiry_Year', 'prev_year'], inplace=True)

    # 构造首次被问询年份（First_Inq_Year）及多期 DID 处理变量（Treat_Post）
    first_inq = df_panel[df_panel['Inquiry'] == 1].groupby('Stkcd')['Year'].min().reset_index()
    first_inq.rename(columns={'Year': 'First_Inq_Year'}, inplace=True)
    df_panel = df_panel.merge(first_inq, on='Stkcd', how='left')

    df_panel['Treat'] = df_panel['First_Inq_Year'].notna().astype(int)
    df_panel['Treat_Post'] = np.where(
        df_panel['First_Inq_Year'].notna() & (df_panel['Year'] >= df_panel['First_Inq_Year']), 1, 0
    )
    # 相对事件时间（用于 Stage 3 事件研究法检验平行趋势，未受处理组设为 -999）
    df_panel['Rel_Time'] = np.where(
        df_panel['First_Inq_Year'].notna(), df_panel['Year'] - df_panel['First_Inq_Year'], -999
    ).astype(int)

    # 生成行业数字编码供 Stata reghdfe 使用
    df_panel['Ind_Code'] = df_panel['Industry'].astype('category').cat.codes + 1
    df_panel['Stkcd_num'] = df_panel['Stkcd'].astype(int)

    # ==========================================================================
    # 6. 质量核查与双格式导出（CSV + Stata .dta）
    # ==========================================================================
    print("\n【2. 清洗合并后面板摘要】")
    print(f"有效样本总量: {len(df_panel)} 条公司-年度观测值 | 涵盖公司数: {df_panel['Stkcd'].nunique()} 家")
    print(f"当年收到问询函样本数 (Inquiry=1): {df_panel['Inquiry'].sum()} 条 ({df_panel['Inquiry'].mean()*100:.2f}%)")
    print(f"曾经收到过问询函的处理组公司数 (Treat=1): {df_panel[df_panel['Treat']==1]['Stkcd'].nunique()} 家")
    print("\n各年度问询函分布统计：")
    print(df_panel.groupby('Year')['Inquiry'].agg(['count', 'sum', 'mean']))

    df_panel.to_csv("data/processed/panel_clean.csv", index=False, encoding="utf-8-sig")
    # 导出 Stata 14+ 格式（version=118 完美支持 UTF-8 中文行业标签）
    df_panel.to_stata("data/processed/panel_for_stata.dta", write_index=False, version=118)
    print("\n导出成功！已生成 data/processed/panel_for_stata.dta")

if __name__ == "__main__":
    build_empirical_panel()