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

func compact(_ input: String) -> String {
    input.filter { !$0.isWhitespace }
}

// Search the two channels independently. Keep the shortest matching window.
func locate(_ source: KeyPath<Page, String>, terms: [String]) -> (Int, String) {
    var excerpt = ""
    var best = (page: 0, length: Int.max)
    for page in pages {
        let lines = page[keyPath: source].components(separatedBy: .newlines)
        for start in lines.indices {
            var text = ""
            for end in start..<min(start+24, lines.count) {
                text += compact(lines[end])
                guard let anchor = text.range(of: terms[0]) else { continue }
                // Ignore percentage headers and rates belonging to the preceding row.
                let tail = String(text[anchor.upperBound...])
                if terms.dropFirst().allSatisfy({ term in
                    term == "%" ? tail.range(of: "[0-9]%", options: .regularExpression) != nil
                                : text.contains(term)
                }) {
                    if text.count < best.length {
                        best = (page.page, text.count)
                        excerpt = lines[start...end].joined(separator: " ")
                    }
                    break
                }
            }
        }
    }
    return (best.page, excerpt)
}

let list = try String(contentsOfFile: "data/checklist.csv", encoding: .utf8)
    .split(whereSeparator: \.isNewline)
guard list.first == "항목,검색조건", list.count > 1 else { throw CocoaError(.fileReadCorruptFile) }
var evidence = [String: [String]]()
let result = try list.dropFirst().map { row -> String in
    let fields = row.components(separatedBy: ",")
    guard fields.count == 2, fields[0].first?.isLetter == true, evidence[fields[0]] == nil else {
        throw CocoaError(.fileReadCorruptFile)
    }
    let terms = fields[1].components(separatedBy: "|").map(compact)
    guard !terms.contains("") else { throw CocoaError(.fileReadCorruptFile) }
    let (nativePage, nativeText) = locate(\.text, terms: terms)
    let (scanPage, scanText) = locate(\.ocr, terms: terms)
    evidence[fields[0]] = [nativeText, scanText]
    return "\(fields[0]),\(nativePage),\(scanPage)"
}
try JSONEncoder().encode(evidence).write(to: URL(fileURLWithPath: "evidence.json"), options: .atomic)
try result.joined(separator: "\n").write(toFile: "ocr.csv", atomically: true, encoding: .utf8)
