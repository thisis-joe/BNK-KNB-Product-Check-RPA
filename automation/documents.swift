import PDFKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
struct Capture: Decodable { let documents: [String: Attachment] }
struct Attachment: Decodable { let type: String }
struct Document: Codable { let text: [String]; let pages: [String]; let ocr: [String] }
let input = try JSONDecoder().decode(Capture.self, from: Data(contentsOf: folder.appendingPathComponent("capture.json")))
var outputs: [String: Document] = [:]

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
            ocr.append("")
        }
    }
    return Document(text:text, pages:pages, ocr:ocr)
}

for serial in input.documents.keys.sorted() {
    let document = try readDocument(serial)
    outputs[serial] = document
    print("PDF 원문 판독 · \(serial) · \(document.pages.count)쪽")
}
try JSONEncoder().encode(outputs).write(to: folder.appendingPathComponent("documents.json"), options: .atomic)
