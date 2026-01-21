import PyPDF2
import json
import os
import re
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# Configuration
INPUT_FOLDER = r"data\PDF"
OUTPUT_FOLDER = "JSON"
MERIL_DATA_PATH = r"data\endo_normalized.json"
MODEL = "gpt-4o-mini"

def extract_pdf_pages(pdf_path):
    pages_text = []
    if not os.path.exists(pdf_path):
        return None
    try:
        reader = PyPDF2.PdfReader(pdf_path)
        for i, page in enumerate(reader.pages):
            text = page.extract_text()
            if text and len(text.strip()) > 50:
                pages_text.append({"page": i+1, "text": text})
    except Exception as e:
        print(f"  [Error] Failed to read {pdf_path}: {e}")
    return pages_text

def get_meril_master_list():
    if not os.path.exists(MERIL_DATA_PATH):
        print(f"  [Error] Meril data not found at {MERIL_DATA_PATH}")
        return []
    
    with open(MERIL_DATA_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    master_list = []
    for item in data:
        master_list.append({
            "code": item.get('item_code'),
            "name": str(item.get('product_name', '')),
            "category": item.get('category', ''),
            "description": str(item.get('description', '')),
            "diameter": item.get('normalized_attributes', {}).get('diameter_mm') or item.get('normalized_attributes', {}).get('cartridge_size_mm'),
            "length": item.get('normalized_attributes', {}).get('length_mm') or item.get('normalized_attributes', {}).get('shaft_length_mm') or item.get('normalized_attributes', {}).get('suture_length_cm')
        })
    return master_list

def process_page_with_gpt(text, meril_list, client):
    """
    GPT logic to extract competitor products and match them to the provided Meril list.
    """
    prompt = f"""
    You are a professional medical data analyst. 
    TASK:
    1. Extract product details from the 'COMPETITOR CATALOGUE TEXT'.
    2. For each product, find the most similar match in the 'MERIL REFERENCE LIST'.
    3. Return a JSON object with a "products" key containing a list of objects.

    OBJECT KEYS:
    - "Article_Number": Competitor code.
    - "Description": Full description of competitor item.
    - "Diameter": Numerical diameter in mm (if applicable, else null).
    - "Length": Numerical length in mm/cm (if applicable, else null).
    - "Packing unit": e.g., '12 per box' or 'N/A'.
    - "Meril_code": Code of the matched Meril product from the provided list. Use 'N/A' if no close match.

    MATCHING CRITERIA:
    - Prioritize exact Diameter and Length matches.
    - Match material/type (e.g., Suture material like Polyglactin, Trocar type like Optical).

    COMPETITOR CATALOGUE TEXT:
    {text}

    MERIL REFERENCE LIST:
    {json.dumps(meril_list[:300], indent=2)}
    """

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": "Return ONLY a valid JSON object with the key 'products'."},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            timeout=60
        )
        return json.loads(response.choices[0].message.content).get('products', [])
    except Exception as e:
        print(f"    [GPT Error]: {e}")
        return []

def main():
    # Setup
    if not os.path.exists(OUTPUT_FOLDER):
        os.makedirs(OUTPUT_FOLDER)
    
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    
    print("Step 1: Loading Meril Master List...")
    meril_master = get_meril_master_list()
    print(f"Loaded {len(meril_master)} Meril products.\n")

    # Get all PDFs
    pdfs = [f for f in os.listdir(INPUT_FOLDER) if f.lower().endswith('.pdf')]
    
    if not pdfs:
        print(f"No PDF files found in {INPUT_FOLDER}. Please add some and run again.")
        return

    print(f"Step 2: Processing {len(pdfs)} files found in {INPUT_FOLDER}...\n")

    for pdf_file in pdfs:
        input_path = os.path.join(INPUT_FOLDER, pdf_file)
        output_filename = os.path.splitext(pdf_file)[0] + ".json"
        output_path = os.path.join(OUTPUT_FOLDER, output_filename)
        
        print(f"--- Processing: {pdf_file} ---")
        
        # Check if already processed
        if os.path.exists(output_path):
            print(f"  [Skip] {output_filename} already exists.")
            continue

        pages = extract_pdf_pages(input_path)
        if not pages:
            print(f"  [Skip] No content extracted from {pdf_file}.\n")
            continue

        all_extracted_products = []
        
        # Limit processing to first 30 content-rich pages per PDF for efficiency 
        # (Users can adjust this limit in the script below)
        limit_pages = 30
        pages_to_process = pages[:limit_pages]
        
        for entry in pages_to_process:
            pg_num = entry['page']
            text = entry['text']
            print(f"  Page {pg_num}/{len(pages)} (len {len(text)})... ", end="", flush=True)
            
            # Simple keyword relevance filtering for Meril list to keep context small
            text_lower = text.lower()
            keywords = set(re.findall(r'\w+', text_lower))
            relevant_meril = [m for m in meril_master if m['category'].lower() in keywords or any(word.lower() in keywords for word in str(m['name']).split()[:2])]
            
            # Process with GPT
            p_list = process_page_with_gpt(text, relevant_meril, client)
            all_extracted_products.extend(p_list)
            print(f"Found {len(p_list)} products.", flush=True)
            
            # Incremental save
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(all_extracted_products, f, indent=2)

        print(f"\n  [Success] Saved {len(all_extracted_products)} products to {output_path}\n")

    print("--- AUTOMATION COMPLETE ---")

if __name__ == "__main__":
    main()
