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
    File.Copy(Path.Combine(root, "OCR.swift"), "OCR.swift");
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
        Console.WriteLine($"PASS {run}회차 {expected.Length - 1}건");
    }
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
