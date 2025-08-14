import re
import PyPDF2
import pandas as pd
from sklearn.linear_model import LinearRegression
import numpy as np

def extract_latest_revenue(pdf_path):
    all_text = ""
    try:
        with open(pdf_path, 'rb') as pdf_file:
            pdf_reader = PyPDF2.PdfReader(pdf_file)
            for page in pdf_reader.pages:
                page_text = page.extract_text()
                if page_text:
                    all_text += page_text.replace('\n', ' ')
    except Exception as e:
        print(f"Error reading PDF: {e}")
        return None

    pattern_prod = r"Productivity and Business Processes\s*\$\s*([\d,]+)"
    pattern_cloud = r"Intelligent Cloud\s+([\d,]+)"
    pattern_pc = r"More Personal Computing\s+([\d,]+)"

    match_prod = re.search(pattern_prod, all_text)
    match_cloud = re.search(pattern_cloud, all_text)
    match_pc = re.search(pattern_pc, all_text)

    revenues = {}
    if match_prod: revenues['Productivity'] = int(match_prod.group(1).replace(',', ''))
    if match_cloud: revenues['Intelligent_Cloud'] = int(match_cloud.group(1).replace(',', ''))
    if match_pc: revenues['Personal_Computing'] = int(match_pc.group(1).replace(',', ''))
    return revenues

def run_analysis(pdf_path):
    latest_revenues = extract_latest_revenue(pdf_path)
    if not latest_revenues or len(latest_revenues) < 3:
        return None # Failed to get data

    data = {
        'Year': [2022, 2023, 2024],
        'Productivity': [63364, 69274, latest_revenues['Productivity']],
        'Intelligent_Cloud': [75251, 87907, latest_revenues['Intelligent_Cloud']],
        'Personal_Computing': [59655, 54734, latest_revenues['Personal_Computing']]
    }
    df = pd.DataFrame(data)

    X = df[['Year']]
    model_prod = LinearRegression().fit(X, df['Productivity'])
    model_cloud = LinearRegression().fit(X, df['Intelligent_Cloud'])
    model_pc = LinearRegression().fit(X, df['Personal_Computing'])
    
    future_years = pd.DataFrame({'Year': [2025, 2026, 2027, 2028, 2029]})
    
    forecast_data = {
        'years': future_years['Year'].tolist(),
        'productivity': model_prod.predict(future_years).tolist(),
        'cloud': model_cloud.predict(future_years).tolist(),
        'pc': model_pc.predict(future_years).tolist()
    }
    return forecast_data