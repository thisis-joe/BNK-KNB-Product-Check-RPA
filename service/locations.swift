import PDFKit

// Read only the text layer of the exact PDF received from the archive.
// Record positions independently for every file, including comparison copies.
guard let pdf = PDFDocument(data: FileHandle.standardInput.readDataToEndOfFile()),
      !pdf.isLocked, (1...60).contains(pdf.pageCount) else { exit(1) }
struct Location: Encodable {
    let page: Int
    let y: Double
    let word: String
}
let phrases = [
    "가입대상", "가입기간", "계약기간", "최저가입금액", "최고한도", "가입금액", "계약금액",
    "기본이율", "기본금리", "약정이율", "약정금리", "이율적용", "적용이율", "적용금리",
    "우대이율", "우대금리", "거래감사특별금리", "최고이율", "최고금리", "이율에더하여",
    "이자지급방법", "이자지급방식", "중도해지이율", "만기후이율", "예금자보호법", "고객센터"
]
let expressions = try phrases.map { try NSRegularExpression(pattern: $0.map(String.init).joined(separator: #"\s*"#)) }
var positions = [String:Location]()
for index in 0..<pdf.pageCount {
    guard let page = pdf.page(at: index), let text = page.string else { continue }
    let box = page.bounds(for: .mediaBox)
    guard box.height > 0, page.rotation == 0 else { continue }
    for (word, regex) in zip(phrases, expressions) where positions[word] == nil {
        guard let match = regex.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)),
              let selection = page.selection(for: NSRange(location:match.range.location, length:1)) else { continue }
        let bounds = selection.bounds(for: page)
        let y = (box.maxY - bounds.midY) / box.height
        if !bounds.isEmpty && (0...1).contains(y) {
            positions[word] = Location(page: index+1, y: y, word: word)
        }
    }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(positions))
