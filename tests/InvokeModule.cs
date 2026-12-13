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
        if (Module == "RateEvidence") Invoke(context); // Its three nested activities report individually.
        else StageTrace.Measure(Module, () => Invoke(context), () => {
            if (Module != "Generate") return "";
            var reviews = Reviews!.Get(context);
            var ok = reviews.Rows.Count(r => reviews.Reply(r.Item)?.Status == "ok");
            return reviews.RequestCount == 0 ? "생성 대상 없음 · 모델 호출 생략"
                : $"생성 대상 {reviews.RequestCount}건 · 정상 응답 {ok}건";
        });
    }

    private void Invoke(CodeActivityContext context)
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
