"""Isolate PDF faults and use the same pinned text and OCR engines on every host."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

PROGRAM = Path(__file__).with_name('pdf_reader.cjs').resolve()


def read(file, kind='public'):
    # Scanned brochures take longer when several OCR processes share a host.
    for attempt, timeout in enumerate((240, 540), 1):
        try:
            with tempfile.TemporaryDirectory(dir=file.parent) as tmp:
                result = subprocess.run(['node', str(PROGRAM), str(file.resolve()), kind, tmp],
                                        capture_output=True, timeout=timeout, check=True)
                doc = json.loads(result.stdout)
                pages, ocr = doc['pages'], doc['ocr']
                if (not isinstance(doc['total'], int) or not isinstance(pages, list)
                        or not pages or not isinstance(ocr, list)
                        or not all(isinstance(page, str) for page in pages)
                        or len(pages) != min(doc['total'], 60)):
                    raise ValueError('incomplete PDF')
                if kind == 'public':
                    if not all(isinstance(i, int) and 1 <= i <= len(pages) for i in ocr):
                        raise ValueError('invalid OCR page number')
                    if not any(page.strip() for page in pages):
                        raise ValueError('empty PDF')
                    return doc
                if (len(ocr) != len(pages) or not all(isinstance(page, str) for page in ocr)
                        or not any(page.strip() for page in pages + ocr)):
                    raise ValueError('empty PDF')
                images = []
                for page in range(1, len(pages)+1):
                    name = f'{file.stem}-{page}.jpg'
                    (Path(tmp)/f'{page}.jpg').replace(file.parent/name)
                    images.append(name)
                return dict(text=pages, pages=images, ocr=ocr)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
            print('PDF 판독 오류', file.name, f'{attempt}차', type(exc).__name__, flush=True)
    return None


def write(file, data):
    temp = file.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False))
    temp.replace(file)


def deposits(folder):
    documents = json.loads((folder/'capture.json').read_bytes())['documents']

    def extract(serial):
        file = folder/(serial+'.pdf')
        source = documents[serial]
        if not serial.isdecimal() or not file.is_file():
            return None
        try:
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
        except OSError:
            return None
        if digest != source['sha256'] or source['type'] not in ('description', 'terms'):
            return None
        return read(file, source['type'])

    outputs = {}
    write(folder/'progress.json', dict(key='DepositDocuments', done=0, total=len(documents),
                                      step='PDF 판독 및 OCR', detail=f'0 / {len(documents)}'))
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {pool.submit(extract, serial): serial for serial in sorted(documents)}
        for done, job in enumerate(as_completed(jobs), 1):
            serial = jobs[job]
            doc = job.result()
            if doc:
                outputs[serial] = doc
            write(folder/'progress.json', dict(key='DepositDocuments', done=done, total=len(jobs),
                  step='PDF 판독 및 OCR', detail=f'{done} / {len(jobs)}'))
    write(folder/'documents.json', {key: outputs[key] for key in sorted(outputs)})
    write(folder/'read.json', dict(total=len(documents), read=len(outputs),
          pages=sum(len(doc['pages']) for doc in outputs.values())))


if __name__ == '__main__':
    deposits(Path(sys.argv[1]))
