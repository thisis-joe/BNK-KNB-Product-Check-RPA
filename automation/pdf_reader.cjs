// Read one attachment per process. The caller bounds execution and owns the scratch directory.
const fs = require('node:fs')
const path = require('node:path')
const { PDFiumLibrary } = require('@hyzyla/pdfium')
const { PNG } = require('pngjs')

async function recognizer(directory) {
  // Both models are shipped in the lockfile. Never fetch models or use a system OCR cache.
  for (const code of ['kor', 'eng']) {
    const filename = code + '.traineddata.gz'
    const model = require('@tesseract.js-data/' + code)
    fs.symlinkSync(path.resolve(model.langPath, '../4.0.0_best_int', filename), path.join(directory, filename))
  }
  const { createWorker } = require('tesseract.js')
  return createWorker('kor+eng', 1, { langPath: directory, cacheMethod: 'none' })
}

// A folded leaflet has three independent columns. Reading across a fold puts
// unrelated figures on the same line. Split only when both gutters are clear.
function panels(bitmap) {
  const { width, height, data } = bitmap
  const cuts = [Math.round(width / 3), Math.round(2 * width / 3)]
  for (const cut of cuts) {
    let dark = 0
    for (let y = 0; y < height; y++) {
      if (data[4 * (y * width + cut) + 1] < 135) dark++
    }
    if (dark > height * 0.03) return [bitmap]
  }
  return [0, ...cuts].map((left, i) => {
    const panel = new PNG({ width: (cuts[i] || width) - left, height })
    PNG.bitblt(bitmap, panel, left, 0, panel.width, height, 0, 0)
    return panel
  })
}

// Read the upper part of the right-hand cover separately from the body. A
// Korean model can interpret a Latin initial as a loose consonant or quote.
// Re-read only those pixels in English, without supplying a product name.
async function coverLines(bitmap, worker, directory) {
  const left = Math.round(bitmap.width * 2 / 3)
  const cover = new PNG({ width: bitmap.width - left, height: Math.round(bitmap.height * 0.4) })
  PNG.bitblt(bitmap, cover, left, 0, cover.width, cover.height, 0, 0)
  const result = await worker.recognize(PNG.sync.write(cover), {}, { blocks: true })
  const lines = (result.data.blocks || []).flatMap(b => b.paragraphs.flatMap(p => p.lines))
  let english
  try {
    const titles = []
    for (const line of lines) {
      const symbols = line.words.flatMap(word => word.symbols)
      const text = line.text.trim()
      const token = text.match(/(?:[ㄱ-ㅎ]{1,4}|[《〈]-)(?=[가-힣])/u)
      if (!token || symbols.map(s => s.text).join('') !== text.replace(/\s/g, '')) {
        titles.push(text)
        continue
      }
      const start = text.slice(0, token.index).replace(/\s/g, '').length
      const boxes = symbols.slice(start, start + token[0].length).map(s => s.bbox)
      const x = Math.max(0, Math.min(...boxes.map(b => b.x0)) - 5)
      const y = Math.max(0, Math.min(...boxes.map(b => b.y0)) - 5)
      const right = Math.min(cover.width, Math.max(...boxes.map(b => b.x1)) + 5)
      const bottom = Math.min(cover.height, Math.max(...boxes.map(b => b.y1)) + 5)
      const crop = new PNG({ width: right - x, height: bottom - y })
      PNG.bitblt(cover, crop, x, y, crop.width, crop.height, 0, 0)
      if (!english) {
        english = await require('tesseract.js').createWorker('eng', 1, { langPath: directory, cacheMethod: 'none' })
        await english.setParameters({ tessedit_pageseg_mode: '7' })
      }
      const { data } = await english.recognize(PNG.sync.write(crop))
      const letters = data.text.trim()
      const reliable = data.confidence >= 75 && /^[A-Z]{1,4}-?$/.test(letters) &&
        letters.length === token[0].length && letters.endsWith('-') === token[0].endsWith('-')
      titles.push(reliable ? text.replace(token[0], letters) : text)
    }
    return titles
  } finally {
    if (english) await english.terminate()
  }
}

async function read(file, kind, directory) {
  const library = await PDFiumLibrary.init()
  const pdf = await library.loadDocument(fs.readFileSync(file))
  let worker, front
  try {
    const total = pdf.getPageCount()
    const deposit = kind !== 'public'
    if (!total || (deposit && total > 60)) throw new Error('Invalid page count')
    const pages = [], ocr = []
    for (let index = 0; index < Math.min(total, 60); index++) {
      const page = pdf.getPage(index)
      try {
        const text = page.getText().replace(/\r\n?/g, '\n').trim()
        const scan = deposit ? kind === 'description' || !text : index < 12 && text.replace(/\s/g, '').length < 24
        let recognized = ''
        if (scan || deposit) {
          const { originalWidth, originalHeight } = page.getOriginalSize()
          const ratio = originalWidth / originalHeight
          const leaflet = !deposit && total === 2 && ratio > 1.35 && ratio < 1.5
          const scale = (leaflet ? 2550 : 1900) / Math.max(originalWidth, originalHeight)
          const { data, width, height } = await page.render({ scale })
          const bitmap = { width, height, data: Buffer.from(data) }
          if (deposit) {
            const jpeg = require('jpeg-js').encode(bitmap, 86)
            fs.writeFileSync(path.join(directory, (index + 1) + '.jpg'), jpeg.data)
          }
          if (scan) {
            if (leaflet && index === 0) front = bitmap
            worker ??= await recognizer(directory)
            const parts = []
            for (const part of leaflet ? panels(bitmap) : [bitmap]) {
              const image = PNG.sync.write(part, { deflateLevel: 1 })
              const result = await worker.recognize(image)
              parts.push(result.data.text.trim())
            }
            recognized = parts.join('\n').trim()
          }
        }
        if (deposit) {
          pages.push(text)
          ocr.push(recognized)
        } else {
          pages.push((recognized || text).slice(0, 20000))
          if (recognized) ocr.push(index + 1)
        }
      } finally {
        page.close()
      }
    }
    const doc = { total, pages, ocr }
    // A failed second pass must not discard successfully read body pages.
    if (front) {
      try {
        doc.cover = await coverLines(front, worker, directory)
      } catch {
        doc.cover = []
      }
    }
    return doc
  } finally {
    if (worker) await worker.terminate()
    pdf.destroy()
    library.destroy()
  }
}

read(...process.argv.slice(2)).then(doc => process.stdout.write(JSON.stringify(doc))).catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
