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

var expected = File.ReadAllLines("tests/expected.csv");
var temp = Directory.CreateTempSubdirectory("creditflow-");
try
{
    Directory.SetCurrentDirectory(temp.FullName);
    Directory.CreateDirectory("data");
    Directory.CreateDirectory("data/forms");
    foreach (var image in Directory.GetFiles(Path.Combine(root, "data/forms"), "*.png"))
        File.Copy(image, Path.Combine("data/forms", Path.GetFileName(image)));
    foreach (var file in new[] { "OCR.swift", "RAG.swift", "data/manual.md" })
        File.Copy(Path.Combine(root, file), file);
    const string apps = "data/applications.csv", docs = "data/receipts.csv";
    foreach (var file in new[] { apps, docs })
        File.Copy(Path.Combine(root, file), file);

    void CheckReport()
    {
        if (!File.ReadAllLines("report.csv").SequenceEqual(expected))
            throw new Exception("결과 불일치");
    }

    void ExpectFailure<T>() where T : Exception
    {
        try { WorkflowInvoker.Invoke(workflow); }
        catch (T) { CheckReport(); return; }
        throw new Exception("입력 오류를 감지하지 못했습니다.");
    }

    for (var run = 1; run <= 2; run++)
    {
        WorkflowInvoker.Invoke(workflow);
        CheckReport();
        var review = File.ReadAllText("review.md");
        for (var i = 1; i < expected.Length; i++)
        {
            var section = review.Split("## ")[i];
            if (!section.StartsWith(expected[i].Split(',')[0]) || !section.Contains($"**제{i}조 "))
                throw new Exception($"근거 검색 불일치 {i}");
            if (args.Contains("--require-generation") && !section.Contains("AI 초안 ·"))
                throw new Exception($"로컬 모델의 초안이 없습니다. {i}");
        }
        Console.WriteLine($"PASS {run}회차 {expected.Length - 1}건");
    }
    File.Delete("data/forms/A001.png");
    File.Copy("data/forms/A003.png", "data/forms/A002.png", true);
    File.WriteAllText("data/manual.md", "## 제1조 무관한 지침\n휴게실 사용 안내");
    WorkflowInvoker.Invoke(workflow);
    var changed = File.ReadAllLines("report.csv");
    var fallback = File.ReadAllText("review.md");
    if (changed[1] != "A001,담당자검토,신청서 없음" ||
        changed[2] != "A002,담당자검토,신청서 접수번호 불일치" ||
        fallback.Split("근거 미확인").Length != expected.Length || fallback.Contains("AI 초안"))
        throw new Exception("원본 또는 근거 누락 처리 오류");
    Console.WriteLine("PASS 이미지 누락, 잘못 연결된 신청서, 근거 부족 시 생성 생략");
    expected = changed;
    File.AppendAllText(apps, "A001,C101\n");
    ExpectFailure<InvalidDataException>();
    File.Copy(Path.Combine(root, apps), apps, true);
    File.AppendAllText(docs, "A008,C108,Y,?\n");
    ExpectFailure<InvalidDataException>();
    File.Delete(docs);
    ExpectFailure<FileNotFoundException>();
    Console.WriteLine("PASS 신청 중복, 잘못된 표시, 파일 누락 시 중단 및 이전 결과 보존");
}
finally
{
    Directory.SetCurrentDirectory(root);
    temp.Delete(true);
}
