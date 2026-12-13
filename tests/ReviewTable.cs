#nullable enable
using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace Disclosure;

public record ReviewRow(string Item, string Pdf, string Ocr, string State, string Rule,
    string Excerpt, bool NeedsReview)
{
    public string Note { get; set; } = "";
}

public record ModelReply(string Status, string Text);

public class ReviewTable
{
    public List<ReviewRow> Rows { get; } = new();
    private readonly List<object> requests = new();
    private Dictionary<string, ModelReply> replies = new();
    public int RequestCount => requests.Count;

    public void Request(ReviewRow row) =>
        requests.Add(new { item = row.Item.Normalize(), rule = row.Rule, excerpt = row.Excerpt });

    public ModelReply? Reply(string item) => replies.GetValueOrDefault(item.Normalize());

    public void Run(WorkflowSettings settings)
    {
        using var process = Process.Start(new ProcessStartInfo("/usr/bin/swift", "RAG.swift") {
            RedirectStandardInput = true, RedirectStandardOutput = true, UseShellExecute = false
        })!;
        try
        {
            var output = process.StandardOutput.ReadToEndAsync();
            var input = process.StandardInput.BaseStream;
            input.WriteAsync(JsonSerializer.SerializeToUtf8Bytes(requests)).AsTask()
                .WaitAsync(TimeSpan.FromSeconds(settings.ModelInputSeconds)).GetAwaiter().GetResult();
            input.Close();
            if (!process.WaitForExit(settings.ModelResponseSeconds * 1000)) throw new TimeoutException("RAG 응답 시간 초과");
            if (process.ExitCode != 0) throw new IOException($"RAG 종료 코드 {process.ExitCode}");
            replies = JsonSerializer.Deserialize<Dictionary<string, ModelReply>>(output.GetAwaiter().GetResult(),
                new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase })
                ?? throw new JsonException("RAG 응답 누락");
        }
        finally
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
                process.WaitForExit();
            }
        }
    }
}
