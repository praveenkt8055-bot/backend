from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import io
from fastapi.responses import StreamingResponse

# Try importing docx
try:
    from docx import Document
except ImportError:
    Document = None

# Try importing reportlab
try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import simpleSplit
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

router = APIRouter()

class ExportRequest(BaseModel):
    title: str
    content: str
    format: str = 'pdf' # pdf, docx

@router.post('/')
async def export_content(req: ExportRequest):
    if req.format.lower() == 'pdf':
        if not REPORTLAB_AVAILABLE:
            raise HTTPException(status_code=501, detail='reportlab not installed')
        
        buffer = io.BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        
        # Title
        c.setFont("Helvetica-Bold", 16)
        c.drawString(72, height - 72, req.title)
        
        # Content
        c.setFont("Helvetica", 12)
        y = height - 100
        margin = 72
        max_width = width - 2 * margin
        
        # Simple text wrapping
        for line in req.content.split('\n'):
            # Handle wrapping
            wrapped_lines = simpleSplit(line, "Helvetica", 12, max_width)
            for wrapped_line in wrapped_lines:
                if y < 72: # New page
                    c.showPage()
                    c.setFont("Helvetica", 12)
                    y = height - 72
                c.drawString(margin, y, wrapped_line)
                y -= 14
            y -= 6 # Extra space for paragraph
            
        c.save()
        buffer.seek(0)
        return StreamingResponse(buffer, media_type='application/pdf', headers={"Content-Disposition": f"attachment; filename={req.title}.pdf"})

    elif req.format.lower() == 'docx':
        if Document is None:
            raise HTTPException(status_code=501, detail='python-docx not installed')
        
        doc = Document()
        doc.add_heading(req.title, level=1)
        doc.add_paragraph(req.content)
        
        bio = io.BytesIO()
        doc.save(bio)
        bio.seek(0)
        return StreamingResponse(bio, media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document', headers={"Content-Disposition": f"attachment; filename={req.title}.docx"})
    
    else:
        raise HTTPException(status_code=400, detail="Unsupported format")
