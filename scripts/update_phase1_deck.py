"""Create an updated copy of the supplied Phase 1 presentation."""
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path.home() / "Downloads/BlockMed-FL_Phase1_Final_College_Presentation.pptx"
OUTPUT = ROOT / "output/BlockMed_Phase1_Visual_Revamp.pptx"
CHARTS = ROOT / "artifacts/evaluation_charts"
W, H = 12192000, 6858000
EMU = 914400
NAVY, TEAL, INK, MUTED, BG, WHITE = "142C46", "087E83", "21364A", "526779", "F6F9FC", "FFFFFF"

def pos(x, y, w, h):
    return f'<a:xfrm><a:off x="{int(x*EMU)}" y="{int(y*EMU)}"/><a:ext cx="{int(w*EMU)}" cy="{int(h*EMU)}"/></a:xfrm>'

def rect(i, x, y, w, h, color):
    return f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Panel"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{pos(x,y,w,h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp>'

def label(i, x, y, w, h, txt, size=16, color=INK, bold=False):
    paragraphs = ''.join(f'<a:p><a:pPr/><a:r><a:rPr lang="en-US" sz="{int(size*100)}" b="{int(bold)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="Aptos"/></a:rPr><a:t>{escape(line)}</a:t></a:r><a:endParaRPr lang="en-US"/></a:p>' for line in txt.split('\n'))
    return f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Text"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>{pos(x,y,w,h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr wrap="square" lIns="0" rIns="0" tIns="0" bIns="0"/><a:lstStyle/>{paragraphs}</p:txBody></p:sp>'

def picture(i, rid, filename, x, y, w, h):
    with Image.open(CHARTS / filename) as im:
        ratio = min(w/im.width, h/im.height)
        nw, nh = im.width*ratio, im.height*ratio
    x, y = x+(w-nw)/2, y+(h-nh)/2
    return f'<p:pic><p:nvPicPr><p:cNvPr id="{i}" name="{filename}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>{pos(x,y,nw,nh)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'

def main():
    changes, media = {}, {}
    with ZipFile(SOURCE) as src:
        def slide(n, title, subtitle, blocks, pics=()):
            xmlpath = f'ppt/slides/slide{n}.xml'
            relpath = f'ppt/slides/_rels/slide{n}.xml.rels'
            xml, rel = src.read(xmlpath).decode(), src.read(relpath).decode()
            ids = [int(v) for v in re.findall(r'<p:cNvPr id="(\d+)"', xml)]
            i = max(ids)+1
            parts = [rect(i,0,0,13.333333,7.5,BG),rect(i+1,0,0,13.333333,.10,TEAL),
                     label(i+2,.55,.27,12,.3,"BLOCKMED-FL  /  PHASE 1 RESEARCH",11,TEAL,True),
                     label(i+3,.55,.66,12.2,.58,title,26,NAVY,True),
                     label(i+4,.55,1.28,12,.4,subtitle,13,MUTED),
                     label(i+5,.55,7.15,10,.22,"M.TECH PROJECT  •  RESEARCH ONLY",10,MUTED),
                     label(i+6,12.1,7.15,.6,.22,str(n),10,MUTED)]
            i += 10
            for x,y,w,h,heading,body in blocks:
                if h < 1:
                    parts.extend([rect(i,x,y,w,h,WHITE),label(i+1,x+.15,y+.15,w-.3,.4,body,15,TEAL,True)])
                    i += 2
                    continue
                parts.extend([rect(i,x,y,w,h,WHITE),label(i+1,x+.15,y+.13,w-.3,.4,heading,16,TEAL,True),
                              label(i+2,x+.15,y+.60,w-.3,h-.65,body,14,INK)])
                i += 3
            for filename,x,y,w,h in pics:
                rid = f'rId{100+i}'
                target = 'phase1_update_' + Path(filename).name
                media['ppt/media/'+target] = (CHARTS/filename).read_bytes()
                rel = rel.replace('</Relationships>',f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{target}"/></Relationships>')
                parts.append(picture(i,rid,filename,x,y,w,h))
                i += 1
            changes[xmlpath] = xml.replace('</p:spTree>',''.join(parts)+'</p:spTree>').encode()
            changes[relpath] = rel.encode()

        # Real public source examples, assembled as a visual overview.
        from PIL import ImageDraw
        import numpy as np
        preview_dir = ROOT / "output/phase1_assets"
        preview_dir.mkdir(parents=True, exist_ok=True)
        def montage(path, filename, labels):
            with np.load(ROOT / path, allow_pickle=False) as data:
                images = data["train_images"]
                targets = data["train_labels"].reshape(-1)
                canvas = Image.new("RGB", (960, 210), "#ffffff")
                draw = ImageDraw.Draw(canvas)
                for c, name in enumerate(labels):
                    idx = int(np.flatnonzero(targets == c)[0])
                    image = Image.fromarray(images[idx]).convert("RGB").resize((145, 145))
                    x = c * (960 // len(labels))
                    canvas.paste(image, (x + (960 // len(labels)-145)//2, 4))
                    draw.text((x+8, 170), name, fill="#142c46")
                canvas.save(preview_dir / filename)
        montage("data/public_benchmarks/pneumoniamnist/pneumoniamnist.npz", "pneumonia_examples.png", ["Normal", "Pneumonia"])
        montage("data/public/dermamnist.npz", "derma_examples.png", ["akiec","bcc","bkl","df","mel","nv","vasc"])
        slide(12,"15,871 public images across two datasets","Original source partitions  •  training, validation and testing have distinct roles",
              [(.55,1.85,6,1.45,"PneumoniaMNIST · 2 classes","Train 4,708  ·  Val 524  ·  Test 624  ·  Total 5,856"),
               (6.8,1.85,5.95,1.45,"DermaMNIST · 7 classes","Train 7,007  ·  Val 1,003  ·  Test 2,005  ·  Total 10,015"),
               (.55,6.25,12.2,.75,"","11,715 training  ·  1,527 validation  ·  2,629 test  |  Counts before deduplication")],
              [(str(preview_dir / "pneumonia_examples.png"),.55,3.5,5.95,2.7),
               (str(preview_dir / "derma_examples.png"),6.8,3.5,5.95,2.7)])
        slide(13,"PneumoniaMNIST: higher-resolution benchmark","Saved public benchmark results  •  research use only",
              [(.55,1.95,5.1,1.65,"28×28 baseline","Accuracy 85.51%  ·  F1 89.16%\nAUROC 0.9226  ·  n = 621"),
               (.55,3.8,5.1,2.55,"224×224 EfficientNet-B0","Accuracy 93.11%  ·  Macro F1 92.36%\nBalanced accuracy 90.98%\nPneumonia recall 99.49%  ·  n = 624")],
              [("pneumonia_224_effb0_cm.png",5.9,1.85,6.85,4.9)])
        slide(14,"DermaMNIST: improved class balance","Saved public benchmark results  •  different resolutions and model architectures",
              [(.55,1.9,4.1,1.75,"28×28 baseline","Accuracy 73.02%\nMacro F1 0.3773"),
               (.55,3.8,4.1,2.85,"224×224 EfficientNet-B0","Accuracy 83.59%  ·  Macro F1 0.7715\nBalanced accuracy 82.06%\nDF F1 0.66  ·  VASC 0.91  ·  MEL 0.81")],
              [("comparison_28_vs_224.png",4.9,1.8,7.8,2.35),("derma_224_prf_grouped.png",4.9,4.2,7.8,2.65)])
        slide(19,"Phase 1 status and evidence limitations","Local research prototype  •  external hospital pilot and clinical validation pending",
              [(.55,1.85,6,2.05,"Image models","28×28 baselines and 224×224 EfficientNet-B0\nPneumonia accuracy 93.11%\nDerma accuracy 83.59%  ·  macro F1 0.7715"),
               (6.8,1.85,5.95,2.05,"Hospital workflows","Rich hospital profiles and user designations\nRequests & Approvals Queue\nTrained Data & Charts"),
               (.55,4.1,6,2.55,"Lifecycle and audit","One-time audit outbox and DPAPI hospital-private vault\nDrift-aware validation-gated recovery\nLocal four-process federation and EVM audit prototype"),
               (6.8,4.1,5.95,2.55,"Evidence boundaries","Synthetic recovery benchmark and local process tests\nExternal deployment and independent clinical evaluation remain pending.")])
        slide(20,"Validation-gated checkpoint recovery","Implemented and benchmarked on synthetic round metrics",
              [(.55,1.9,5.1,1.45,"False rollback","0.0%  ·  0 / 15 benign non-IID rounds"),
               (.55,3.55,5.1,1.45,"Attack rollback","100%  ·  2 / 2 each for sign-flip and Gaussian noise"),
               (.55,5.2,5.1,1.45,"Retained F1","Mean F1 retained 0.8416  ·  3 / 3 unit tests")],
              [("drift_gated_recovery_chart.png",5.9,1.85,6.85,4.9)])
        slide(21,"What Phase 1 establishes","Research prototype with documented evidence and open questions",
              [(.55,1.9,6,2.1,"Image benchmarks","Two upgraded 224×224 EfficientNet-B0 models\nPneumoniaMNIST and DermaMNIST"),
               (6.8,1.9,5.95,2.1,"Recovery evidence","Drift-gated checkpoint recovery on synthetic rounds\n30 / 30 isolated recovery trials and 5 / 5 local runtime trials"),
               (.55,4.25,12.2,2.3,"Next research stage","Independent external testing, hospital pilots and real multi-site federated learning remain open. Local EVM registry records synthetic checkpoint references.")])
        # Add a dedicated closing slide using the existing slide layout.
        closing = src.read("ppt/slides/slide21.xml").decode()
        closing = closing[:closing.index("</p:spTree>")] + ''.join([
            rect(900,0,0,13.333333,7.5,NAVY), rect(901,.8,1.45,.12,3.6,TEAL),
            label(902,1.2,1.5,10,.4,"BLOCKMED-FL   /   M.TECH PHASE 1",15,"6DD9D0",True),
            label(903,1.2,2.15,10,1.1,"Thank you",48,WHITE,True),
            label(904,1.2,3.5,10,.6,"Questions & discussion",24,"B7DDE1"),
            label(905,1.2,5.2,10,.5,"Rajashri B. Khadke",18,WHITE,True),
            label(906,1.2,5.8,10,.5,"Guide: Prof. Nilesh Chaudhari",16,"B7DDE1"),
            label(907,1.2,7.05,10,.25,"RESEARCH PROTOTYPE  •  CLINICAL VALIDATION PENDING",10,"B7DDE1")
        ]) + "</p:spTree>" + closing.split("</p:spTree>",1)[1]
        changes["ppt/slides/slide24.xml"] = closing.encode()
        changes["ppt/slides/_rels/slide24.xml.rels"] = src.read("ppt/slides/_rels/slide21.xml.rels")
        pres = src.read("ppt/presentation.xml").decode()
        rels = src.read("ppt/_rels/presentation.xml.rels").decode()
        rid = max(map(int,re.findall(r'Id="rId(\d+)"',rels))) + 1
        sid = max(map(int,re.findall(r'<p:sldId id="(\d+)"',pres))) + 1
        changes["ppt/presentation.xml"] = pres.replace("</p:sldIdLst>",f'<p:sldId id="{sid}" r:id="rId{rid}"/></p:sldIdLst>').encode()
        changes["ppt/_rels/presentation.xml.rels"] = rels.replace("</Relationships>",f'<Relationship Id="rId{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide24.xml"/></Relationships>').encode()
        types = src.read("[Content_Types].xml").decode()
        changes["[Content_Types].xml"] = types.replace("</Types>",'<Override PartName="/ppt/slides/slide24.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/></Types>').encode()
        OUTPUT.parent.mkdir(exist_ok=True)
        with ZipFile(OUTPUT,'w',ZIP_DEFLATED) as out:
            for entry in src.infolist():
                out.writestr(entry, changes.get(entry.filename,src.read(entry.filename)))
            for name in ("ppt/slides/slide24.xml","ppt/slides/_rels/slide24.xml.rels"):
                out.writestr(name,changes[name])
            for name, data in media.items():
                out.writestr(name,data)
    print(OUTPUT)

if __name__ == '__main__':
    main()
