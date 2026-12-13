using System.Activities;
using System.Activities.XamlIntegration;

var root = Directory.GetCurrentDirectory();
var workflow = ActivityXamlServices.Load("Main.xaml",
    new ActivityXamlServicesSettings { CompileExpressions = true });
if (args.SequenceEqual(new[] { "--run" }))
{
    WorkflowInvoker.Invoke(workflow);
    return;
}

Environment.SetEnvironmentVariable("DISCLOSURE_FIXTURE", "1");
var expected = File.ReadAllLines("tests/expected.csv");
var temp = Directory.CreateTempSubdirectory("creditflow-");
try
{
    Directory.SetCurrentDirectory(temp.FullName);
    Directory.CreateDirectory("data");
    foreach (var file in new[] { "data/criteria.md", "data/sources.txt", "data/home.html", "Compare.swift", "OCR.swift", "RAG.swift", "data/product.pdf", "data/checklist.csv" })
        File.Copy(Path.Combine(root, file), file);
    for (var run = 1; run <= 2; run++)
    {
        WorkflowInvoker.Invoke(workflow);
        if (!File.ReadAllLines("report.csv").SequenceEqual(expected))
            throw new Exception("기준 결과와 다릅니다. PDF 버전 및 OCR을 확인하세요.");
        var review = File.ReadAllText("review.md");
        if (!review.Contains("1.30%") || !review.Contains("경과일수/계약일수") ||
            !review.Contains("50%") || review.Split("생성 생략").Length != 3)
            throw new Exception("본문 근거 또는 생성 생략 오류");
        if (args.Contains("--require-generation") && review.Split("AI 초안 ·").Length != 9)
            throw new Exception("기기 내 모델 생성 확인 실패");
        Console.WriteLine($"PASS 원본 {run}회차 10개 항목 및 검색 근거");
    }

    File.Move("data/product.pdf", "original.pdf");
    var start = new System.Diagnostics.ProcessStartInfo("/usr/bin/swift");
    start.ArgumentList.Add(Path.Combine(root, "tests/omit.swift"));
    using var process = System.Diagnostics.Process.Start(start)!;
    process.WaitForExit();
    if (process.ExitCode != 0) throw new Exception("테스트 PDF 생성 실패");
    WorkflowInvoker.Invoke(workflow);
    var result = File.ReadAllLines("report.csv");
    if (!result.Take(9).SequenceEqual(expected.Take(9)) || result.Length != 11 ||
        result[9] != "예금자보호,0,0,근거 미확인" || result[10] != "민원 연락처,0,0,근거 미확인" ||
        File.ReadAllText("review.md").Split("생성 생략").Length != 5)
        throw new Exception("누락 페이지 처리 실패");
    Console.WriteLine("PASS 3쪽 제외 시 두 항목 근거 미확인 및 생성 생략");
}
finally
{
    Directory.SetCurrentDirectory(root);
    temp.Delete(true);
}
