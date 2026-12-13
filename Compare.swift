import PDFKit

// This parser targets the visible product detail, excluding the bank's script data.
let html = try String(contentsOfFile: "data/home.html", encoding: .utf8)
guard let start = html.range(of: "<h2 class=\"lead\">경남은행 다시 ON 정기예금</h2>"),
      let end = html[start.upperBound...].range(of: "약관 및 상품설명서"),
      let first = PDFDocument(url: URL(fileURLWithPath:"data/product.pdf"))?.page(at:0)?.string,
      first.contains("다시 ON") else { throw CocoaError(.fileReadCorruptFile) }
let web = String(html[start.upperBound..<end.lowerBound])
    .replacingOccurrences(of: "(?s)<!--.*?-->|<[^>]*>|&nbsp;", with: "", options: .regularExpression)
    .filter { !$0.isWhitespace }
let pdf = first.filter { !$0.isWhitespace }

func find(_ source: String, _ pattern: String) -> [String] {
    let regex = try! NSRegularExpression(pattern: pattern)
    guard let hit = regex.firstMatch(in: source, range: NSRange(source.startIndex..., in: source)) else {
        return Array(repeating: "", count: regex.numberOfCaptureGroups + 1)
    }
    return (0..<hit.numberOfRanges).map { (source as NSString).substring(with: hit.range(at:$0)) }
}

let date = find(web, #"금리조회일자:(\d{4}-\d\d-\d\d)\(세전,%\)"#)[1]
let edition = find(pdf, #"상품설명서\((\d{4}\.\d\d\.\d\d)\)"#)[1]
let term = find(web, #"가입기간(\d+)개월가입방법"#)
let duration = find(pdf, #"가입기간(\d+)개월가입채널"#)
let amount = #"가입금액(?:최소|최저)([\d,]+(?:백만|만|억)?원)이상,?최대([\d,]+(?:백만|만|억)?원)이하"#
let limits = find(web, amount), bounds = find(pdf, amount)
func won(_ text: String) -> String {
    for (suffix, scale) in [("억원",100000000),("백만원",1000000),("만원",10000),("원",1)] where text.hasSuffix(suffix) {
        if let n = Int(text.dropLast(suffix.count).replacingOccurrences(of:",",with:"")), n <= Int.max / scale {
            return "\(n * scale)원"
        }
    }
    return ""
}
let summary = find(web, #"기본(\d+(?:\.\d+)?)%\(세전,(\d+)개월\)"#)
let maximum = find(web, #"\(세전,(\d+)개월\)연최고(\d+(?:\.\d+)?)%"#)
let table = find(web, #"약정금리\[만기지급식\](\d+)개월(\d+(?:\.\d+)?)%"#)
let base = find(pdf, #"기본이율\(연%,세전\)(\d+)개월연(\d+(?:\.\d+)?)%"#)
let top = find(pdf, #"최고이율최고연(\d+(?:\.\d+)?)%\((\d+)개월기준,우대이율모두포함\)\(연%,세전\)"#)
let bonus = find(web, #"거래감사특별금리(\d+(?:\.\d+)?)%■중도해지시우대이율은제공되지않습니다"#)
let extra = find(pdf, #"거래감사특별금리」로가입고객전원에게(\d+(?:\.\d+)?)%를제공합니다\.※이예금을중도해지하는경우우대이율은제공하지않습니다"#)

var rows = [[String:String]]()
func compare(_ name: String, _ a: String, _ b: String, _ left: String, _ right: String,
             months: [String] = [], note: String = "") {
    let rate = !months.isEmpty
    let equal = rate ? Decimal(string:a) == Decimal(string:b) : a == b
    var status = equal ? "일치" : "불일치"
    var reason = note
    if a.isEmpty || b.isEmpty {
        status = "미확인"
        reason = "값 또는 조건 추출 실패"
    } else if rate {
        let scope = months + [term[1],duration[1]]
        if scope.contains("") || Set(scope).count != 1 {
            status = "미확인"
            reason = "가입기간 또는 금리 적용기간 확인 필요"
        } else {
            status = equal ? "표시값 동일" : "표시값 차이"
            reason = "\(term[1])개월 · \(note) · 적용일 확인 필요"
        }
    }
    func display(_ s:String) -> String { s.isEmpty ? "—" : s + (rate ? "%" : name == "가입기간" ? "개월" : "") }
    rows.append(["name":name,"web":display(a),"pdf":display(b),"state":status,"reason":reason,
                 "left":left,"right":right,"date":date,"edition":edition])
    print("\(name) · \(status) · \(display(a)) / \(display(b))")
}
compare("가입기간",term[1],duration[1],term[0],duration[0],note:"개월")
compare("최소 가입금액",won(limits[1]),won(bounds[1]),limits[0],bounds[0],note:"이상")
compare("최대 가입금액",won(limits[2]),won(bounds[2]),limits[0],bounds[0],note:"이하")
compare("기본금리 · 상단",summary[1],base[2],summary[0],base[0],months:[summary[2],base[1]],note:"세전 · 신규일 고시 기준")
compare("약정금리 · 표",date.isEmpty ? "" : table[2],base[2],table[0],base[0],months:[table[1],base[1]],note:"만기지급식과 기본이율 참고 대조")
compare("최고금리",maximum[2],top[1],maximum[0],top[0],months:[maximum[1],top[2]],note:"세전 · PDF 우대 모두 포함")
compare("우대금리",bonus[1],extra[1],bonus[0],extra[0],months:[term[1]],note:"거래감사 · 중도해지 제외")
try JSONEncoder().encode(rows).write(to:URL(fileURLWithPath:"comparison.json"),options:.atomic)
let columns = ["name","web","pdf","state","reason","left","right","date","edition"]
let csv = rows.map { row in
    columns.map { "\"" + row[$0]!.replacingOccurrences(of:"\"",with:"\"\"") + "\"" }.joined(separator:",")
}
try ("\u{feff}항목,홈페이지,설명서,판정,조건,홈페이지 발췌,설명서 1쪽 발췌,금리표 조회일,설명서 작성일\n" +
     csv.joined(separator:"\n")).write(toFile:"comparison.csv",atomically:true,encoding:.utf8)
