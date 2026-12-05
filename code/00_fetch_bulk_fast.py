import os
import time
import pandas as pd
import akshare as ak
from tqdm import tqdm

os.makedirs("data/processed", exist_ok=True)

def pick_col(df, keywords):
    """模糊匹配东方财富批量报表中的标准会计科目列名"""
    for kw in keywords:
        for col in df.columns:
            if kw == col or kw in col:
                return col
    return None

def fetch_all_market_bulk(start_year=2014, end_year=2024):
    years = list(range(start_year, end_year + 1))
    all_years_dfs = []

    for yr in tqdm(years, desc="按年度批量抓取全市场三大报表"):
        report_date = f"{yr}1231"
        try:
            df_bs = ak.stock_zcfz_em(date=report_date)
            df_is = ak.stock_lrb_em(date=report_date)
            df_cf = ak.stock_xjll_em(date=report_date)

            bs_code = pick_col(df_bs, ['股票代码'])
            bs_name = pick_col(df_bs, ['股票简称'])
            bs_ind  = pick_col(df_bs, ['所处行业', '行业'])
            c_ta    = pick_col(df_bs, ['资产-总资产', '资产总计'])
            c_tl    = pick_col(df_bs, ['负债-总负债', '负债合计'])
            c_rec   = pick_col(df_bs, ['资产-应收账款', '应收账款'])
            c_ppe   = pick_col(df_bs, ['资产-固定资产', '固定资产'])
            c_inv   = pick_col(df_bs, ['资产-存货', '存货'])

            bs_clean = pd.DataFrame({
                'Stkcd': df_bs[bs_code].astype(str).str.zfill(6),
                'Stknme': df_bs[bs_name] if bs_name else '',
                'Industry': df_bs[bs_ind] if bs_ind else '未知',
                'TOTAL_ASSETS': pd.to_numeric(df_bs[c_ta], errors='coerce'),
                'TOTAL_LIABILITIES': pd.to_numeric(df_bs[c_tl], errors='coerce'),
                'ACCOUNTS_RECE': pd.to_numeric(df_bs[c_rec], errors='coerce') if c_rec else 0.0,
                'FIXED_ASSET': pd.to_numeric(df_bs[c_ppe], errors='coerce') if c_ppe else 0.0,
                'INVENTORY': pd.to_numeric(df_bs[c_inv], errors='coerce') if c_inv else 0.0,
            }).drop_duplicates(subset=['Stkcd'])

            is_code = pick_col(df_is, ['股票代码'])
            c_rev   = pick_col(df_is, ['营业总收入', '营业收入'])
            c_cost  = pick_col(df_is, ['营业总支出-营业支出', '营业成本'])
            c_np    = pick_col(df_is, ['净利润'])

            is_clean = pd.DataFrame({
                'Stkcd': df_is[is_code].astype(str).str.zfill(6),
                'OPERATE_INCOME': pd.to_numeric(df_is[c_rev], errors='coerce'),
                'OPERATE_COST': pd.to_numeric(df_is[c_cost], errors='coerce') if c_cost else 0.0,
                'NETPROFIT': pd.to_numeric(df_is[c_np], errors='coerce'),
            }).drop_duplicates(subset=['Stkcd'])

            cf_code = pick_col(df_cf, ['股票代码'])
            c_cfo   = pick_col(df_cf, ['经营性现金流-现金流量净额', '经营活动产生的现金流量净额'])

            cf_clean = pd.DataFrame({
                'Stkcd': df_cf[cf_code].astype(str).str.zfill(6),
                'NETCASH_OPERATE': pd.to_numeric(df_cf[c_cfo], errors='coerce'),
            }).drop_duplicates(subset=['Stkcd'])

            df_yr = bs_clean.merge(is_clean, on='Stkcd', how='inner').merge(cf_clean, on='Stkcd', how='inner')
            df_yr['Year'] = yr
            all_years_dfs.append(df_yr)

            time.sleep(0.5)
        except Exception as e:
            print(f"{yr} 年抓取异常: {e}")

    panel_df = pd.concat(all_years_dfs, ignore_index=True)
    panel_df = panel_df[panel_df['Stkcd'].str.match(r'^(60|68|00|30)')].copy()

    if os.path.exists("data/raw/stock_list_all.csv"):
        stock_df = pd.read_csv("data/raw/stock_list_all.csv", dtype={'Stkcd': str})
        panel_df = panel_df.merge(stock_df[['Stkcd', 'is_delisted']], on='Stkcd', how='left')
        panel_df['is_delisted'] = panel_df['is_delisted'].fillna(0).astype(int)
    else:
        panel_df['is_delisted'] = 0

    panel_df.to_csv("data/processed/panel_financials_raw.csv", index=False, encoding="utf-8-sig")
    print(f"\n全市场抓取完成！共生成 {len(panel_df)} 条公司-年度真实观测值（涵盖 {panel_df['Stkcd'].nunique()} 家公司，{panel_df['Industry'].nunique()} 个行业）。")

if __name__ == "__main__":
    fetch_all_market_bulk(2014, 2024)