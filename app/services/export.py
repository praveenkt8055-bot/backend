from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from docx import Document
import io

class ExportService:
    @staticmethod
    def to_pdf(content: str, title: str = "Export") -> io.BytesIO:
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.pagesizes import letter
        import re
        import html

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        story = []

        # Add Title
        story.append(Paragraph(title, styles['Title']))
        story.append(Spacer(1, 12))

        # Process Content (Simple Markdown to ReportLab XML)
        # 1. Bold: **text** -> <b>text</b>
        # 2. Italics: *text* -> <i>text</i>
        # 3. Headers: # Text -> <font size="14"><b>Text</b></font>
        
        lines = content.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                story.append(Spacer(1, 6))
                continue
            
            # Headers
            if line.startswith('# '):
                text = line[2:]
                text = html.escape(text)
                story.append(Paragraph(f'<font size="16"><b>{text}</b></font>', styles['Heading1']))
            elif line.startswith('## '):
                text = line[3:]
                text = html.escape(text)
                story.append(Paragraph(f'<font size="14"><b>{text}</b></font>', styles['Heading2']))
            elif line.startswith('### '):
                text = line[4:]
                text = html.escape(text)
                story.append(Paragraph(f'<font size="12"><b>{text}</b></font>', styles['Heading3']))
            else:
                # Regular text - Escape FIRST, then apply tags
                # Note: This is tricky because we want to support markdown bold/italic but escape other XML stuff.
                # If we escape first, **foo** becomes **foo**, which we can then replace.
                # If content has <b>foo</b>, escaping makes it &lt;b&gt;foo&lt;/b&gt; (safe).
                
                line = html.escape(line)
                
                # Bold
                line = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', line)
                # Italics
                line = re.sub(r'\*(.*?)\*', r'<i>\1</i>', line)
                # Bullet points
                if line.startswith('- ') or line.startswith('&bull; '): # &bull; comes from where? Ah, logic below.
                     # wait, line is already escaped. If it started with "- ", it still does.
                     if line.startswith('- '):
                        line = f'&bull; {line[2:]}'
                
                story.append(Paragraph(line, styles['Normal']))
                story.append(Spacer(1, 4))
            
        doc.build(story)
        buffer.seek(0)
        return buffer

    @staticmethod
    def to_docx(content: str, title: str = "Export") -> io.BytesIO:
        doc = Document()
        doc.add_heading(title, 0)
        
        for para in content.split('\n'):
            if para.strip():
                doc.add_paragraph(para)
                
        buffer = io.BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        return buffer

    @staticmethod
    def to_markdown(content: str, title: str = "Export") -> io.BytesIO:
        md = f"# {title}\n\n{content}"
        buffer = io.BytesIO(md.encode('utf-8'))
        buffer.seek(0)
        return buffer

    @staticmethod
    def to_txt(content: str, title: str = "Export") -> io.BytesIO:
        txt = f"{title}\n{'='*len(title)}\n\n{content}"
        buffer = io.BytesIO(txt.encode('utf-8'))
        buffer.seek(0)
        return buffer
