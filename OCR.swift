import PDFKit
import Vision

guard let pdf = PDFDocument(url: URL(fileURLWithPath: "data/product.pdf")),
      !pdf.isLocked, pdf.pageCount > 0 else { throw CocoaError(.fileReadCorruptFile) }

struct Page: Codable {
    let page: Int
    let text: String
    let ocr: String
}

let pages = try (0..<pdf.pageCount).map { index in
    try autoreleasepool { () throws -> Page in
        guard let page = pdf.page(at: index),
              let image = page.thumbnail(of: CGSize(width: 1700, height: 2400), for: .mediaBox)
                .cgImage(forProposedRect: nil, context: nil, hints: nil) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["ko-KR", "en-US"]
        request.usesLanguageCorrection = false
        try VNImageRequestHandler(cgImage: image).perform([request])
        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first }
            .filter { $0.confidence >= 0.6 }.map { $0.string }
        print("Vision OCR p.\(index+1) · \(lines.count)개 영역")
        return Page(page: index+1, text: page.string ?? "", ocr: lines.joined(separator: "\n"))
    }
}
try pages[0].text.write(toFile: "data/first-page.txt", atomically: true, encoding: .utf8)

try JSONEncoder().encode(pages).write(to: URL(fileURLWithPath: "data/pages.json"), options: .atomic)
