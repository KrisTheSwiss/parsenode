import os
import subprocess
import tempfile
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import JSONResponse
from pypdf import PdfReader
import pytesseract
from PIL import Image

app = FastAPI(title="ParseNode Engine")

def parse_djvu(file_path: str) -> str:
    """Extracts text from DjVu files via system djvutxt utility."""
    try:
        result = subprocess.run(
            ["djvutxt", file_path],
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        raise HTTPException(status_code=422, detail=f"DjVu parsing failed: {e.stderr}")

def parse_pdf(file_path: str) -> str:
    """Extracts text from standard PDF pages."""
    try:
        reader = PdfReader(file_path)
        text_content = []
        for i, page in enumerate(reader.pages):
            text = page.extract_text()
            if text:
                text_content.append(text)
        return "\n\n".join(text_content)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"PDF parsing failed: {str(e)}")

def parse_tiff(file_path: str) -> str:
    """Performs layout OCR on TIFF images."""
    try:
        with Image.open(file_path) as img:
            text = pytesseract.image_to_string(img, lang="eng+deu")
            return text
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"TIFF OCR failed: {str(e)}")

@os.register_at_fork
def clean_memory():
    """Forced garbage collection hook for container RAM optimization."""
    import gc
    gc.collect()

@app.post("/v1/parse")
async def parse_document(file: UploadFile = File(...)):
    filename = file.filename.lower()
    
    # Enforce ephemeral tracking by using an isolated NamedTemporaryFile context
    with tempfile.NamedTemporaryFile(delete=True, suffix=os.path.splitext(filename)[1]) as temp_file:
        try:
            contents = await file.read()
            temp_file.write(contents)
            temp_file.flush()
            
            # Route processing based on file signatures / extensions
            if filename.endswith((".djvu", ".djv")):
                raw_text = parse_djvu(temp_file.name)
                detected_format = "application/x-djvu"
            elif filename.endswith(".pdf"):
                raw_text = parse_pdf(temp_file.name)
                detected_format = "application/pdf"
            elif filename.endswith((".tiff", ".tif")):
                raw_text = parse_tiff(temp_file.name)
                detected_format = "image/tiff"
            else:
                return JSONResponse(
                    status_code=400,
                    content={"error": "unsupported_format", "message": "Only PDF, TIFF, and DjVu formats are supported."}
                )

            if not raw_text.strip():
                return JSONResponse(
                    status_code=422,
                    content={"error": "empty_document", "message": "No structured text could be extracted from this asset."}
                )

            # Structure baseline text into raw Clean Markdown formatting
            markdown_payload = f"# Document: {file.filename}\n\n{raw_text}"
            
            return {
                "status": "success",
                "metadata": {
                    "formatDetected": detected_format,
                },
                "content": markdown_payload
            }

        finally:
            # Memory safety insurance: explicit data deletion out of volatility scope
            del contents
            import gc
            gc.collect()