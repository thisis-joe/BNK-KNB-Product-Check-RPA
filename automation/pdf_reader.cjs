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

async function read(file, kind, directory) {
  const library = await PDFiumLibrary.init()
  const pdf = await library.loadDocument(fs.readFileSync(file))
  let worker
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
    return { total, pages, ocr }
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
