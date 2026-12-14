import PDFKit

// Read only the text layer of the exact PDF received from the archive.
// Record positions independently for every file, including comparison copies.
guard let pdf = PDFDocument(data: FileHandle.standardInput.readDataToEndOfFile()),
      !pdf.isLocked, (1...60).contains(pdf.pageCount) else { exit(1) }
struct Span: Encodable {
    let page: Int
    let top: Double
    var bottom: Double
}
struct Location: Encodable {
    let page: Int
    let y: Double
    let word: String
    var clause: [Span]?
}
let phrases = [
    "가입대상", "가입기간", "계약기간", "최저가입금액", "최고한도", "가입금액", "계약금액",
    "기본이율", "기본금리", "약정이율", "약정금리", "이율적용", "적용이율", "적용금리",
    "우대이율", "우대금리", "거래감사특별금리", "최고이율", "최고금리", "이율에더하여",
    "이자지급방법", "이자지급방식", "중도해지이율", "만기후이율", "예금자보호법", "고객센터"
]
let expressions = try phrases.map { try NSRegularExpression(pattern: $0.map(String.init).joined(separator: #"\s*"#)) }
// Use the text layer to keep headings, paragraphs and page continuations together.
// A reference such as "제7조에서" within a sentence is not a new article.
let heading = try NSRegularExpression(pattern: #"^\s*제\s*\d+\s*조(?:의\s*\d+)?(?![의에를가이와는로도])"#)
let end = try NSRegularExpression(pattern: #"^\s*(?:[\(\[【<]?\s*부\s*칙|[\[【<]\s*별\s*[지표]|[-–]?\s*\d+\s*(?:/\s*\d+)?\s*[-–]?\s*$)"#)
var positions = [String:Location]()
var clauses = [[Span]]()
var article: Int?
var keys = [String:Int]()
for index in 0..<pdf.pageCount {
    guard let page = pdf.page(at: index), let text = page.string else { article = nil; continue }
    let box = page.bounds(for: .mediaBox)
    guard box.height > 0, page.rotation == 0 else { article = nil; continue }
    let full = NSRange(text.startIndex..., in: text)
    let lines = (text as NSString).components(separatedBy: "\n")
    var offset = 0
    var starts = [(Int,Int?)]()
    for line in lines {
        let count = (line as NSString).length
        defer { offset += count + 1 }
        let range = NSRange(location:0,length:count)
        if line.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty { continue }
        if end.firstMatch(in:line,range:range) != nil {
            if line.contains("부") || line.contains("별") { article = nil }
            continue
        }
        if heading.firstMatch(in:line,range:range) != nil {
            article = clauses.count
            clauses.append([])
        }
        starts.append((offset,article))
        guard let current = article,
              let selection = page.selection(for:NSRange(location:offset,length:count)) else { continue }
        let rect = selection.bounds(for:page)
        guard !rect.isEmpty else { continue }
        let top = max(0,(box.maxY-rect.maxY)/box.height)
        let bottom = min(1,(box.maxY-rect.minY)/box.height)
        if clauses[current].last?.page == index+1 {
            let last = clauses[current].count-1
            clauses[current][last].bottom = max(clauses[current][last].bottom,bottom)
        } else {
            clauses[current].append(Span(page:index+1,top:top,bottom:bottom))
        }
    }
    for (word, regex) in zip(phrases, expressions) where positions[word] == nil {
        guard let match = regex.firstMatch(in:text,range:full),
              let selection = page.selection(for:NSRange(location:match.range.location,length:1)) else { continue }
        let bounds = selection.bounds(for:page)
        let y = (box.maxY-bounds.midY)/box.height
        if !bounds.isEmpty && (0...1).contains(y) {
            positions[word] = Location(page:index+1,y:y,word:word)
            keys[word] = starts.last(where: { $0.0 <= match.range.location })?.1
        }
    }
}
for (word,key) in keys where !clauses[key].isEmpty {
    positions[word]?.clause = clauses[key]
}
FileHandle.standardOutput.write(try JSONEncoder().encode(positions))
