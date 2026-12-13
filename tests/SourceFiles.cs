using System.Diagnostics;
using System.Security.Cryptography;

namespace Disclosure;

public sealed class SourceFiles : IDisposable
{
    private readonly string folder = Directory.CreateDirectory(
        Path.Combine("data", "download." + Guid.NewGuid().ToString("N"))).FullName;
    private string Home => Path.Combine(folder, "home");
    private string Pdf => Path.Combine(folder, "pdf");
    private string Backup => Path.Combine(folder, "previous");
    public int HttpStatus { get; private set; }
    public string Html => File.ReadAllText(Home);
    public string Digest
    {
        get
        {
            using var stream = File.OpenRead(Pdf);
            return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
        }
    }

    public int DownloadHttps(string url, bool pdf, int timeoutSeconds)
    {
        var start = new ProcessStartInfo("curl")
        {
            UseShellExecute = false,
            RedirectStandardOutput = true,
            ArgumentList = { "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                "--max-time", timeoutSeconds.ToString(System.Globalization.CultureInfo.InvariantCulture), "-o", pdf ? Pdf : Home, "-w", "%{http_code}", "--", url }
        };
        using var process = Process.Start(start)!;
        var status = process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        HttpStatus = int.TryParse(status, out var value) ? value : 0;
        return process.ExitCode;
    }

    public void Publish()
    {
        const string home = "data/home.html";
        if (File.Exists(home)) File.Replace(Home, home, Backup);
        else File.Move(Home, home);
        try
        {
            File.Move(Pdf, "data/product.pdf", overwrite: true);
        }
        catch
        {
            if (File.Exists(Backup)) File.Move(Backup, home, overwrite: true);
            else File.Delete(home);
            throw;
        }
        File.Delete(Backup);
    }

    public void Dispose()
    {
        File.Delete(Home);
        File.Delete(Pdf);
        // Keep the previous file if rollback itself failed.
        if (!File.Exists(Backup)) Directory.Delete(folder);
    }
}
