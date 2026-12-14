using System.Activities;
using System.Activities.XamlIntegration;

var root = Directory.GetCurrentDirectory();
var batch = args.SequenceEqual(new[] { "--deposits" });
Activity workflow = null!;
Disclosure.StageTrace.Measure("Load", () => workflow = ActivityXamlServices.Load(
    batch ? "workflows/Deposits.xaml" : "Main.xaml",
    new ActivityXamlServicesSettings { CompileExpressions = true }));
if (batch || args.SequenceEqual(new[] { "--run" }))
{
    WorkflowInvoker.Invoke(workflow);
    return;
}

Environment.SetEnvironmentVariable("DISCLOSURE_FIXTURE", "1");
Dictionary<string,string>[] Comparisons() =>
    System.Text.Json.JsonSerializer.Deserialize<Dictionary<string,string>[]>(File.ReadAllText("comparison.json"))!;
void Check(int index, string web, string pdf, string state)
{
    var row = Comparisons()[index];
    if (row["web"] != web || row["pdf"] != pdf || row["state"] != state)
        throw new Exception($"비교 실패 {row["name"]} {row["web"]} / {row["pdf"]} {row["state"]}");
}
var expected = File.ReadAllLines("tests/expected.csv");
var expectedEvidence = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, string[]>>(
    File.ReadAllText("tests/expected-evidence.json"))!;
NoticeChecks.Check(expectedEvidence);
var expectedConditions = File.ReadAllText("tests/expected-conditions.csv");
void CheckOutputFormat()
{
    var rows = Comparisons();
    var csv = File.ReadAllBytes("comparison.csv");
    if (!csv.AsSpan().StartsWith(System.Text.Encoding.UTF8.GetPreamble()) ||
        File.ReadAllText("comparison.csv") != expectedConditions.Replace("2026-12-13", rows[0]["date"]))
        throw new Exception("거래 조건 CSV 형식 또는 원문 변경");
    using var parser = new Microsoft.VisualBasic.FileIO.TextFieldParser("comparison.csv");
    parser.SetDelimiters(",");
    parser.ReadFields();
    string[] keys = { "name", "web", "pdf", "state", "reason", "left", "right", "date", "edition" };
    foreach (var row in rows)
        if (row.Count != keys.Length || !keys.Select(key => row[key]).SequenceEqual(parser.ReadFields()!))
            throw new Exception("거래 조건 JSON과 CSV 불일치");
    if (!parser.EndOfData) throw new Exception("거래 조건 CSV 초과 행");
}
void CheckRechecks(int conditions, int notices)
{
    var markdown = File.ReadAllText("review.md");
    if (!markdown.Contains($"[재검토 목록](recheck.csv) · 거래 조건 {conditions}건 · 필수 안내 {notices}건") ||
        !File.ReadAllBytes("recheck.csv").AsSpan().StartsWith(System.Text.Encoding.UTF8.GetPreamble()))
        throw new Exception("재검토 집계 또는 인코딩 오류");
    using var parser = new Microsoft.VisualBasic.FileIO.TextFieldParser("recheck.csv");
    parser.SetDelimiters(",");
    if (string.Join(",", parser.ReadFields()!) != "구분,항목,판정,근거,확인 사항")
        throw new Exception("재검토 열 오류");
    var rows = new List<string[]>();
    while (!parser.EndOfData) rows.Add(parser.ReadFields()!);
    var expectedItems = Comparisons().Where(r => r["state"] != "일치").Select(r => r["name"])
        .Concat(File.ReadAllLines("report.csv").Skip(1).Select(line => line.Split(','))
            .Where(fields => fields[3] is not ("양쪽 확인" or "일치")).Select(fields => fields[0]));
    if (rows.Count != conditions + notices || !rows.Select(r => r[1]).SequenceEqual(expectedItems) ||
        rows.Any(r => r.Length != 5 || r.Any(string.IsNullOrWhiteSpace)))
        throw new Exception("재검토 항목 또는 근거 오류");
}
var temp = Directory.CreateTempSubdirectory("creditflow-");
try
{
    Directory.SetCurrentDirectory(temp.FullName);
    Directory.CreateDirectory("data");
    Directory.CreateDirectory("workflows");
    foreach (var module in Directory.GetFiles(Path.Combine(root, "workflows"), "*.xaml"))
        File.Copy(module, Path.Combine("workflows", Path.GetFileName(module)));
    foreach (var file in new[] { "data/criteria.md", "data/workflow.json", "data/sources.txt", "data/home.html", "OCR.swift", "RAG.swift", "data/product.pdf", "data/checklist.csv" })
        File.Copy(Path.Combine(root, file), file);
    for (var run = 1; run <= 2; run++)
    {
        WorkflowInvoker.Invoke(workflow);
        if (!File.ReadAllLines("report.csv").SequenceEqual(expected))
            throw new Exception("기준 결과와 다릅니다. PDF 버전 및 OCR을 확인하세요.");
        var review = File.ReadAllText("review.md");
        CheckOutputFormat();
        CheckRechecks(4, 3);
        EvidenceSearch.CheckExcerpts(expectedEvidence);
        Check(0,"12개월","12개월","일치");
        Check(1,"1000000원","1000000원","일치");
        Check(2,"5000000000원","5000000000원","일치");
        Check(3,"2.00%","2.3%","표시값 차이");
        Check(4,"2.30%","2.3%","표시값 동일");
        Check(5,"3.45%","3.60%","표시값 차이");
        Check(6,"1.45%","1.30%","표시값 차이");
        if (Comparisons().Length != 7 || Comparisons().Any(r => r["date"] == "" ||
            r["edition"] != "2026.08.06" || r["left"] == "" || r["right"] == "") ||
            review.Split("실습 기준 · ").Length != 11 || review.Contains("기준 미확인") ||
            !review.Contains("가산 수준") || !review.Contains("표시값 차이"))
            throw new Exception("출처 또는 기준 검색 실패");
        if (!review.Contains("1.30%") || !review.Contains("경과일수/계약일수") ||
            !review.Contains("50%") || review.Split("생성 생략").Length != 4)
            throw new Exception("본문 근거 또는 생성 생략 오류");
        if (args.Contains("--require-generation") && review.Split("AI 초안 ·").Length != 8)
            throw new Exception("기기 내 모델 생성 확인 실패");
        Console.WriteLine($"PASS 원본 {run}회차 10개 항목 및 검색 근거");
    }

    var home = File.ReadAllText("data/home.html");
    File.WriteAllText("data/home.html", home.Replace("1백만원", "1,000,000원")
        .Replace("최대&nbsp;50억원", "최대&nbsp;40억원")
        .Replace(">12개월</p>", ">6개월</p>"));
    WorkflowInvoker.Invoke(workflow);
    CheckRechecks(6, 3);
    Check(0,"6개월","12개월","불일치");
    Check(1,"1000000원","1000000원","일치");
    Check(2,"4000000000원","5000000000원","불일치");
    if (Comparisons().Skip(3).Any(r => r["state"] != "미확인"))
        throw new Exception("기간이 다른 금리 대조");
    Console.WriteLine("PASS 기간·상한 불일치, 원 단위 환산, 금리 조건 미확인");
    File.WriteAllText("data/home.html", home.Replace("1백만원", "100만원")
        .Replace("최대&nbsp;50억원", "최대&nbsp;9223372036854775807억원")
        .Replace("금리조회일자", "조회일 미제공")
        .Replace("(세전, 12개월)", "(세전, 6개월)"));
    WorkflowInvoker.Invoke(workflow);
    Check(0,"12개월","12개월","일치");
    Check(1,"1000000원","1000000원","일치");
    Check(2,"—","5000000000원","미확인");
    Check(3,"2.00%","2.3%","미확인");
    Check(4,"—","2.3%","미확인");
    Check(5,"3.45%","3.60%","미확인");
    Check(6,"1.45%","1.30%","표시값 차이");
    var changed = Comparisons();
    if (changed[3]["reason"] != "가입기간 또는 금리 적용기간 확인 필요" ||
        changed[4]["reason"] != "값 또는 조건 추출 실패" || changed[4]["left"] == "" ||
        changed.Any(row => row["date"] != ""))
        throw new Exception("기간과 조회일 누락 사유 또는 발췌 오류");
    Console.WriteLine("PASS 만원 환산, 환산 범위 초과, 적용기간 불일치, 조회일 누락");

    File.WriteAllText("data/home.html", home.Replace(">3.45</span>", ">조회불가</span>"));
    File.Move("data/product.pdf", "original.pdf");
    var start = new System.Diagnostics.ProcessStartInfo("/usr/bin/swift");
    start.ArgumentList.Add(Path.Combine(root, "tests/omit.swift"));
    using var process = System.Diagnostics.Process.Start(start)!;
    process.WaitForExit();
    if (process.ExitCode != 0) throw new Exception("테스트 PDF 생성 실패");
    WorkflowInvoker.Invoke(workflow);
    Check(3,"2.00%","2.3%","표시값 차이");
    Check(5,"—","3.60%","미확인");
    CheckRechecks(4, 5);
    var result = File.ReadAllLines("report.csv");
    if (!result.Take(9).SequenceEqual(expected.Take(9)) || result.Length != 11 ||
        result[9] != "예금자보호,0,0,근거 미확인" || result[10] != "민원 연락처,0,0,근거 미확인" ||
        File.ReadAllText("review.md").Split("생성 생략").Length != 6)
        throw new Exception("누락 페이지 처리 실패");
    Console.WriteLine("PASS 최고금리 단독 누락, 3쪽 제외 시 두 항목 근거 미확인 및 생성 생략");
    EvidenceSearch.CheckBoundaries(workflow);
    RagDecisions.Check(workflow);
}
finally
{
    Directory.SetCurrentDirectory(root);
    temp.Delete(true);
}
