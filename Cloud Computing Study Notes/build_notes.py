from pathlib import Path
import html
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak, Flowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
    Table, TableStyle,
)

HERE = Path(__file__).resolve().parent
OUT = HERE / 'Cloud Computing Detailed Study Notes.pdf'
SRC = HERE / 'notes.md'

pdfmetrics.registerFont(TTFont('ArialStudy', r'C:\Windows\Fonts\arial.ttf'))
pdfmetrics.registerFont(TTFont('ArialStudyBold', r'C:\Windows\Fonts\arialbd.ttf'))
pdfmetrics.registerFontFamily('ArialStudy', normal='ArialStudy', bold='ArialStudyBold', italic='ArialStudy', boldItalic='ArialStudyBold')

NAVY = colors.HexColor('#163A5A')
INK = colors.HexColor('#202B35')
LIGHT = colors.HexColor('#EAF2F7')
PALE = colors.HexColor('#F4F7F9')
LINE = colors.HexColor('#9BB1C0')
GRAY = colors.HexColor('#56636C')

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='StudyTitle', fontName='ArialStudyBold', fontSize=22, leading=26, textColor=colors.black, spaceAfter=8))
styles.add(ParagraphStyle(name='StudySubtitle', fontName='ArialStudy', fontSize=12, leading=16, textColor=GRAY, spaceAfter=17))
styles.add(ParagraphStyle(name='UnitTitle', fontName='ArialStudyBold', fontSize=17, leading=22, textColor=colors.black, spaceBefore=1, spaceAfter=12, keepWithNext=True))
styles.add(ParagraphStyle(name='SectionTitle', fontName='ArialStudyBold', fontSize=12.6, leading=16, textColor=colors.black, spaceBefore=11, spaceAfter=6, keepWithNext=True))
styles.add(ParagraphStyle(name='StudyBody', fontName='ArialStudy', fontSize=10.3, leading=14.4, textColor=INK, spaceAfter=7, allowWidows=0, allowOrphans=0))
styles.add(ParagraphStyle(name='StudyBullet', parent=styles['StudyBody'], leftIndent=15, firstLineIndent=-10, spaceAfter=4))
styles.add(ParagraphStyle(name='StudyLead', parent=styles['StudyBody'], keepWithNext=True))
styles.add(ParagraphStyle(name='FigureCaption', fontName='ArialStudyBold', fontSize=9.1, leading=12, textColor=NAVY, spaceBefore=5, spaceAfter=5, keepWithNext=True))
styles.add(ParagraphStyle(name='Reference', fontName='ArialStudy', fontSize=9.4, leading=14, textColor=INK, spaceAfter=6, wordWrap='CJK'))


DIAGRAMS = {
 'cloudflow': ('Cloud computing request and resource flow', [
    ['Users and applications'], ['Network, portal, or API'], ['Cloud service and resource management'], ['Compute pool', 'Storage pool', 'Network pool']], 'flow'),
 'servicestack': ('Illustrative cloud reference stack', [
    ['SaaS - complete applications'], ['PaaS - application runtime and tools'], ['IaaS - compute, storage, networking'], ['Resource abstraction and control'], ['Physical servers, storage and networks']], 'flow'),
 'hypervisor': ('Type 1 and type 2 hypervisors', [
    ['Type 1 guest VMs', 'Type 2 guest VMs'], ['Hypervisor', 'Hosted hypervisor'], ['Physical hardware', 'Host operating system'], ['', 'Physical hardware']], 'lanes'),
 'taxonomy': ('Virtualization taxonomy by resource or use', [
    ['Virtualization'], ['Server / hardware', 'OS containers', 'Storage', 'Network'], ['Desktop', 'Application', 'Data']], 'category'),
 'nist': ('NIST cloud reference architecture actors', [], 'actors'),
 'responsibility': ('Typical management responsibilities by service model', [], 'responsibility'),
 'deployment': ('Four cloud deployment models', [
    ['Public: available to the public', 'Private: one organization'], ['Community: shared concerns', 'Hybrid: connected cloud environments']], 'category'),
 'xaas': ('General service consumption flow', [
    ['User or business application'], ['API, portal, or connector'], ['Managed cloud service'], ['Provider resources and operations']], 'flow'),
 'capacity': ('Capacity planning cycle', [
    ['Describe demand and targets'], ['Measure baseline and test'], ['Find bottlenecks and forecast'], ['Size capacity and choose scaling'], ['Monitor, review and adjust']], 'flow'),
 'aneka': ('Aneka architecture and service layers', [
    ['Distributed applications and Aneka SDK'], ['Application / execution services'], ['Foundation services'], ['Fabric services'], ['Platform Abstraction Layer (PAL)'], ['Physical or virtual machines and OS']], 'flow'),
 'anekaflow': ('Aneka application execution', [
    ['Client submits work using the SDK'], ['Scheduling and management services'], ['Worker A executes', 'Worker B executes', 'Worker C executes'], ['Status and results returned to client']], 'flow'),
 'anekadeploy': ('Aneka deployment choices', [
    ['Private resources', 'Public-cloud instances'], ['Hybrid: private resources connected to cloud workers']], 'flow'),
 'crm': ('Customer relationship management flow', [
    ['Customer or prospect'], ['Marketing and leads', 'Sales and opportunities', 'Service and support'], ['Shared customer information and reports']], 'flow'),
 'erp': ('Enterprise resource planning modules', [
    ['Business transaction or order'], ['Sales', 'Inventory', 'Procurement', 'Finance'], ['Shared enterprise data and business rules']], 'flow'),
 'ec2s3': ('EC2 application using S3 object storage', [
    ['User or client application'], ['Application running on EC2'], ['EBS block volume', 'S3 bucket with objects']], 'flow'),
 'gae': ('App Engine application hierarchy and request flow', [
    ['Incoming request and routing'], ['App Engine application and service'], ['Deployed service version'], ['Application instances'], ['Managed database', 'Object storage', 'Other APIs']], 'flow'),
 'azure': ('Azure resource management hierarchy', [
    ['Management group'], ['Subscription'], ['Resource group'], ['VM / web app', 'Storage account', 'Virtual network']], 'flow'),
 'health': ('Example healthcare cloud workflow', [
    ['Clinic or authorized device'], ['Protected data transfer and identity'], ['Cloud application and records'], ['Authorized clinician review and audit']], 'flow'),
 'geo': ('Example geoscience cloud workflow', [
    ['Satellite, field and sensor data'], ['Ingest, clean and store'], ['Parallel analysis or simulation'], ['Maps, models and interpretation']], 'flow'),
 'biology': ('Example biology and genomics workflow', [
    ['Sample and sequence data'], ['Quality control and preparation'], ['Parallel analysis and variant identification'], ['Annotation, interpretation and storage']], 'flow'),
}


class Diagram(Flowable):
    def __init__(self, rows, mode='flow', width=464):
        Flowable.__init__(self)
        self.rows = rows
        self.mode = mode
        self.width = width
        self.boxh = 32
        self.gap = 14 if mode in ('flow', 'lanes') else 9
        self.height = len(rows)*self.boxh + max(0, len(rows)-1)*self.gap + 8

    def draw(self):
        c = self.canv
        gapx = 8
        cols = 2 if self.mode == 'lanes' else None
        positions = []
        for ri, row in enumerate(self.rows):
            n = cols or len(row)
            boxw = (self.width - gapx*(n-1)) / n
            y = self.height - 4 - self.boxh - ri*(self.boxh+self.gap)
            pos = []
            for ci, label in enumerate(row):
                x = ci*(boxw+gapx)
                pos.append((x, y, boxw, self.boxh))
                if not label:
                    continue
                c.setStrokeColor(LINE)
                c.setFillColor(LIGHT if ri == 0 else PALE)
                c.setLineWidth(0.8)
                c.roundRect(x, y, boxw, self.boxh, 3, stroke=1, fill=1)
                font = 'ArialStudyBold' if ri == 0 else 'ArialStudy'
                fs = 9.0 if n <= 2 else 8.5
                lines = simpleSplit(label, font, fs, boxw-12)
                if len(lines)>3:
                    raise ValueError('Diagram label too long: '+label)
                leading = 10
                totalh = len(lines)*leading
                first_baseline = y+(self.boxh+totalh)/2 - leading + 1
                c.setFillColor(INK)
                c.setFont(font, fs)
                for k, line in enumerate(lines):
                    c.drawCentredString(x+boxw/2, first_baseline-k*leading, line)
            positions.append(pos)
        c.setStrokeColor(NAVY)
        c.setFillColor(NAVY)
        c.setLineWidth(0.8)
        def arrow(x, ytop, ybottom):
            c.line(x, ytop, x, ybottom+3)
            p = c.beginPath(); p.moveTo(x-2.6, ybottom+4); p.lineTo(x+2.6, ybottom+4); p.lineTo(x, ybottom); p.close()
            c.drawPath(p, stroke=0, fill=1)
        if self.mode == 'lanes':
            for ri in range(len(self.rows)-1):
                for ci in range(2):
                    if self.rows[ri][ci] and self.rows[ri+1][ci]:
                        x,y,w,h=positions[ri][ci]; nx,ny,nw,nh=positions[ri+1][ci]
                        arrow(x+w/2, y, ny+nh)
        elif self.mode == 'flow':
            for ri in range(len(self.rows)-1):
                upper=positions[ri]; lower=positions[ri+1]
                uy=upper[0][1]; ly=lower[0][1]+self.boxh; mid=(uy+ly)/2
                upxs=[x+w/2 for x,y,w,h in upper]; lowxs=[x+w/2 for x,y,w,h in lower]
                for x in upxs: c.line(x, uy, x, mid)
                if len(upxs)>1: c.line(min(upxs),mid,max(upxs),mid)
                if len(lowxs)>1: c.line(min(lowxs),mid,max(lowxs),mid)
                c.line(sum(upxs)/len(upxs),mid,sum(lowxs)/len(lowxs),mid)
                for x in lowxs: arrow(x, mid, ly)


class Actors(Flowable):
    def __init__(self):
        Flowable.__init__(self)
        self.width=464
        self.height=132

    def draw(self):
        c=self.canv
        def box(x,y,w,label):
            c.setFillColor(LIGHT); c.setStrokeColor(LINE); c.setLineWidth(.8)
            c.roundRect(x,y,w,28,3,stroke=1,fill=1)
            c.setFillColor(INK); c.setFont('ArialStudyBold',9)
            c.drawCentredString(x+w/2,y+10,label)
        def arrow(x1,y1,x2,y2):
            c.setStrokeColor(NAVY); c.setFillColor(NAVY); c.setLineWidth(.9)
            c.line(x1,y1,x2-4,y2)
            p=c.beginPath(); p.moveTo(x2-5,y2+2.5); p.lineTo(x2-5,y2-2.5); p.lineTo(x2,y2); p.close()
            c.drawPath(p,stroke=0,fill=1)
        box(0,52,128,'Consumer')
        box(168,52,128,'Carrier')
        box(336,52,128,'Provider')
        box(0,100,128,'Broker')
        box(336,4,128,'Auditor')
        arrow(128,66,168,66); arrow(296,66,336,66)
        c.setStrokeColor(NAVY); c.setDash(2,2)
        c.line(64,100,64,80)
        c.line(128,114,400,114); c.line(400,114,400,80)
        c.line(400,32,400,52)
        c.setDash()
        c.setFillColor(GRAY); c.setFont('ArialStudy',8)
        c.drawString(142,118,'optional intermediation')
        c.drawRightString(326,13,'independent assessment')


def responsibility_table():
    rows = [
      ['Component', 'IaaS', 'PaaS', 'SaaS'],
      ['Application', 'Customer', 'Customer', 'Provider'],
      ['Runtime and OS', 'Customer', 'Provider', 'Provider'],
      ['Servers and facility', 'Provider', 'Provider', 'Provider'],
      ['Data and access', 'Shared duties', 'Shared duties', 'Shared duties'],
    ]
    cell = ParagraphStyle(name='cell', fontName='ArialStudy', fontSize=8.8, leading=11, textColor=INK)
    head = ParagraphStyle(name='head', fontName='ArialStudyBold', fontSize=8.8, leading=11, textColor=colors.white)
    data = [[Paragraph(html.escape(x), head if ri == 0 else cell) for x in row] for ri,row in enumerate(rows)]
    t=Table(data, colWidths=[143,107,107,107], hAlign='LEFT')
    t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY), ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,PALE]),
      ('GRID',(0,0),(-1,-1),0.5,colors.HexColor('#D9D9D9')), ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
      ('TOPPADDING',(0,0),(-1,-1),6), ('BOTTOMPADDING',(0,0),(-1,-1),6), ('LEFTPADDING',(0,0),(-1,-1),8), ('RIGHTPADDING',(0,0),(-1,-1),8)]))
    return t


def inlines(text):
    s = html.escape(text, quote=False)
    return re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)


story=[]
first_title=True
unit_count=0
in_references=False
for line in SRC.read_text(encoding='utf-8').splitlines():
    line=line.strip()
    if not line:
        continue
    if line.startswith('# '):
        title=line[2:]
        if first_title:
            story.append(Paragraph(inlines(title),styles['StudyTitle']))
            first_title=False
        else:
            story.append(CondPageBreak(130))
            story.append(Spacer(1,10))
            story.append(Paragraph(inlines(title),styles['UnitTitle']))
            in_references = title == 'References'
            unit_count += 1
        continue
    if line.startswith('## '):
        story.append(Paragraph(inlines(line[3:]),styles['SectionTitle']))
        continue
    if line.startswith('[[diagram:'):
        key=line[len('[[diagram:'):-2]
        name, rows, mode = DIAGRAMS[key]
        fig = responsibility_table() if mode == 'responsibility' else (Actors() if mode == 'actors' else Diagram(rows, mode))
        elements = [Paragraph('Diagram: '+html.escape(name),styles['FigureCaption']),fig,Spacer(1,7)]
        if story and isinstance(story[-1],Paragraph) and story[-1].style.name == 'SectionTitle':
            elements.insert(0,story.pop())
        story.append(KeepTogether(elements))
        continue
    if line == 'Detailed answers and diagrams for Units 1 to 5':
        story.append(Paragraph(inlines(line),styles['StudySubtitle']))
        continue
    if in_references:
        match=re.search(r'(https?://\S+)$',line)
        if match:
            url=match.group(1)
            label=line[:match.start()].strip()
            story.append(Paragraph(inlines(label)+' <link href="'+html.escape(url,quote=True)+'" color="#163A5A">Open source</link>',styles['Reference']))
            continue
    bullet_match=re.match(r'^(?:- |([0-9]+)\. )(.*)$',line)
    if bullet_match:
        num=bullet_match.group(1)
        marker=(num+'. ') if num else '&#8226; '
        story.append(Paragraph(marker+inlines(bullet_match.group(2)),styles['StudyBullet']))
    else:
        is_lead = line.startswith('**') and line.endswith('**') and len(line)<100
        story.append(Paragraph(inlines(line),styles['StudyLead' if is_lead else 'StudyBody']))


def page_frame(canvas, doc):
    canvas.saveState()
    w,h=A4
    if doc.page > 1:
        canvas.setFont('ArialStudy',8)
        canvas.setFillColor(GRAY)
        canvas.drawString(20*mm,h-14*mm,'Cloud Computing Study Notes')
    canvas.setFont('ArialStudy',8)
    canvas.setFillColor(GRAY)
    canvas.drawRightString(w-20*mm,12*mm,str(doc.page))
    canvas.restoreState()


class StudyDoc(SimpleDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable,Paragraph) and flowable.style.name == 'UnitTitle':
            label=flowable.getPlainText()
            key='chapter_'+re.sub(r'[^a-zA-Z0-9]+','_',label)
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(label,key,level=0,closed=False)


doc=StudyDoc(str(OUT),pagesize=A4,rightMargin=20*mm,leftMargin=20*mm,topMargin=20*mm,bottomMargin=19*mm,
    title='Cloud Computing Detailed Study Notes',author='Study Notes')
doc.build(story,onFirstPage=page_frame,onLaterPages=page_frame)
print('Created:',OUT)
print('Source words:',len(SRC.read_text(encoding='utf-8').split()))
print('Diagram count:',len(DIAGRAMS))
