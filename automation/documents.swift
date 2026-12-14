import PDFKit
import Vision

let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let batch = FileManager.default.fileExists(atPath: folder.appendingPathComponent("targets.json").path)
struct Capture: Decodable { let documents: [String: Attachment] }
struct Attachment: Decodable { let type: String }
struct Document: Codable { let text: [String]; let pages: [String]; let ocr: [String] }
let input = try JSONDecoder().decode(Capture.self, from: Data(contentsOf: folder.appendingPathComponent("capture.json")))
var outputs: [String: Document] = [:]

func recognize(_ bitmap: NSBitmapImageRep) throws -> String {
    guard let image = bitmap.cgImage else { return "" }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ko-KR", "en-US"]
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(cgImage: image).perform([request])
    return (request.results ?? []).compactMap { $0.topCandidates(1).first }
        .filter { $0.confidence >= 0.6 }.map { $0.string }.joined(separator: "\n")
}

func readDocument(_ serial: String) throws -> Document {
    let file = folder.appendingPathComponent(serial + ".pdf")
    guard !serial.isEmpty, serial.allSatisfy(\.isNumber), let pdf = PDFDocument(url: file),
          !pdf.isLocked, (1...60).contains(pdf.pageCount) else { throw CocoaError(.fileReadCorruptFile) }
    var pages = [String](), text = [String](), ocr = [String]()
    for index in 0..<pdf.pageCount {
        try autoreleasepool {
            guard let page = pdf.page(at: index),
                  let data = page.thumbnail(of: CGSize(width: 1300, height: 1840), for: .mediaBox).tiffRepresentation,
                  let bitmap = NSBitmapImageRep(data: data),
                  let image = bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.86])
            else { throw CocoaError(.fileReadCorruptFile) }
            let filename = "\(serial)-\(index+1).jpg"
            try image.write(to: folder.appendingPathComponent(filename), options: .atomic)
            pages.append(filename)
            let body = page.string ?? ""
            text.append(body)
            if batch && (input.documents[serial]?.type == "description" || body.isEmpty) {
                ocr.append((try? recognize(bitmap)) ?? "")
            } else { ocr.append("") }
        }
    }
    return Document(text:text, pages:pages, ocr:ocr)
}

for (index, serial) in input.documents.keys.sorted().enumerated() {
    if batch {
        let step: [String:Any] = ["key":"DepositDocuments", "done":index, "total":input.documents.count, "step":"PDF 판독 및 OCR", "detail":"\(index+1) / \(input.documents.count)"]
        try JSONSerialization.data(withJSONObject:step).write(to: folder.appendingPathComponent("progress.json"), options:.atomic)
    }
    do {
        let document = try readDocument(serial)
        outputs[serial] = document
        print("PDF 원문 판독 · \(serial) · \(document.pages.count)쪽")
    } catch {
        if !batch { throw error }
        print("PDF 판독 실패 · \(serial)")
    }
}
try JSONEncoder().encode(outputs).write(to: folder.appendingPathComponent("documents.json"), options: .atomic)

if batch {
    let counts = ["total":input.documents.count, "read":outputs.count,
                  "pages":outputs.values.reduce(0) { $0 + $1.pages.count }]
    try JSONEncoder().encode(counts).write(to:folder.appendingPathComponent("read.json"),options:.atomic)
}
