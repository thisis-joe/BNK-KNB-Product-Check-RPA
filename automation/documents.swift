import PDFKit

// Read the actual body of each distinct attachment and render it for offline inspection.
let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
struct Capture: Decodable { let documents: [String: Attachment] }
struct Attachment: Decodable { let type: String }
struct Document: Encodable { let text: [String]; let pages: [String] }
let input = try JSONDecoder().decode(Capture.self, from: Data(contentsOf: folder.appendingPathComponent("capture.json")))
var outputs: [String: Document] = [:]
for serial in input.documents.keys.sorted() {
    let file = folder.appendingPathComponent(serial + ".pdf")
    guard serial.allSatisfy(\.isNumber), let pdf = PDFDocument(url: file),
          !pdf.isLocked, (1...60).contains(pdf.pageCount) else { throw CocoaError(.fileReadCorruptFile) }
    var pages = [String](), text = [String]()
    for index in 0..<pdf.pageCount {
        try autoreleasepool {
            guard let page = pdf.page(at: index),
                  let data = page.thumbnail(of: CGSize(width: 1300, height: 1840), for: .mediaBox).tiffRepresentation,
                  let image = NSBitmapImageRep(data: data)?.representation(using: .jpeg, properties: [.compressionFactor: 0.86])
            else { throw CocoaError(.fileReadCorruptFile) }
            let filename = "\(serial)-\(index+1).jpg"
            try image.write(to: folder.appendingPathComponent(filename), options: .atomic)
            pages.append(filename)
            text.append(page.string ?? "")
        }
    }
    outputs[serial] = Document(text: text, pages: pages)
    print("PDF 원문 판독 · \(serial) · \(pdf.pageCount)쪽")
}
try JSONEncoder().encode(outputs).write(to: folder.appendingPathComponent("documents.json"), options: .atomic)
