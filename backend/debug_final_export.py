import os
import sys
# Add backend to path to import app
sys.path.append(os.getcwd())

from app.utils.knowledge_utils import export_to_docx, export_to_pdf

def test_final_exports():
    test_title = "בדיקה סופית: תמונה, קוד ועברית"
    # Using one of the existing files found in data/uploads
    img_name = "20260128052504_cloudapps.png"
    
    test_content = f"""
    <h1 style="text-align: right;">שלום עולם - בדיקת מערכת</h1>
    <p>זהו טקסט בעברית שאמור להיות מוצג מימין לשמאל בצורה תקינה גם בוורד וגם ב-PDF.</p>
    
    <h2>תמונה מהמערכת:</h2>
    <img src="/api/static/{img_name}" alt="Local Test Image">
    
    <h3>בלוק קוד:</h3>
    <pre>
def test_hebrew():
    text = "שלום"
    print(text[::-1]) # Reverse for testing
    </pre>
    
    <p>רשימה לבדיקה:</p>
    <ul>
        <li>פריט ראשון בעברית</li>
        <li>פריט שני עם <b>טקסט מודגש</b></li>
    </ul>
    """
    
    os.makedirs("test_exports_final", exist_ok=True)
    
    print("Testing FINAL Word Export...")
    try:
        docx_stream = export_to_docx(test_title, test_content)
        with open("test_exports_final/final_test.docx", "wb") as f:
            f.write(docx_stream.read())
        print("Word Success: test_exports_final/final_test.docx")
    except Exception as e:
        print(f"Word Failure: {e}")

    print("\nTesting FINAL PDF Export...")
    try:
        pdf_stream = export_to_pdf(test_title, test_content)
        with open("test_exports_final/final_test.pdf", "wb") as f:
            f.write(pdf_stream.read())
        print("PDF Success: test_exports_final/final_test.pdf")
    except Exception as e:
        print(f"PDF Failure: {e}")

if __name__ == "__main__":
    test_final_exports()
