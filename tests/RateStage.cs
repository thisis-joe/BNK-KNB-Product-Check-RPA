using System.Activities;
using System.Diagnostics;

namespace Disclosure;

// One bounded helper per XAML activity. The workflow owns ordering and the run directory.
public sealed class RateStage : CodeActivity
{
    public required string Stage { get; set; }
    [RequiredArgument] public InArgument<string> Folder { get; set; } = null!;

    protected override void Execute(CodeActivityContext context)
    {
        var (command, script, seconds) = Stage switch {
            "DepositCapture" => ("node", "deposits.cjs", 3600),
            "DepositDocuments" => ("/usr/bin/swift", "documents.swift", 2400),
            "DepositAudit" => ("/usr/bin/python3", "deposits.py", 120),
            "Capture" => ("node", "capture.cjs", 300),
            "Documents" => ("/usr/bin/swift", "documents.swift", 120),
            "Audit" => ("/usr/bin/python3", "audit.py", 30),
            _ => throw new InvalidDataException("알 수 없는 공시 대조 단계")
        };
        var folder = Folder.Get(context);
        Directory.CreateDirectory(folder);
        var start = new ProcessStartInfo(command) {
            UseShellExecute = false, ArgumentList = { Path.Combine("automation",script), folder }
        };
        using var process = Process.Start(start)!;
        if (!process.WaitForExit(seconds * 1000)) {
            process.Kill(entireProcessTree: true);
            process.WaitForExit();
            throw new IOException($"{DisplayName} 시간 초과");
        }
        if (process.ExitCode != 0) throw new IOException($"{DisplayName} 실패");
    }
}
