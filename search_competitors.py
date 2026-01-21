import json
import os
import csv
import re
import pandas as pd

def generate_variations(code):
    """Generates common variations of a product code (e.g., MNK10 -> MNK-10, MNK 10)."""
    code = code.lower().strip()
    variations = {code}
    match = re.match(r'^([a-z]+)([0-9]+)$', code)
    if match:
        alpha, num = match.groups()
        variations.add(f"{alpha}-{num}")
        variations.add(f"{alpha} {num}")
    match = re.match(r'^([a-z]+)-([0-9]+)$', code)
    if match:
        alpha, num = match.groups()
        variations.add(f"{alpha}{num}")
        variations.add(f"{alpha} {num}")
    return variations

def run_pricing_logic(meril_code_input, department, quantity):
    # Configuration
    json_folder = "JSON"
    contracts_csv = r"data\CONTRACTS DATA\ENDO CONTRACTS.csv"
    meril_normalized_path = r"data\endo_normalized.json"
    output_folder = r"data\OUTPUT"
    
    comp_found_path = os.path.join(output_folder, "comp_found.csv")
    final_comp_path = os.path.join(output_folder, "final_comp.csv")

    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    # 1. Cleanup
    for old_file in [comp_found_path, final_comp_path]:
        if os.path.exists(old_file):
            try:
                os.remove(old_file)
            except PermissionError:
                return {"error": f"Cannot update '{os.path.basename(old_file)}' because it is OPEN in Excel."}

    search_patterns = list(generate_variations(meril_code_input))
    found_meril_in_master = False
    product_meta = {"name": "Unknown", "brand": "Unknown"}

    # 2. Check in master list
    if os.path.exists(meril_normalized_path):
        try:
            with open(meril_normalized_path, 'r', encoding='utf-8') as f:
                normalized_data = json.load(f)
                for item in normalized_data:
                    item_code = str(item.get("item_code", "")).strip()
                    if item_code.lower() == meril_code_input.lower():
                        found_meril_in_master = True
                        product_meta["name"] = item.get('product_name')
                        product_meta["brand"] = item.get('brand')
                        break
        except Exception: pass

    # 3. Search catalogs
    found_articles = []
    if os.path.exists(json_folder):
        json_files = [f for f in os.listdir(json_folder) if f.lower().endswith('.json')]
        for filename in json_files:
            filepath = os.path.join(json_folder, filename)
            company_name = filename.split('_')[0].split('-')[0].split(' ')[0]
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    products = json.load(f)
                    for item in products:
                        if str(item.get("Meril_code", "")).lower() == meril_code_input.lower():
                            article_num = item.get("Article_Number")
                            found_articles.append({
                                "Company": company_name,
                                "Article_Number": article_num,
                                "Meril_code": meril_code_input,
                                "Filename": filename
                            })
                            if article_num:
                                search_patterns.extend(list(generate_variations(str(article_num))))
            except Exception: pass

    search_patterns = list(set(search_patterns))

    # Save comp_found.csv
    output_rows = found_articles if found_articles else [{"Company": "Meril", "Article_Number": meril_code_input, "Meril_code": meril_code_input, "Filename": "N/A"}]
    pd.DataFrame(output_rows).to_csv(comp_found_path, index=False)

    # 4. Search Contracts
    final_contract_rows = []
    if os.path.exists(contracts_csv):
        for encoding in ['utf-8', 'latin-1', 'cp1252']:
            try:
                df_contracts = pd.read_csv(contracts_csv, encoding=encoding)
                if 'Decode' not in df_contracts.columns: continue
                
                # Filtering logic
                def check_match(decode):
                    decode_lower = str(decode).lower()
                    for p in search_patterns:
                        if re.search(r'\b' + re.escape(p) + r'\b', decode_lower):
                            return True
                    return False

                matched_df = df_contracts[df_contracts['Decode'].apply(check_match)]
                final_contract_rows = matched_df.to_dict('records')
                matched_df.to_csv(final_comp_path, index=False)
                break
            except Exception: continue

    if not final_contract_rows:
        return {"error": "No competitor pricing data available for this product.", "metadata": product_meta}

    # 5. L1 Calculation
    df = pd.DataFrame(final_contract_rows)
    price_col = "Unit Price (Incl. of GST)"
    df[price_col] = pd.to_numeric(df[price_col], errors='coerce')
    clean_df = df[df[price_col] > 0].dropna(subset=[price_col])

    if clean_df.empty:
        return {"error": "No valid pricing records found.", "metadata": product_meta}

    raw_min = float(clean_df[price_col].min())
    raw_max = float(clean_df[price_col].max())
    low_unit = float(clean_df[price_col].quantile(0.05))
    high_unit = float(clean_df[price_col].quantile(0.95))

    num_clean_records = len(clean_df[(clean_df[price_col] >= low_unit) & (clean_df[price_col] <= high_unit)])
    buffer = 0.01 if (num_clean_records <= 1 or low_unit == high_unit) else 0.02
    
    recommended_unit_price = low_unit * (1 + buffer)
    if recommended_unit_price >= high_unit and high_unit > low_unit:
        recommended_unit_price = low_unit + ((high_unit - low_unit) * 0.05)

    try:
        qty_val = float(quantity)
    except:
        qty_val = 1.0

    # Top 3 Competitors
    top_3 = clean_df.sort_values(by=price_col).head(3)
    competitors = []
    name_priority_cols = ["Company Name", "Seller Name", "Brand Name", "DB/COMPANY"]
    
    for _, row in top_3.iterrows():
        comp_name = "N/A"
        for col in name_priority_cols:
            val = str(row.get(col, "")).strip()
            if val and val.lower() not in ["", "nan", "na", "distributor", "company", "others", "meril"]:
                comp_name = val
                break
        if comp_name == "N/A": 
            comp_name = str(row.get("Seller Name", row.get("DB/COMPANY", "N/A")))
        
        competitors.append({
            "company_name": comp_name,
            "unit_price": float(row[price_col])
        })

    return {
        "metadata": product_meta,
        "market_analysis": {
            "raw_min": raw_min,
            "raw_max": raw_max,
            "effective_low": low_unit,
            "effective_high": high_unit
        },
        "recommendation": {
            "unit_price": float(recommended_unit_price),
            "quantity": int(qty_val),
            "total_amount": float(recommended_unit_price * qty_val)
        },
        "top_competitors": competitors
    }

if __name__ == "__main__":
    print("--- PRICING MODEL SEARCH ---")
    m_code = input("Enter Meril Product Code: ").strip()
    dept = input("Enter Department: ").strip()
    qty = input("Enter Quantity: ").strip()
    
    res = run_pricing_logic(m_code, dept, qty)
    
    if "error" in res:
        print(f"\n[Error] {res['error']}")
    else:
        print("\n" + "-"*40)
        print("MARKET PRICE ANALYSIS")
        print("-" * 40)
        ma = res["market_analysis"]
        print(f"\nRAW MARKET RANGE:\nLowest: ₹{ma['raw_min']:,.2f}\nHighest: ₹{ma['raw_max']:,.2f}")
        print(f"\nCOMPETITIVE RANGE (5%-95%):\nLow: ₹{ma['effective_low']:,.2f}\nHigh: ₹{ma['effective_high']:,.2f}")
        
        print("\n" + "-"*40)
        print("L1 BID RECOMMENDATION")
        print("-" * 40)
        rec = res["recommendation"]
        print(f"Recommended Unit Price : ₹{rec['unit_price']:,.2f}")
        print(f"Quantity              : {rec['quantity']}")
        print(f"Total Bid Amount      : ₹{rec['total_amount']:,.2f}")
        
        print("\n" + "-"*40)
        print("TOP 3 LOWEST PRICE COMPETITORS")
        print("-" * 40)
        for i, comp in enumerate(res["top_competitors"], 1):
            print(f"{i}) Company Name : {comp['company_name']}\n   Unit Price   : ₹{comp['unit_price']:,.2f}")
        print("-" * 40)
