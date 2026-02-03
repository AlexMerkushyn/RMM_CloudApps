import os
import sys
# Add backend to path to import app
sys.path.append(os.getcwd())

from app.utils.knowledge_utils import export_to_docx, export_to_pdf

def test_rich_exports():
    rich_title = "בדיקת ייצוא עם תמונות וקוד"
    rich_content = """
    <h2>כותרת משנה בעברית</h2>
    <p>זהו טקסט המכיל תמונה וקוד.</p>
    
    <img src="https://www.google.com/images/branding/googlelogo/1x/googlelogo_color_272x92dp.png" alt="Google Logo">
    
    <p>להלן קוד לדוגמה:</p>
    <pre>
def hello_world():
    print("שלום עולם")
    return True
    </pre>
    
    <p>וטבלה לסיום:</p>
    <table>
        <tr><th>עמודה 1</th><th>עמודה 2</th></tr>
        <tr><td>נתון א</td><td>נתון ב</td></tr>
    </table>
    """
    
    os.makedirs("test_exports", exist_ok=True)
    
    print("Testing Word Export (Rich Content)...")
    try:
        docx_stream = export_to_docx(rich_title, rich_content)
        with open("test_exports/test_rich_hebrew.docx", "wb") as f:
            f.write(docx_stream.read())
        print("Word Success: test_exports/test_rich_hebrew.docx")
    except Exception as e:
        print(f"Word Failure: {e}")

    print("\nTesting PDF Export (Rich Content)...")
    try:
        pdf_stream = export_to_pdf(rich_title, rich_content)
        with open("test_exports/test_rich_hebrew.pdf", "wb") as f:
            f.write(pdf_stream.read())
        print("PDF Success: test_exports/test_rich_hebrew.pdf")
    except Exception as e:
        print(f"PDF Failure: {e}")

if __name__ == "__main__":
    test_rich_exports()
