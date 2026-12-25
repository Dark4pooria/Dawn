# Builds DawnSetup.exe from the Dawn folder that ..\build.ps1 makes.
# Uses only the compiler that comes with Windows (.NET Framework 4.8).
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = Split-Path $here
$app = Join-Path $root 'Dawn'
$net = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$work = Join-Path $env:TEMP 'dawn-setup-build'
if (-not (Test-Path "$app\Dawn.exe")) { throw 'Build the program first, with build.ps1 in the folder above.' }
$version = [regex]::Match((Get-Content "$root\engine\__init__.py" -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value

if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory "$work\app" | Out-Null
Copy-Item "$app\*" "$work\app" -Recurse
Copy-Item "$here\licences.txt" "$work\app"

function Build-Program($out, $title, $extra) {
    $details = Join-Path $work 'Details.cs'
    @"
using System.Reflection;
using System.Runtime.Versioning;
[assembly: AssemblyTitle("$title")]
[assembly: AssemblyProduct("Dawn")]
[assembly: AssemblyVersion("$version.0")]
[assembly: AssemblyFileVersion("$version.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.8")]
"@ | Set-Content $details -Encoding utf8
    $references = 'WPF\PresentationCore', 'WPF\PresentationFramework', 'WPF\WindowsBase', 'System.Xaml', 'System.IO.Compression' |
        ForEach-Object { "/reference:$net\$_.dll" }
    & "$net\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /warnaserror+ "/out:$out" "/win32icon:$root\icon.ico" `
        "/win32manifest:$here\app.manifest" "/resource:$here\SetupWindow.xaml,window.xaml" @extra @references `
        "$here\Program.cs" "$here\Files.cs" "$here\SetupWindow.cs" "$here\Sunrise.cs" $details
    if ($LASTEXITCODE) { throw "Compiling '$title' failed." }
}

Build-Program "$work\app\Uninstall.exe" 'Remove Dawn' @()
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory("$work\app", "$work\payload.zip", 'Optimal', $false)
Build-Program "$root\DawnSetup.exe" 'Dawn Setup' @("/resource:$work\payload.zip,payload.zip")
Remove-Item $work -Recurse -Force
"Built DawnSetup.exe ($([math]::Round((Get-Item "$root\DawnSetup.exe").Length / 1MB, 1)) MB, version $version)"
