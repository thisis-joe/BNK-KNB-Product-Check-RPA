using System.Text.Json;
using System.Text.RegularExpressions;

namespace Disclosure;

public sealed class WorkflowSettings
{
    public int MaxAttempts { get; }
    public int RetryDelaySeconds { get; }
    public int DownloadSeconds { get; }
    public int OcrSeconds { get; }
    public int ModelInputSeconds { get; }
    public int ModelResponseSeconds { get; }
    public string PdfSha256 { get; }
    public string[] Sources { get; }

    public static WorkflowSettings Load()
    {
        try
        {
            using var document = JsonDocument.Parse(File.ReadAllBytes("data/workflow.json"));
            return new WorkflowSettings(document.RootElement);
        }
        catch (JsonException error)
        {
            throw new IOException("workflow.json 설정 형식 오류", error);
        }
    }

    private WorkflowSettings(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object) throw new IOException("workflow.json 객체 필요");
        var values = new Dictionary<string, JsonElement>();
        foreach (var item in root.EnumerateObject())
            if (!values.TryAdd(item.Name, item.Value)) throw new IOException($"중복 설정 · {item.Name}");

        int ReadSecondsOrCount(string name, int max)
        {
            if (!values.Remove(name, out var value) || value.ValueKind != JsonValueKind.Number ||
                !value.TryGetInt32(out var number) || number < 1 || number > max)
                throw new IOException($"설정 오류 · {name} (1~{max} 정수 필요)");
            return number;
        }

        MaxAttempts = ReadSecondsOrCount("maxAttempts", 5);
        RetryDelaySeconds = ReadSecondsOrCount("retryDelaySeconds", 30);
        DownloadSeconds = ReadSecondsOrCount("downloadSeconds", 300);
        OcrSeconds = ReadSecondsOrCount("ocrSeconds", 600);
        ModelInputSeconds = ReadSecondsOrCount("modelInputSeconds", 120);
        ModelResponseSeconds = ReadSecondsOrCount("modelResponseSeconds", 600);
        if (!values.Remove("pdfSha256", out var hash) || hash.ValueKind != JsonValueKind.String ||
            !Regex.IsMatch(hash.GetString()!, @"\A[0-9a-fA-F]{64}\z"))
            throw new IOException("설정 오류 · pdfSha256");
        PdfSha256 = hash.GetString()!.ToLowerInvariant();
        if (values.Count != 0) throw new IOException($"알 수 없는 설정 · {values.Keys.First()}");
        Sources = File.ReadAllLines("data/sources.txt");
    }

    public static bool IsWellFormedUrl(string url) =>
        Uri.IsWellFormedUriString(url, UriKind.Absolute) && !url.Contains('#');
}
