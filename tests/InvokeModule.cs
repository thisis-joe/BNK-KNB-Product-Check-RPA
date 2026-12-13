#nullable enable
using System.Activities;
using System.Activities.XamlIntegration;

namespace Disclosure;

// Each call site caches only its compiled definition. Arguments belong to the current run.
public sealed class InvokeModule : CodeActivity
{
    public required string Module { get; set; }
    public InArgument<WorkflowSettings>? Settings { get; set; }
    public InArgument<EvidenceTable>? Evidence { get; set; }
    public InArgument<ReviewTable>? Reviews { get; set; }
    private Activity? definition;

    protected override void Execute(CodeActivityContext context)
    {
        definition ??= ActivityXamlServices.Load(Path.Combine("workflows", Module + ".xaml"),
            new ActivityXamlServicesSettings { CompileExpressions = true });
        var inputs = new Dictionary<string, object>();
        if (Settings?.Expression != null) inputs.Add(nameof(Settings), Settings.Get(context));
        if (Evidence?.Expression != null) inputs.Add(nameof(Evidence), Evidence.Get(context));
        if (Reviews?.Expression != null) inputs.Add(nameof(Reviews), Reviews.Get(context));
        WorkflowInvoker.Invoke(definition, inputs);
    }
}
