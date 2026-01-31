import sys
import os

# Add backend directory to python path
sys.path.append(os.getcwd())

try:
    print("Attempting to import app.main...")
    from app.main import app
    print("Successfully imported app.main")
    
    from app.schemas.company import CompanyRead
    print("Successfully imported CompanyRead schema")
    
except Exception as e:
    import traceback
    traceback.print_exc()
