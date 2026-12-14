"""Offline regressions for scanned disclosures, retry isolation and deposit evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automation import disclosures, reader
from service import handoff


class PDFReader(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.file = self.folder/'123.pdf'

    def test_transient_timeout_or_missing_pages_get_one_fresh_attempt(self):
        success = dict(pages=['카드 안내장', '서비스'], total=2, ocr=[1, 2])
        for failure in (subprocess.TimeoutExpired('node', 45), b'broken',
                        b'{"total":2,"pages":["x"],"ocr":[1]}',
                        b'{"total":2,"pages":[" ",""],"ocr":[]}'):
            with self.subTest(failure=failure):
                def response(value):
                    return subprocess.CompletedProcess([], 0, stdout=value)
                first = failure if isinstance(failure, Exception) else response(failure)
                with patch.object(reader.subprocess, 'run', side_effect=[first, response(json.dumps(success))]) as call:
                    self.assertEqual(reader.read(self.file), success)
                    a, b = call.call_args_list
                    self.assertGreater(b.kwargs['timeout'], a.kwargs['timeout'])
                    self.assertEqual(a.args[0][:-1], b.args[0][:-1])
                    self.assertNotEqual(a.args[0][-1], b.args[0][-1])
                    self.assertEqual(list(self.folder.iterdir()), [])

    def test_unreadable_attachment_stays_failed(self):
        self.file.write_bytes(b'%PDF-corrupt')
        product = dict(name='테스트카드', group='카드', id='123')
        row = dict(product=product, source='url', web='서비스', errors=[], pdf=self.file.name,
                   candidate=None, document=('안내장','url'))
        with patch.object(disclosures.Sources, 'collect', return_value=[row]):
            (self.folder/'public').mkdir()
            self.file.rename(self.folder/'public'/self.file.name)
            result, = disclosures.inspect(self.folder, [product], [product], lambda *args: None)
        self.assertIn('PDF 본문 판독 실패', result['errors'])
        self.assertNotIn('mail', handoff.public_report(result, '2026-12-14')[0])

    def test_deposit_hash_checked_before_reading(self):
        self.file.write_bytes(b'changed')
        info = dict(type='description', sha256=hashlib.sha256(b'original').hexdigest())
        (self.folder/'capture.json').write_text(json.dumps(dict(documents={'123':info})))
        with patch.object(reader, 'read') as read:
            reader.deposits(self.folder)
            read.assert_not_called()
        self.assertEqual(json.loads((self.folder/'read.json').read_text()), dict(total=1, read=0, pages=0))

    @unittest.skipUnless(sys.platform == 'darwin', 'uses CoreGraphics to create a Korean scan fixture')
    def test_image_only_card(self):
        subprocess.run(['/usr/bin/swift','-e', '''
import AppKit
let frame = CGRect(x:0,y:0,width:900,height:400)
var box = frame
let pdf = CGContext(URL(fileURLWithPath:CommandLine.arguments.last!) as CFURL,mediaBox:&box,nil)!
for page in ["카드 서비스 안내", "카드 이용 실적"] {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:900,pixelsHigh:400,bitsPerSample:8,
        samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)
    NSColor.white.setFill()
    frame.fill()
    (page as NSString).draw(at:CGPoint(x:60,y:160),withAttributes:[.font:NSFont.systemFont(ofSize:72),
                                                                .foregroundColor:NSColor.black])
    pdf.beginPDFPage(nil)
    pdf.draw(bitmap.cgImage!,in:frame)
    pdf.endPDFPage()
}
pdf.closePDF()
''', str(self.file)], check=True, timeout=60)
        doc = reader.read(self.file)
        self.assertEqual(doc['ocr'], [1, 2])
        self.assertIn('서비스', disclosures.compact(doc['pages'][0]))
        self.assertIn('실적', disclosures.compact(doc['pages'][1]))
        self.assertEqual(doc, reader.read(self.file))
        deposit = reader.read(self.file, 'description')
        self.assertEqual(deposit['text'], ['', ''])
        self.assertEqual(deposit['ocr'], doc['pages'])
        self.assertEqual(deposit['pages'], ['123-1.jpg', '123-2.jpg'])
        for name in deposit['pages']:
            self.assertTrue((self.folder/name).read_bytes().startswith(b'\xff\xd8'))


if __name__ == '__main__':
    unittest.main()
