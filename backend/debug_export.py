import os
import sys
# Add backend to path to import app
sys.path.append(os.getcwd())

from app.utils.knowledge_utils import export_to_docx, export_to_pdf

def test_exports():
    hebrew_title = "בדיקת ייצוא בעברית"
    hebrew_content = """
    <h2>כותרת משנה בעברית</h2>
    <p>זהו טקסט בעברית שצריך לצאת בצורה תקינה לקובץ וורד ולפידיאף.</p>
    <ul>
        <li>פריט ראשון ברשימה</li>
        <li>פריט שני עם <strong>טקסט מודגש</strong></li>
    </ul>
    <table>
        <tr><th>עמודה 1</th><th>עמודה 2</th></tr>
        <tr><td>נתון א</td><td>נתון ב</td></tr>
    </table>
    """
    
    os.makedirs("test_exports", exist_ok=True)
    
    print("Testing Word Export...")
    try:
        print("Calling export_to_docx...")
        docx_stream = export_to_docx(hebrew_title, hebrew_content)
        print("Export function returned docx stream")
        with open("test_exports/test_hebrew.docx", "wb") as f:
            f.write(docx_stream.read())
        print("Word Success: test_exports/test_hebrew.docx")
    except Exception as e:
        print(f"Word Failure: {e}")

    print("\nTesting PDF Export...")
    try:
        print("Calling export_to_pdf...")
        pdf_stream = export_to_pdf(hebrew_title, hebrew_content)
        print("Export function returned pdf stream")
        with open("test_exports/test_hebrew.pdf", "wb") as f:
            f.write(pdf_stream.read())
        print("PDF Success: test_exports/test_hebrew.pdf")
    except Exception as e:
        print(f"PDF Failure: {e}")

if __name__ == "__main__":
    test_exports()
