using System.Diagnostics;
using System.Text.Json;

namespace Disclosure;

// Only the web and scheduled runners supply a trace folder. Do not persist exception
// messages here: upstream errors can contain URLs, local paths and document text.
internal static class StageTrace
{
    public static void Measure(string key, Action work, Func<string> detail = null)
    {
        var folder = Environment.GetEnvironmentVariable("DISCLOSURE_TRACE");
        if (String.IsNullOrEmpty(folder)) { work(); return; }
        var start = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        var clock = Stopwatch.StartNew();
        void Write(string state, string note = "")
        {
            var line = JsonSerializer.Serialize(new {
                key, state, start, note,
                end = state == "running" ? (long?)null : DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                ms = clock.ElapsedMilliseconds
            });
            File.AppendAllText(Path.Combine(folder, "trace.jsonl"), line + "\n");
        }
        Write("running");
        try { work(); }
        catch (Exception ex)
        {
            Write("failed", ex.GetType().Name);
            throw;
        }
        Write("done", detail?.Invoke() ?? "");
    }
}
