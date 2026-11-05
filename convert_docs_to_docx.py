import os
import re
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

def set_cell_background(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))

def set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for m, val in [('w:top', top), ('w:bottom', bottom), ('w:left', left), ('w:right', right)]:
        node = OxmlElement(m)
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)

def md_to_docx(md_path, docx_path):
    doc = Document()
    
    # Page setup - 1 inch margins
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        
    with open(md_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    in_code_block = False
    code_lines = []
    in_table = False
    table_lines = []
    
    def flush_table(tbl_lines):
        if not tbl_lines:
            return
        rows = []
        for l in tbl_lines:
            # strip leading/trailing pipes and split
            stripped = l.strip()
            if stripped.startswith('|') and stripped.endswith('|'):
                stripped = stripped[1:-1]
            cells = [c.strip() for c in stripped.split('|')]
            # ignore separator rows like |---|---|
            if all(re.match(r'^:?-+:?$', c) for c in cells if c):
                continue
            rows.append(cells)
        if not rows:
            return
            
        num_cols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=num_cols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        
        for r_idx, row in enumerate(rows):
            for c_idx in range(num_cols):
                cell = table.cell(r_idx, c_idx)
                text = row[c_idx] if c_idx < len(row) else ""
                cell.text = text
                set_cell_margins(cell, top=120, bottom=120, left=160, right=160)
                
                # Header styling
                if r_idx == 0:
                    set_cell_background(cell, "1F497D")
                    for p in cell.paragraphs:
                        for run in p.runs:
                            run.font.bold = True
                            run.font.color.rgb = RGBColor(255, 255, 255)
                            run.font.size = Pt(9.5)
                else:
                    if r_idx % 2 == 1:
                        set_cell_background(cell, "F2F5F8")
                    else:
                        set_cell_background(cell, "FFFFFF")
                    for p in cell.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9.5)
                            run.font.color.rgb = RGBColor(51, 51, 51)
        doc.add_paragraph() # Spacing
    
    i = 0
    while i < len(lines):
        line = lines[i].rstrip('\r\n')
        
        # Check code block
        if line.startswith('```'):
            if in_code_block:
                in_code_block = False
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.2)
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(6)
                code_text = '\n'.join(code_lines)
                run = p.add_run(code_text)
                run.font.name = 'Consolas'
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(34, 34, 34)
                code_lines = []
            else:
                in_code_block = True
                code_lines = []
            i += 1
            continue
            
        if in_code_block:
            code_lines.append(line)
            i += 1
            continue
            
        # Check table
        if line.strip().startswith('|') and '|' in line.strip()[1:]:
            in_table = True
            table_lines.append(line)
            i += 1
            continue
        else:
            if in_table:
                flush_table(table_lines)
                in_table = False
                table_lines = []
                
        # Headings
        if line.startswith('# '):
            p = doc.add_heading(line[2:].strip(), level=1)
            p.paragraph_format.space_before = Pt(12)
            p.paragraph_format.space_after = Pt(6)
            for run in p.runs:
                run.font.name = 'Calibri'
                run.font.color.rgb = RGBColor(31, 73, 125)
        elif line.startswith('## '):
            p = doc.add_heading(line[3:].strip(), level=2)
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(4)
            for run in p.runs:
                run.font.name = 'Calibri'
                run.font.color.rgb = RGBColor(31, 73, 125)
        elif line.startswith('### '):
            p = doc.add_heading(line[4:].strip(), level=3)
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(2)
            for run in p.runs:
                run.font.name = 'Calibri'
                run.font.color.rgb = RGBColor(79, 129, 189)
        elif line.startswith('> '):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.3)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
            run = p.add_run(line[2:].strip())
            run.font.italic = True
            run.font.color.rgb = RGBColor(80, 80, 80)
        elif line.startswith('* ') or line.startswith('- '):
            p = doc.add_paragraph(style='List Bullet')
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            # Simple markdown bold parsing
            parts = re.split(r'(\*\*.*?\*\*)', line[2:].strip())
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    run = p.add_run(part[2:-2])
                    run.bold = True
                else:
                    p.add_run(part)
        elif re.match(r'^\d+\.\s', line):
            m = re.match(r'^(\d+\.\s)(.*)', line)
            p = doc.add_paragraph(style='List Number')
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            parts = re.split(r'(\*\*.*?\*\*)', m.group(2))
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    run = p.add_run(part[2:-2])
                    run.bold = True
                else:
                    p.add_run(part)
        elif line.strip() == '---':
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
        elif line.strip() == '':
            pass
        else:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(4)
            parts = re.split(r'(\*\*.*?\*\*)', line)
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    run = p.add_run(part[2:-2])
                    run.bold = True
                else:
                    p.add_run(part)
        i += 1
        
    if in_table:
        flush_table(table_lines)
        
    doc.save(docx_path)
    print(f"Successfully generated: {docx_path}")

def convert_all():
    docs_dir = r"v:\M.Tech Research and Development\docs"
    files = [f for f in os.listdir(docs_dir) if f.endswith('.md')]
    for f in sorted(files):
        md_file = os.path.join(docs_dir, f)
        docx_file = os.path.join(docs_dir, f.replace('.md', '.docx'))
        try:
            md_to_docx(md_file, docx_file)
        except Exception as e:
            print(f"Error converting {f}: {e}")

if __name__ == '__main__':
    convert_all()
