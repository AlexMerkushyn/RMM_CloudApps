import json
import sys
import urllib.request
import urllib.error

API_URL = "http://localhost:8000"

def make_request(url, method="GET", data=None):
    headers = {"Content-Type": "application/json"}
    if data:
        data = json.dumps(data).encode("utf-8")
    
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"HTTP Error {e.code}: {e.read().decode('utf-8')}")
        raise
    except urllib.error.URLError as e:
        print(f"URL Error: {e.reason}")
        raise

def create_company_if_not_exists(name, slug):
    print(f"Checking if company '{name}' exists...")
    try:
        companies = make_request(f"{API_URL}/api/companies/")
        
        for company in companies:
            if company['name'] == name:
                print(f"Company '{name}' already exists with ID: {company['id']}")
                return company['id']
        
        print(f"Creating company '{name}'...")
        payload = {
            "name": name,
            "slug": slug,
            "is_active": True
        }
        new_company = make_request(f"{API_URL}/api/companies/", method="POST", data=payload)
        print(f"Created company '{name}' with ID: {new_company['id']}")
        return new_company['id']
        
    except Exception as e:
        print(f"Error managing company: {e}")
        sys.exit(1)

def create_schema(company_id):
    print(f"Creating schema for company ID: {company_id}...")
    
    # Define the schema with dependencies
    json_schema = {
        "title": "פתיחת קריאת שירות",
        "type": "object",
        "properties": {
            "call_type": {
                "type": "string",
                "title": "סוג קריה",
                "enum": [
                    "קריאה רגילה",
                    "פתיחת משתמש רגיל",
                    "פתיחת הרשעות ל DUO"
                ]
            }
        },
        "required": ["call_type"],
        "dependencies": {
            "call_type": {
                "oneOf": [
                    {
                        "properties": {
                            "call_type": {
                                "enum": ["קריאה רגילה"]
                            },
                            "username": {
                                "type": "string",
                                "title": "שם משתמש"
                            },
                            "first_name": {
                                "type": "string",
                                "title": "שם פרטי"
                            },
                            "last_name": {
                                "type": "string",
                                "title": "שם משפחה"
                            },
                            "role": {
                                "type": "string",
                                "title": "תפקיד"
                            },
                            "company_division": {
                                "type": "string",
                                "title": "חטיבה",
                                "enum": ["פעמית", "תבניכל", "אור פעמית"]
                            },
                            "phone": {
                                "type": "string",
                                "title": "מספר טלפון"
                            },
                            "distribution_list": {
                                "type": "string",
                                "title": "שיוך לרשימות תפוצה"
                            }
                        },
                        "required": ["username", "first_name", "last_name"]
                    },
                    {
                        "properties": {
                            "call_type": {
                                "enum": ["פתיחת משתמש רגיל"]
                            }
                        }
                    },
                    {
                        "properties": {
                            "call_type": {
                                "enum": ["פתיחת הרשעות ל DUO"]
                            }
                        }
                    }
                ]
            }
        }
    }

    ui_schema = {
        "call_type": {
            "ui:widget": "select"
        },
        "company_division": {
             "ui:widget": "select"
        }
    }

    payload = {
        "schema_type": "TICKET",
        "json_schema": json_schema,
        "ui_schema": ui_schema
    }

    try:
        make_request(f"{API_URL}/api/companies/{company_id}/schema", method="PUT", data=payload)
        print("Schema successfully saved!")
    except Exception as e:
        print(f"Error saving schema: {e}")
        sys.exit(1)

def main():
    company_name = "פעמית תבניכול"
    company_slug = "peamit-final-test" 
    
    # We use a unique slug/name to ensure we find it easily. 
    # But user asked for specific name "פעמית תבניכול".
    # The script checks by name first.
    
    company_id = create_company_if_not_exists(company_name, company_slug)
    create_schema(company_id)

if __name__ == "__main__":
    main()
