#!/usr/bin/python3
"""Stand in for the browser/network step only in offline worker tests."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

assert sys.argv[1] == "automation/capture.cjs"
folder = Path(sys.argv[2])
product = "0000211861"
home = Path('data/home.html').read_bytes()
(folder/(product+'.html')).write_bytes(home)
(folder/'210855.pdf').write_bytes(Path('data/product.pdf').read_bytes())
subprocess.run(['/usr/bin/swift','-e', '''
import PDFKit
var frame = CGRect(x:0,y:0,width:595,height:842)
let ctx = CGContext(URL(fileURLWithPath:CommandLine.arguments.last!) as CFURL,mediaBox:&frame,nil)!
ctx.beginPDFPage(nil)
NSGraphicsContext.current = NSGraphicsContext(cgContext:ctx,flipped:false)
("경남은행 다시 ON 정기예금 특약" as NSString).draw(at:CGPoint(x:40,y:500),withAttributes:[.font:NSFont.systemFont(ofSize:14)])
ctx.endPDFPage()
ctx.closePDF()
''', str(folder/'210857.pdf')],check=True)
png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
(folder/'mock.png').write_bytes(png)
files = dict(description='210855',terms='210857')
row = dict(id=product,files=files,htmlHash=hashlib.sha256(home).hexdigest(),top='',rates='',history='',
           shots={name:'mock.png' for name in ('top','rates','info','history','links')})
docs = {serial:dict(type=kind,sha256=hashlib.sha256((folder/(serial+'.pdf')).read_bytes()).hexdigest())
        for kind,serial in files.items()}
(folder/'capture.json').write_text(json.dumps(dict(primary=product,products=[row],documents=docs,errors=[])))
