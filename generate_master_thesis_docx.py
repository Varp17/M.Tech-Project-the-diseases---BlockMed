"""
M.Tech Thesis Master Dossier — Publication-Grade DOCX Generator
Generates the comprehensive, unified Master M.Tech Thesis & Implementation Dossier DOCX.
Target: v:\\M.Tech Research and Development\\M_Tech_Thesis_Master_Dossier_Final.docx
"""

import os
import sys
import io
import re

# Ensure UTF-8 output encoding for Windows consoles
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, r"V:\M.Tech Research and Development\.venv\Lib\site-packages")

from docx import Document
from docx.shared import Inches, Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml.ns import qn, nsdecls
from docx.oxml import OxmlElement, parse_xml

OUTPUT_PATH = r"v:\M.Tech Research and Development\M_Tech_Thesis_Master_Dossier_Final.docx"
DOCS_DIR    = r"v:\M.Tech Research and Development\docs"

# ── Color Palette ─────────────────────────────────────────────────────────────
NAVY_PRIMARY   = RGBColor(0x1F, 0x49, 0x7D)  # #1F497D Academic Navy
STEEL_BLUE     = RGBColor(0x2E, 0x75, 0xB6)  # #2E75B6 Section Accent
SLATE_GRAY     = RGBColor(0x59, 0x59, 0x59)  # #595959 Secondary Text
DARK_CHARCOAL  = RGBColor(0x26, 0x26, 0x26)  # #262626 Body Text
WHITE          = RGBColor(0xFF, 0xFF, 0xFF)
AMBER_WARNING  = RGBColor(0xB9, 0x77, 0x0E)
GREEN_SUCCESS  = RGBColor(0x1E, 0x7E, 0x34)
CODE_BG_HEX    = "F4F6F9"
TABLE_ALT_HEX  = "F2F5F8"
HEADER_BG_HEX  = "1F497D"

doc = Document()

# ── Page Geometry (Standard A4 with 1-inch margins) ───────────────────────────
for section in doc.sections:
    section.page_width   = Cm(21.0)
    section.page_height  = Cm(29.7)
    section.top_margin    = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin   = Inches(1.0)
    section.right_margin  = Inches(1.0)

# ── XML Helper Utilities ──────────────────────────────────────────────────────
def set_cell_background(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex.lstrip("#")}"/>'))

def set_cell_margins(cell, top=120, bottom=120, left=160, right=160):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for m, val in [('w:top', top), ('w:bottom', bottom), ('w:left', left), ('w:right', right)]:
        node = OxmlElement(m)
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)

def set_table_borders(table, border_color="D3D3D3"):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'  <w:bottom w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'  <w:left w:val="none"/>'
        f'  <w:right w:val="none"/>'
        f'  <w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'  <w:insideV w:val="none"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)

def add_callout_box(doc, text, box_type="info"):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(6.5)
    
    colors = {
        "info":    ("EEF4FA", "1F497D", "RESEARCH INSIGHT"),
        "warning": ("FEF7ED", "B9770E", "ATTACK / SECURITY VULNERABILITY"),
        "success": ("F0FDF4", "1E7E34", "MATHEMATICAL / ALGORITHMIC GUARANTEE"),
        "note":    ("F5F3FF", "6D28D9", "CRITICAL THESIS NOTE")
    }
    bg_hex, border_hex, tag = colors.get(box_type, colors["info"])
    
    cell = table.cell(0, 0)
    set_cell_background(cell, bg_hex)
    set_cell_margins(cell, top=160, bottom=160, left=220, right=200)
    
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'  <w:left w:val="single" w:sz="24" w:space="0" w:color="{border_hex}"/>'
        f'  <w:top w:val="none"/>'
        f'  <w:right w:val="none"/>'
        f'  <w:bottom w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)
    
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.15
    
    tag_run = p.add_run(f"[{tag}]\n")
    tag_run.bold = True
    tag_run.font.size = Pt(9.0)
    tag_run.font.name = "Calibri"
    r_val = int(border_hex[0:2], 16)
    g_val = int(border_hex[2:4], 16)
    b_val = int(border_hex[4:6], 16)
    tag_run.font.color.rgb = RGBColor(r_val, g_val, b_val)
    
    text_run = p.add_run(text)
    text_run.font.size = Pt(10.0)
    text_run.font.name = "Calibri"
    text_run.font.color.rgb = DARK_CHARCOAL
    
    p_spacer = doc.add_paragraph()
    p_spacer.paragraph_format.space_before = Pt(0)
    p_spacer.paragraph_format.space_after = Pt(4)

# ── Document Header & Footer ──────────────────────────────────────────────────
header = doc.sections[0].header
hp = header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
hrun = hp.add_run("M.Tech Thesis Research Dossier | Self-Healing Blockchain FL in Oncology")
hrun.font.name = "Calibri"
hrun.font.size = Pt(8.5)
hrun.font.color.rgb = SLATE_GRAY

footer = doc.sections[0].footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
frun = fp.add_run("Confidential & Academic Record — CSE M.Tech Research Framework")
frun.font.name = "Calibri"
frun.font.size = Pt(8.5)
frun.font.color.rgb = SLATE_GRAY

# ── Title Page ────────────────────────────────────────────────────────────────
def build_title_page():
    p_top = doc.add_paragraph()
    p_top.paragraph_format.space_before = Pt(36)
    
    p_degree = doc.add_paragraph()
    p_degree.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_deg = p_degree.add_run("MASTER OF TECHNOLOGY IN COMPUTER SCIENCE & ENGINEERING\nCOMPREHENSIVE RESEARCH THESIS & MASTER IMPLEMENTATION DOSSIER")
    r_deg.font.name = "Calibri"
    r_deg.font.size = Pt(12)
    r_deg.font.bold = True
    r_deg.font.color.rgb = STEEL_BLUE
    
    p_div = doc.add_paragraph()
    p_div.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_div.paragraph_format.space_before = Pt(8)
    p_div.paragraph_format.space_after = Pt(16)
    r_div = p_div.add_run("―" * 42)
    r_div.font.color.rgb = NAVY_PRIMARY
    
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(12)
    p_title.paragraph_format.space_after = Pt(16)
    p_title.paragraph_format.line_spacing = 1.2
    r_title = p_title.add_run("A Self-Healing Blockchain-Orchestrated\nFederated Learning Framework with Multi-Validator Rollback Against Poisoning Attacks in Heterogeneous Multi-Hospital Oncology")
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(22)
    r_title.font.bold = True
    r_title.font.color.rgb = NAVY_PRIMARY
    
    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_before = Pt(10)
    p_sub.paragraph_format.space_after = Pt(36)
    r_sub = p_sub.add_run("An End-to-End Mathematical, Architectural, Experimental, and Engineering Specification\nBenchmarked on Camelyon17-WILDS and BreakHis Multi-Scanner Histopathology")
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(11)
    r_sub.font.italic = True
    r_sub.font.color.rgb = SLATE_GRAY

    # Metadata Table
    tbl = doc.add_table(rows=6, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl.columns[0].width = Inches(2.4)
    tbl.columns[1].width = Inches(4.1)
    set_table_borders(tbl, "B0C4DE")
    
    meta_rows = [
        ("Candidate Name / Author:", "M.Tech CSE Research Scholar"),
        ("Research Domain:", "Byzantine-Robust Federated Learning & Healthcare AI"),
        ("Target Venues / Standards:", "IEEE Transactions on Medical Imaging / ACM CCS / NDSS"),
        ("Key Base Frameworks:", "FLTrust (NDSS'21), Biscotti (USENIX'20), BlockFL"),
        ("Evaluation Datasets:", "Camelyon17-WILDS (5 Centers/Scanners) & BreakHis (40X-400X)"),
        ("Academic Milestone:", "Phase I / Final Comprehensive Project Definition & Defense Dossier")
    ]
    
    for idx, (label, val) in enumerate(meta_rows):
        c0, c1 = tbl.cell(idx, 0), tbl.cell(idx, 1)
        set_cell_margins(c0, 80, 80, 100, 100)
        set_cell_margins(c1, 80, 80, 100, 100)
        if idx % 2 == 1:
            set_cell_background(c0, "F8FAFC")
            set_cell_background(c1, "F8FAFC")
        
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_before = Pt(1)
        p0.paragraph_format.space_after = Pt(1)
        r0 = p0.add_run(label)
        r0.font.bold = True
        r0.font.size = Pt(9.5)
        r0.font.color.rgb = NAVY_PRIMARY
        
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_before = Pt(1)
        p1.paragraph_format.space_after = Pt(1)
        r1 = p1.add_run(val)
        r1.font.size = Pt(9.5)
        r1.font.color.rgb = DARK_CHARCOAL

    p_foot = doc.add_paragraph()
    p_foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_foot.paragraph_format.space_before = Pt(48)
    r_foot = p_foot.add_run("DEPARTMENT OF COMPUTER SCIENCE & ENGINEERING\nACADEMIC YEAR 2025–2026")
    r_foot.font.bold = True
    r_foot.font.size = Pt(10.5)
    r_foot.font.color.rgb = STEEL_BLUE

    doc.add_page_break()

# ── Markdown Parser Engine ────────────────────────────────────────────────────
def render_markdown_file_to_docx(file_path, doc):
    with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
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
            stripped = l.strip()
            if stripped.startswith('|') and stripped.endswith('|'):
                stripped = stripped[1:-1]
            cells = [c.strip() for c in stripped.split('|')]
            if all(re.match(r'^:?-+:?$', c) for c in cells if c):
                continue
            rows.append(cells)
        if not rows:
            return
            
        num_cols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=num_cols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        set_table_borders(table)
        
        for r_idx, row in enumerate(rows):
            for c_idx in range(num_cols):
                cell = table.cell(r_idx, c_idx)
                text = row[c_idx] if c_idx < len(row) else ""
                cell.text = text
                set_cell_margins(cell, top=100, bottom=100, left=140, right=140)
                
                if r_idx == 0:
                    set_cell_background(cell, HEADER_BG_HEX)
                    for p in cell.paragraphs:
                        for run in p.runs:
                            run.font.name = "Calibri"
                            run.font.bold = True
                            run.font.color.rgb = WHITE
                            run.font.size = Pt(9.0)
                else:
                    if r_idx % 2 == 1:
                        set_cell_background(cell, TABLE_ALT_HEX)
                    else:
                        set_cell_background(cell, "FFFFFF")
                    for p in cell.paragraphs:
                        for run in p.runs:
                            run.font.name = "Calibri"
                            run.font.size = Pt(9.0)
                            run.font.color.rgb = DARK_CHARCOAL
        doc.add_paragraph() # Spacing
    
    i = 0
    while i < len(lines):
        line = lines[i].rstrip('\r\n')
        
        # Code block handling
        if line.startswith('```'):
            if in_code_block:
                in_code_block = False
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.2)
                p.paragraph_format.right_indent = Inches(0.2)
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(6)
                code_text = '\n'.join(code_lines)
                run = p.add_run(code_text)
                run.font.name = 'Consolas'
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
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
            
        # Table handling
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
        
        # Blockquote / Callout box handling
        if line.startswith('> '):
            quote_text = line[2:].strip()
            # gather multi-line quotes
            while i + 1 < len(lines) and lines[i+1].startswith('> '):
                i += 1
                quote_text += " " + lines[i][2:].strip()
            
            box_type = "info"
            lower_q = quote_text.lower()
            if "attack" in lower_q or "vulnerability" in lower_q or "poison" in lower_q or "byzantine" in lower_q:
                box_type = "warning"
            elif "theorem" in lower_q or "guarantee" in lower_q or "proof" in lower_q or "bound" in lower_q:
                box_type = "success"
            elif "note" in lower_q or "important" in lower_q or "milestone" in lower_q:
                box_type = "note"
                
            add_callout_box(doc, quote_text, box_type=box_type)
            i += 1
            continue

        # Headings
        if line.startswith('# '):
            p = doc.add_heading(line[2:].strip(), level=1)
            p.paragraph_format.space_before = Pt(16)
            p.paragraph_format.space_after = Pt(6)
            p.paragraph_format.keep_with_next = True
            for run in p.runs:
                run.font.name = 'Calibri'
                run.font.bold = True
                run.font.color.rgb = NAVY_PRIMARY
        elif line.startswith('## '):
            p = doc.add_heading(line[3:].strip(), level=2)
            p.paragraph_format.space_before = Pt(12)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.keep_with_next = True
            for run in p.runs:
                run.font.name = 'Calibri'
                run.font.bold = True
                run.font.color.rgb = STEEL_BLUE
        elif line.startswith('### '):
            p = doc.add_heading(line[4:].strip(), level=3)
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = True
            for run in p.runs:
                run.font.name = 'Calibri'
                run.font.bold = True
                run.font.color.rgb = DARK_CHARCOAL
        elif line.startswith('#### '):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = True
            run = p.add_run(line[5:].strip())
            run.font.name = 'Calibri'
            run.font.bold = True
            run.font.size = Pt(10.5)
            run.font.color.rgb = STEEL_BLUE
        # Bullet list
        elif line.strip().startswith('* ') or line.strip().startswith('- '):
            indent_level = len(line) - len(line.lstrip())
            p = doc.add_paragraph(style='List Bullet')
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.15
            content = line.strip()[2:].strip()
            
            parts = re.split(r'(\*\*.*?\*\*)', content)
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    run = p.add_run(part[2:-2])
                    run.font.name = 'Calibri'
                    run.bold = True
                else:
                    run = p.add_run(part)
                    run.font.name = 'Calibri'
                run.font.size = Pt(10)
        # Numbered list
        elif re.match(r'^\s*\d+\.\s', line):
            m = re.match(r'^\s*(\d+)\.\s+(.*)$', line)
            p = doc.add_paragraph(style='List Number')
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.15
            content = m.group(2) if m else line
            
            parts = re.split(r'(\*\*.*?\*\*)', content)
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    run = p.add_run(part[2:-2])
                    run.font.name = 'Calibri'
                    run.bold = True
                else:
                    run = p.add_run(part)
                    run.font.name = 'Calibri'
                run.font.size = Pt(10)
        elif line.strip() == '---':
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
        elif line.strip() == '':
            pass
        else:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.15
            parts = re.split(r'(\*\*.*?\*\*)', line)
            for part in parts:
                if part.startswith('**') and part.endswith('**'):
                    run = p.add_run(part[2:-2])
                    run.font.name = 'Calibri'
                    run.bold = True
                else:
                    run = p.add_run(part)
                    run.font.name = 'Calibri'
                run.font.size = Pt(10)
                run.font.color.rgb = DARK_CHARCOAL
        i += 1
        
    if in_table:
        flush_table(table_lines)

# ── Main Assembly Routine ─────────────────────────────────────────────────────
def build_master_thesis_document():
    print("Initializing M.Tech Thesis Master Dossier construction...")
    build_title_page()
    
    # Table of Contents Preview Section
    p_toc = doc.add_heading("Master Table of Contents & Dossier Structure", level=1)
    p_toc.paragraph_format.space_before = Pt(12)
    p_toc.paragraph_format.space_after = Pt(8)
    for r in p_toc.runs:
        r.font.name = "Calibri"
        r.font.bold = True
        r.font.color.rgb = NAVY_PRIMARY
        
    toc_table = doc.add_table(rows=13, cols=3)
    toc_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    toc_table.autofit = False
    toc_table.columns[0].width = Inches(1.0)
    toc_table.columns[1].width = Inches(4.0)
    toc_table.columns[2].width = Inches(1.5)
    set_table_borders(toc_table)
    
    headers = ["Part", "Module Title & Scope", "Academic Significance"]
    for c_idx, h in enumerate(headers):
        cell = toc_table.cell(0, c_idx)
        cell.text = h
        set_cell_background(cell, HEADER_BG_HEX)
        set_cell_margins(cell, 100, 100, 120, 120)
        for p in cell.paragraphs:
            for r in p.runs:
                r.font.bold = True
                r.font.color.rgb = WHITE
                r.font.size = Pt(9.0)

    modules_meta = [
        ("Part I", "01: Guide Presentation & Defense Dossier", "Viva Voce & 11-Slide Defense"),
        ("Part II", "02: Comprehensive Literature Review & Gap Analysis", "Taxonomy & 7 Base Papers"),
        ("Part III", "03: System Architecture & Mathematical Specification", "Dual-Layer Smart Contracts"),
        ("Part IV", "04: 90-Day Implementation Handbook", "Execution Roadmap & Sprints"),
        ("Part V", "05: Clinical Oncology & Medical Imaging Foundations", "Camelyon17 & BreakHis"),
        ("Part VI", "06: Adversarial Threat Modeling & Attack Mathematics", "Poisoning & Stealth Backdoors"),
        ("Part VII", "07: Blockchain Gas Economics & Storage Architecture", "Calldata, EVM & IPFS"),
        ("Part VIII", "08: Zero-to-Hero Foundational Learning Curriculum", "PyTorch, Web3 & Solidity"),
        ("Part IX", "09: End-to-End Deployed Product Architecture", "Hospital Microservices & API"),
        ("Part X", "10: Self-Healing Backtracking & Quarantine Protocol", "DAG Checkpoints & Slashing"),
        ("Part XI", "11: Unified Mathematical Compendium", "Proofs, Medians & Bounds"),
        ("Part XII", "12: Zero-Cost Deployment & Hardware Playbook", "Colab, Kaggle & Local Setup")
    ]
    
    for idx, (p_num, m_title, m_sig) in enumerate(modules_meta, start=1):
        c0, c1, c2 = toc_table.cell(idx, 0), toc_table.cell(idx, 1), toc_table.cell(idx, 2)
        c0.text = p_num
        c1.text = m_title
        c2.text = m_sig
        for c in (c0, c1, c2):
            set_cell_margins(c, 70, 70, 100, 100)
            if idx % 2 == 1:
                set_cell_background(c, TABLE_ALT_HEX)
            for p in c.paragraphs:
                for r in p.runs:
                    r.font.name = "Calibri"
                    r.font.size = Pt(9.0)
                    r.font.color.rgb = DARK_CHARCOAL
        c0.paragraphs[0].runs[0].font.bold = True
        c0.paragraphs[0].runs[0].font.color.rgb = STEEL_BLUE

    doc.add_page_break()

    # Process each of the 12 markdown documents
    doc_files = [
        "01_Guide_Presentation_and_Defense_Dossier.md",
        "02_Comprehensive_Literature_Review_and_Gap_Analysis.md",
        "03_System_Architecture_and_Mathematical_Specification.md",
        "04_90_Day_Step_by_Step_Implementation_Handbook.md",
        "05_Clinical_Oncology_and_Medical_Imaging_Foundations.md",
        "06_Adversarial_Threat_Modeling_and_Attack_Mathematics.md",
        "07_Blockchain_Gas_Economics_and_Storage_Architecture.md",
        "08_Zero_to_Hero_Foundational_Learning_Curriculum.md",
        "09_End_to_End_Deployed_Product_Architecture.md",
        "10_Self_Healing_Backtracking_and_Quarantine_Protocol.md",
        "11_Unified_Mathematical_Compendium.md",
        "12_Zero_Cost_Deployment_and_Hardware_Playbook.md"
    ]
    
    for idx, f_name in enumerate(doc_files, start=1):
        f_path = os.path.join(DOCS_DIR, f_name)
        if not os.path.exists(f_path):
            print(f"Warning: {f_name} not found, skipping...")
            continue
            
        print(f"Rendering Part {idx}/12: {f_name}...")
        
        # Section Header Banner
        p_part = doc.add_paragraph()
        p_part.paragraph_format.space_before = Pt(18)
        p_part.paragraph_format.space_after = Pt(2)
        r_part = p_part.add_run(f"PART {idx} OF XII — RESEARCH MODULE SPECIFICATION")
        r_part.font.name = "Calibri"
        r_part.font.size = Pt(10)
        r_part.font.bold = True
        r_part.font.color.rgb = STEEL_BLUE
        
        render_markdown_file_to_docx(f_path, doc)
        
        # Insert page break between major parts
        if idx < len(doc_files):
            doc.add_page_break()

    print(f"Saving unified master document to: {OUTPUT_PATH}...")
    doc.save(OUTPUT_PATH)
    print("Master M.Tech Thesis Dossier DOCX created successfully!")

if __name__ == "__main__":
    build_master_thesis_document()
