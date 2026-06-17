import io
from typing import List
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.responses import StreamingResponse
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter

app = FastAPI(
    title="Deterministic PDF Engine",
    description="In-memory text extraction, metadata parsing, merging, splitting, and rotating.",
    version="1.0.0"
)

def validate_pdf(file: UploadFile):
    """Ensures input files are strictly PDFs based on extension."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail=f"File '{file.filename}' must be a PDF.")

@app.post("/extract-text", tags=["Extraction"])
async def extract_text(file: UploadFile = File(...)):
    """Extracts raw text page-by-page using PyMuPDF's ultra-fast C-engine."""
    validate_pdf(file)
    try:
        contents = await file.read()
        # Open directly from memory bytes
        doc = fitz.open(stream=contents, filetype="pdf")
        
        extracted = []
        for page_num, page in enumerate(doc):
            extracted.append({
                "page": page_num + 1,
                "text": page.get_text().strip()
            })
            
        return {
            "filename": file.filename,
            "total_pages": len(doc),
            "content": extracted
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Text extraction failed: {str(e)}")

@app.post("/extract-metadata", tags=["Extraction"])
async def extract_metadata(file: UploadFile = File(...)):
    """Parses document information, format specs, and encryption status."""
    validate_pdf(file)
    try:
        contents = await file.read()
        doc = fitz.open(stream=contents, filetype="pdf")
        return {
            "filename": file.filename,
            "total_pages": len(doc),
            "is_encrypted": doc.is_encrypted,
            "metadata": doc.metadata
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Metadata parsing failed: {str(e)}")

@app.post("/merge", tags=["Manipulation"])
async def merge_pdfs(files: List[UploadFile] = File(...)):
    """Merges multiple PDF payloads into a single download stream sequentially."""
    if len(files) < 2:
        raise HTTPException(status_code=400, detail="Provide at least two files to merge.")
    
    writer = PdfWriter()
    try:
        for file in files:
            validate_pdf(file)
            file_bytes = await file.read()
            # Append directly via memory buffers
            writer.append(io.BytesIO(file_bytes))
            
        output_buffer = io.BytesIO()
        writer.write(output_buffer)
        output_buffer.seek(0)
        
        return StreamingResponse(
            output_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=merged_output.pdf"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF merging failed: {str(e)}")

@app.post("/split", tags=["Manipulation"])
async def split_pdf(
    file: UploadFile = File(...), 
    pages: str = Query(..., description="Target pages/ranges comma-separated. E.g., '1,2,5' or '1-4'")
):
    """Extracts specified pages or subsets to construct a brand new document."""
    validate_pdf(file)
    try:
        file_bytes = await file.read()
        reader = PdfReader(io.BytesIO(file_bytes))
        writer = PdfWriter()
        total_pages = len(reader.pages)
        
        # Parse expressions safely (e.g., "1-3,5")
        target_indices = set()
        for section in pages.split(","):
            if "-" in section:
                start, end = map(int, section.split("-"))
                for p in range(start, end + 1):
                    if 1 <= p <= total_pages:
                        target_indices.add(p - 1)
            else:
                p = int(section)
                if 1 <= p <= total_pages:
                    target_indices.add(p - 1)
                    
        if not target_indices:
            raise HTTPException(status_code=400, detail="Requested page ranges are out of document bounds.")
            
        for idx in sorted(list(target_indices)):
            writer.add_page(reader.pages[idx])
            
        output_buffer = io.BytesIO()
        writer.write(output_buffer)
        output_buffer.seek(0)
        
        return StreamingResponse(
            output_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=split_{file.filename}"}
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid page format string. Example formats: '1-3' or '1,3,5'")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF splitting failed: {str(e)}")

@app.post("/rotate", tags=["Manipulation"])
async def rotate_pdf(
    file: UploadFile = File(...), 
    degrees: int = Query(..., description="Clockwise rotation step: 90, 180, or 270")
):
    """Applies clean orientation changes across every page in the document."""
    validate_pdf(file)
    if degrees not in [90, 180, 270]:
        raise HTTPException(status_code=400, detail="Rotation angle must be exactly 90, 180, or 270 degrees.")
        
    try:
        file_bytes = await file.read()
        reader = PdfReader(io.BytesIO(file_bytes))
        writer = PdfWriter()
        
        for page in reader.pages:
            page.rotate(degrees)
            writer.add_page(page)
            
        output_buffer = io.BytesIO()
        writer.write(output_buffer)
        output_buffer.seek(0)
        
        return StreamingResponse(
            output_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=rotated_{file.filename}"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF rotation failed: {str(e)}")