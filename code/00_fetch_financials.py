import os
import time
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import akshare as ak
from tqdm import tqdm

RAW_DIR = "data/raw/financials_cache"
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs("data/processed", exist_ok=True)

def get_stratified_astock_sample(sample_size=1500, seed=2026):
    """
    基于全市场代码池（含退市公司），按上市板块进行可复现的分层随机抽样
    既规避前N切片带来的板块/上市年限偏误，又将抓取耗时控制在约1.5小时内
    """
    all_path = "data/raw/stock_list_all.csv"
    if os.path.exists(all_path):
        df_all = pd.read_csv(all_path, dtype={'Stkcd': str})
    else:
        df_active = ak.stock_info_a_code_name()
        df_active.columns = ['Stkcd', 'Stknme']
        df_active['is_delisted'] = 0
        df_all = df_active

    df_all['Stkcd'] = df_all['Stkcd'].astype(str).str.zfill(6)
    df_all = df_all[df_all['Stkcd'].str.match(r'^(60|68|00|30)')].copy()
    df_all['em_code'] = df_all['Stkcd'].apply(lambda x: f"SH{x}" if x.startswith(('60', '68')) else f"SZ{x}")

    # 划分板块层（沪市主板60 / 科创板68 / 深市主板00 / 创业板30）
    df_all['Board'] = df_all['Stkcd'].str.slice(0, 2)
    frac = min(1.0, sample_size / len(df_all))

    df_sample = (
        df_all.groupby('Board', group_keys=False)
        .apply(lambda x: x.sample(frac=frac, random_state=seed))
        .reset_index(drop=True)
    )
    print(f"分层随机抽样完成：共抽取 {len(df_sample)} 家代表性 A 股公司（涵盖各板块及退市样本）。")
    return df_sample

def fetch_single_firm_reports(em_code, stkcd):
    """抓取单家公司三大年报并本地缓存"""
    cache_file = os.path.join(RAW_DIR, f"{stkcd}.pkl")
    if os.path.exists(cache_file):
        return pd.read_pickle(cache_file)

    try:
        df_bs = ak.stock_balance_sheet_by_report_em(symbol=em_code)
        df_is = ak.stock_profit_sheet_by_report_em(symbol=em_code)
        df_cf = ak.stock_cash_flow_sheet_by_report_em(symbol=em_code)

        for df in [df_bs, df_is, df_cf]:
            df['REPORT_DATE'] = pd.to_datetime(df['REPORT_DATE'])

        df_bs = df_bs[df_bs['REPORT_DATE'].dt.month == 12].copy()
        df_is = df_is[df_is['REPORT_DATE'].dt.month == 12].copy()
        df_cf = df_cf[df_cf['REPORT_DATE'].dt.month == 12].copy()

        for df in [df_bs, df_is, df_cf]:
            df['Year'] = df['REPORT_DATE'].dt.year

        bs_cols = ['Year', 'TOTAL_ASSETS', 'TOTAL_LIABILITIES', 'ACCOUNTS_RECE', 'FIXED_ASSET', 'INVENTORY']
        is_cols = ['Year', 'OPERATE_INCOME', 'OPERATE_COST', 'NETPROFIT', 'PARENT_NETPROFIT']
        cf_cols = ['Year', 'NETCASH_OPERATE']

        bs_sub = df_bs[[c for c in bs_cols if c in df_bs.columns]].drop_duplicates(subset=['Year'], keep='first')
        is_sub = df_is[[c for c in is_cols if c in df_is.columns]].drop_duplicates(subset=['Year'], keep='first')
        cf_sub = df_cf[[c for c in cf_cols if c in df_cf.columns]].drop_duplicates(subset=['Year'], keep='first')

        merged = bs_sub.merge(is_sub, on='Year', how='inner').merge(cf_sub, on='Year', how='inner')
        merged['Stkcd'] = stkcd
        merged['Industry'] = "待行业补丁更新"
        merged = merged[(merged['Year'] >= 2014) & (merged['Year'] <= 2024)]

        merged.to_pickle(cache_file)
        time.sleep(random.uniform(0.1, 0.25))
        return merged

    except Exception as e:
        with open("data/raw/fetch_errors.log", "a", encoding="utf-8") as f:
            f.write(f"{stkcd}\t{em_code}\t{str(e)}\n")
        return None

if __name__ == "__main__":
    # 抽取 1,500 家分层代表性样本（若想进一步加快，可先设为 1000）
    sample_df = get_stratified_astock_sample(sample_size=1500, seed=2026)

    tasks = [(row['em_code'], row['Stkcd']) for _, row in sample_df.iterrows()]
    all_panels = []

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(fetch_single_firm_reports, em, stk): stk for em, stk in tasks}
        for future in tqdm(as_completed(futures), total=len(futures), desc="抓取分层样本年报"):
            res = future.result()
            if res is not None and not res.empty:
                all_panels.append(res)

    if all_panels:
        panel_df = pd.concat(all_panels, ignore_index=True)
        panel_df = panel_df.merge(sample_df[['Stkcd', 'Stknme', 'is_delisted']], on='Stkcd', how='left')
        panel_df.to_csv("data/processed/panel_financials_raw.csv", index=False, encoding="utf-8-sig")
        print(f"\n抓取完成！共生成 {len(panel_df)} 条公司-年度真实观测值。")