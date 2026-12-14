import PDFKit
import Vision

// One process per attachment isolates malformed PDFs and permits a per-file timeout.
guard let doc = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])),
      !doc.isLocked, doc.pageCount > 0 else { exit(2) }
var pages = [String]()
var ocr = [Int]()
for i in 0..<min(doc.pageCount, 60) {
    autoreleasepool {
        guard let page = doc.page(at: i) else { pages.append(""); return }
        var text = page.string ?? ""
        if text.filter({ !$0.isWhitespace }).count < 24, i < 12,
           let bitmap = page.thumbnail(of: CGSize(width: 1200, height: 1700), for: .mediaBox)
            .cgImage(forProposedRect: nil, context: nil, hints: nil) {
            let request = VNRecognizeTextRequest()
            request.recognitionLanguages = ["ko-KR", "en-US"]
            request.usesLanguageCorrection = false
            try? VNImageRequestHandler(cgImage: bitmap).perform([request])
            let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first }
                .filter { $0.confidence >= 0.6 }.map { $0.string }
            if !lines.isEmpty { text = lines.joined(separator: "\n"); ocr.append(i+1) }
        }
        pages.append(String(text.prefix(20000)))
    }
}
let result: [String:Any] = ["pages":pages,"total":doc.pageCount,"ocr":ocr]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))
