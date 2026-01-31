import requests
import json
import sys

BASE_URL = "http://127.0.0.1:8000/api"

def debug_kb():
    # 1. Get Companies
    try:
        r = requests.get(f"{BASE_URL}/companies/")
        r.raise_for_status()
        companies = r.json()
        print(f"Found {len(companies)} companies.")
        if not companies:
            print("No companies found. Cannot test KB.")
            return
        
        company_id = companies[0]["id"]
        print(f"Testing with Company ID: {company_id}")
    except Exception as e:
        print(f"Failed to get companies: {e}")
        return

    # 2. Create Article
    article_data = {
        "title": "Test Article from Debug Script",
        "content": "<p>This is a test content.</p>",
        "tags": ["test", "debug"]
    }
    
    try:
        print("Attempting to create article...")
        r = requests.post(f"{BASE_URL}/companies/{company_id}/articles", json=article_data)
        print(f"Create Response Code: {r.status_code}")
        if r.status_code != 200:
            print(f"Create Error: {r.text}")
        else:
            article = r.json()
            print(f"Article Created: {article['id']}")
            
    except Exception as e:
        print(f"Failed to create article: {e}")

    # 3. List Articles
    try:
        print("Listing articles...")
        r = requests.get(f"{BASE_URL}/companies/{company_id}/articles")
        r.raise_for_status()
        articles = r.json()
        print(f"Found {len(articles)} articles.")
        for a in articles:
            print(f" - {a['title']} ({a['id']})")
    except Exception as e:
        print(f"Failed to list articles: {e}")

if __name__ == "__main__":
    debug_kb()
