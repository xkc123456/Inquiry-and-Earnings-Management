import os
import re
import time
import random
import pandas as pd
import akshare as ak
from tqdm import tqdm

CACHE_DIR = "data/raw/inquiry_cache_v2"
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs("data/processed", exist_ok=True)

def clean_title(title):
    """去除巨潮返回的 <em> 等 HTML 标签和多余空格"""
    text = re.sub(r'<[^>]+>', '', str(title))
    return re.sub(r'\s+', '', text)

def extract_inquiry_year(title, notice_date):
    """
    精准识别被问询的年报会计年度 t：
    1. 优先从标题提取（如“2019年年报” -> 2019）
    2. 若标题未写明年份（如“关于对公司年报问询函的回函”），按交易所惯例（次年上半年发函）推算为 公告年份 - 1
    """
    match = re.search(r'(201[4-9]|202[0-5])年(?:度)?(?:年报|年度报告)', title)
    if match:
        return int(match.group(1))
    notice_year = int(str(notice_date)[:4])
    return notice_year - 1

def fetch_inquiry_letters(stock_list_df, start_date="20150101", end_date="20250630"):
    records = []

    for _, row in tqdm(stock_list_df.iterrows(), total=len(stock_list_df), desc="全市场年报问询函检索"):
        stkcd = str(row['Stkcd']).zfill(6)
        cache_path = os.path.join(CACHE_DIR, f"{stkcd}.pkl")

        if os.path.exists(cache_path):
            df_sub = pd.read_pickle(cache_path)
            if not df_sub.empty:
                records.append(df_sub)
            continue

        try:
            df_notice = ak.stock_zh_a_disclosure_report_cninfo(
                symbol=stkcd,
                market="沪深京",
                keyword="年报问询函",
                category="",
                start_date=start_date,
                end_date=end_date
            )

            if df_notice is not None and not df_notice.empty:
                title_col = [c for c in df_notice.columns if '标题' in c][0]
                date_col = [c for c in df_notice.columns if '时间' in c or '日期' in c][0]

                df_notice['CleanTitle'] = df_notice[title_col].apply(clean_title)
                df_notice['NoticeDate'] = df_notice[date_col].astype(str).str.slice(0, 10)

                # 严格保留“年报问询函”，剔除“半年报”、“延期”、“更正/补充”以及中介机构附属意见书
                cond_valid = (
                    df_notice['CleanTitle'].str.contains(r'年报.*问询函|年度报告.*问询函', regex=True, na=False)
                    & ~df_notice['CleanTitle'].str.contains(r'半年报|半年度|季报|延期|独立意见|律师|会计师|保荐|审计机构', regex=True, na=False)
                )
                df_filtered = df_notice[cond_valid].copy()

                if not df_filtered.empty:
                    df_filtered['Stkcd'] = stkcd
                    df_filtered['Inquiry_Year'] = df_filtered.apply(
                        lambda x: extract_inquiry_year(x['CleanTitle'], x['NoticeDate']), axis=1
                    )
                    # 按公司-被问询会计年度去重（防止同一封函的“收到公告”和“回复公告”重复计数）
                    df_filtered = df_filtered.sort_values('NoticeDate').drop_duplicates(
                        subset=['Stkcd', 'Inquiry_Year'], keep='first'
                    )
                    df_filtered = df_filtered[['Stkcd', 'Inquiry_Year', 'NoticeDate', 'CleanTitle']]
                else:
                    df_filtered = pd.DataFrame(columns=['Stkcd', 'Inquiry_Year', 'NoticeDate', 'CleanTitle'])
            else:
                df_filtered = pd.DataFrame(columns=['Stkcd', 'Inquiry_Year', 'NoticeDate', 'CleanTitle'])

            df_filtered.to_pickle(cache_path)
            if not df_filtered.empty:
                records.append(df_filtered)

            time.sleep(random.uniform(0.15, 0.35))

        except Exception as e:
            with open("data/raw/inquiry_errors.log", "a", encoding="utf-8") as f:
                f.write(f"{stkcd}\t{str(e)}\n")

    if records:
        all_inq = pd.concat(records, ignore_index=True)
        all_inq = all_inq[(all_inq['Inquiry_Year'] >= 2014) & (all_inq['Inquiry_Year'] <= 2024)]
        all_inq.to_csv("data/processed/annual_inquiry_clean.csv", index=False, encoding="utf-8-sig")
        print(f"\n清洗完成！共识别出 {len(all_inq)} 条有效“公司-会计年度”年报问询记录。")
        return all_inq
    return pd.DataFrame()

if __name__ == "__main__":
    stock_df = pd.read_csv("data/raw/stock_list_all.csv", dtype={'Stkcd': str})
    # 已开启全市场全量抓取（约 5,300+ 家公司，预计耗时 25-35 分钟，支持 Ctrl+C 断点续传）
    df_res = fetch_inquiry_letters(stock_df)
    if not df_res.empty:
        print(df_res.head(10))