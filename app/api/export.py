from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.services.export import ExportService

router = APIRouter()

class ExportRequest(BaseModel):
    content: str
    format: str # pdf, docx, md, txt
    title: str = "Export"

@router.post("/")
def export_content(req: ExportRequest):
    print(f"DEBUG: Export request received. Format: {req.format}, Title: {req.title}")
    try:
        if req.format == "pdf":
            buffer = ExportService.to_pdf(req.content, req.title)
            media_type = "application/pdf"
            filename = f"{req.title}.pdf"
        elif req.format == "docx":
            buffer = ExportService.to_docx(req.content, req.title)
            media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            filename = f"{req.title}.docx"
        elif req.format == "md":
            buffer = ExportService.to_markdown(req.content, req.title)
            media_type = "text/markdown"
            filename = f"{req.title}.md"
        elif req.format == "txt":
            buffer = ExportService.to_txt(req.content, req.title)
            media_type = "text/plain"
            filename = f"{req.title}.txt"
        else:
            raise HTTPException(status_code=400, detail="Unsupported format")
            
        print("DEBUG: Export successful. Returning stream.")
        return StreamingResponse(
            buffer, 
            media_type=media_type, 
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        import traceback
        trace = traceback.format_exc()
        print(f"DEBUG: Export failed. Error: {e}")
        print(f"DEBUG: Traceback: {trace}")
        raise HTTPException(status_code=500, detail=str(e))
