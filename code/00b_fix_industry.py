import re
import requests
import pandas as pd
import akshare as ak

def clean_ind_name(val):
    s = str(val).strip()
    if not s or s.lower() in ('nan', 'none', ''):
        return None
    # 若带证监会代码前缀如 "C39 计算机..." 或 "I 信息传输..."，统一按顶刊惯例归类
    m = re.match(r'^([A-Z])(\d{2})', s)
    if m:
        return f"{m.group(1)}{m.group(2)}" if m.group(1) == "C" else m.group(1)
    return s

def get_fast_industry_map():
    ind_dict = {}

    # 通道 1：东方财富数据中心企业基本面表（与刚才批量年报同源，1秒拉取全市场5500+家）
    try:
        print("[通道1] 正在从东方财富数据中心批量获取全市场行业分类...")
        url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
        for page in range(1, 15):
            params = {
                "reportName": "RPT_F10_CORP_BASIC",
                "columns": "SECURITY_CODE,INDUSTRYCSRC1,EM2016",
                "pageNumber": page,
                "pageSize": 500,
                "source": "WEB",
                "client": "WEB",
            }
            r = requests.get(url, params=params, timeout=15).json()
            data = (r.get("result") or {}).get("data") or []
            if not data:
                break
            for row in data:
                code = str(row.get("SECURITY_CODE", "")).strip().zfill(6)
                raw_ind = row.get("INDUSTRYCSRC1") or row.get("EM2016")
                c_ind = clean_ind_name(raw_ind)
                if code and c_ind:
                    ind_dict[code] = c_ind
        print(f"  -> 通道1成功匹配 {len(ind_dict)} 家上市公司")
    except Exception as e:
        print(f"  -> 通道1提示: {e}")

    # 通道 2：深交所官方A股列表补充（含精确证监会行业字段）
    if len(ind_dict) < 4000:
        try:
            print("[通道2] 正在从深交所官网补充行业字段...")
            df_sz = ak.stock_info_sz_name_code(symbol="A股列表")
            code_col = [c for c in df_sz.columns if '代码' in c][0]
            ind_col = [c for c in df_sz.columns if '行业' in c][0]
            for _, row in df_sz.iterrows():
                code = str(row[code_col]).strip().zfill(6)
                c_ind = clean_ind_name(row[ind_col])
                if code not in ind_dict and c_ind:
                    ind_dict[code] = c_ind
            print(f"  -> 通道2累计匹配 {len(ind_dict)} 家上市公司")
        except Exception as e:
            print(f"  -> 通道2提示: {e}")

    return ind_dict

def fix_panel_industry():
    raw_path = "data/processed/panel_financials_raw.csv"
    df = pd.read_csv(raw_path, dtype={'Stkcd': str})
    df['Stkcd'] = df['Stkcd'].str.zfill(6)

    ind_dict = get_fast_industry_map()
    if len(ind_dict) < 2000:
        raise RuntimeError("行业数据获取不足，请将上方打印信息发给我。")

    pd.DataFrame(list(ind_dict.items()), columns=['Stkcd', 'Industry']).to_csv(
        "data/raw/industry_map.csv", index=False, encoding="utf-8-sig"
    )
    df['Industry'] = df['Stkcd'].map(ind_dict).fillna("其他及退市行业")
    df.to_csv(raw_path, index=False, encoding="utf-8-sig")

    print(f"\n修复成功！共更新 {len(df)} 条记录，涵盖 {df['Industry'].nunique()} 个真实行业分类。")
    print("观测值最多的前 5 个行业：\n", df['Industry'].value_counts().head(5))

if __name__ == "__main__":
    fix_panel_industry()
