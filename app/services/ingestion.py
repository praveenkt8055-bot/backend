import os
from fastapi import UploadFile
from pypdf import PdfReader
from docx import Document as DocxDocument
import requests
from bs4 import BeautifulSoup
from app.core.config import settings

class IngestionService:
    @staticmethod
    async def save_upload(file: UploadFile) -> str:
        file_path = os.path.join(settings.UPLOAD_DIR, file.filename)
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)
        return file_path

    @staticmethod
    def parse_file(file_path: str, file_type: str) -> str:
        if file_type == 'pdf':
            return IngestionService._parse_pdf(file_path)
        elif file_type == 'docx':
            return IngestionService._parse_docx(file_path)
        elif file_type == 'txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        else:
            raise ValueError("Unsupported file type")

    @staticmethod
    def parse_url(url: str) -> str:
        try:
            resp = requests.get(url)
            soup = BeautifulSoup(resp.content, 'html.parser')
            # remove scripts and styles
            for script in soup(["script", "style"]):
                script.decompose()
            return soup.get_text(separator='\n')
        except Exception as e:
            raise ValueError(f"Failed to parse URL: {str(e)}")

    @staticmethod
    def _parse_pdf(path: str) -> str:
        import re
        text = ""
        try:
            reader = PdfReader(path)
            for page in reader.pages:
                page_text = page.extract_text()
                # Fix vertical text issue: join single characters separated by newlines
                # This regex finds a word character, a newline, and another word character, and joins them.
                # It turns "H\ne\nl\nl\no" into "Hello"
                page_text = re.sub(r'(\w)\n(\w)', r'\1\2', page_text)
                text += page_text + "\n"
        except Exception as e:
            print(f"Error reading PDF: {e}")
        return text

    @staticmethod
    def _parse_docx(path: str) -> str:
        try:
            doc = DocxDocument(path)
            return "\n".join([p.text for p in doc.paragraphs])
        except Exception as e:
            print(f"Error reading DOCX: {e}")
            return ""
