# Use typed .NET event handlers. Windows PowerShell Register-ObjectEvent cannot
# subscribe to WinRT events. The probe exercises subscriptions without recording.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
try {
    $framework = [System.Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
    $kits = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Windows Kits\10\UnionMetadata'
    $meta = Get-ChildItem -Path "$kits\10.*\Windows.winmd" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
    if (-not $meta) { throw 'Windows speech metadata unavailable. Use Win + H in the input field.' }
    $refs = @("$framework\System.Runtime.dll", "$framework\System.Runtime.WindowsRuntime.dll",
              "$framework\System.Runtime.InteropServices.WindowsRuntime.dll", $meta, "System.dll", "System.Core.dll")
    $provider = New-Object Microsoft.CSharp.CSharpCodeProvider
    $params = New-Object System.CodeDom.Compiler.CompilerParameters
    $params.GenerateInMemory = $true
    $params.ReferencedAssemblies.AddRange([string[]]$refs)
    $code = @'
using System;
using System.Threading;
using Windows.Media.SpeechRecognition;
public static class QuickerSpeech {
    static void Emit(string kind, string value) {
        Console.WriteLine(kind + "|" + value.Replace("\r"," ").Replace("\n"," "));
        Console.Out.Flush();
    }
    public static void Run(bool probe) {
        using (var recognizer = new SpeechRecognizer())
        using (var completed = new ManualResetEvent(false)) {
            var session = recognizer.ContinuousRecognitionSession;
            var result = recognizer.CompileConstraintsAsync().AsTask().GetAwaiter().GetResult();
            if (result.Status != SpeechRecognitionResultStatus.Success)
                throw new Exception("Speech recognition unavailable: " + result.Status);
            recognizer.HypothesisGenerated += (sender, e) => Emit("partial",e.Hypothesis.Text);
            session.ResultGenerated += (sender,e) => {
                if (e.Result.Status == SpeechRecognitionResultStatus.Success)
                    Emit("phrase",e.Result.Text);
            };
            session.Completed += (sender,e) => {
                if (e.Status != SpeechRecognitionResultStatus.Success)
                    Emit("error",e.Status.ToString());
                completed.Set();
            };
            if (probe) {
                Emit("probe","Subscriptions ready");
                return;
            }
            session.StartAsync().AsTask().GetAwaiter().GetResult();
            Emit("ready","Listening");
            completed.WaitOne();
        }
    }
}
'@
    $compiled = $provider.CompileAssemblyFromSource($params, $code)
    if ($compiled.Errors.HasErrors) { throw ($compiled.Errors -join ' ') }
    [QuickerSpeech]::Run($env:QUICKER_SPEECH_PROBE -eq '1')
} catch {
    [Console]::WriteLine('error|' + $_.Exception.GetBaseException().Message)
    exit 1
}
