param([string]$Name = '数据体工具')

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($env:GITHUB_REF_TYPE -eq 'tag') {
    $toolVersion = & '.\.venv\Scripts\python.exe' -c 'from databody import __version__; print(__version__)'
    if ($LASTEXITCODE -ne 0 -or "v$toolVersion" -ne $env:GITHUB_REF_NAME) {
        throw '应用版本与发布标签不一致'
    }
}
& '.\.venv\Scripts\python.exe' -m PyInstaller --noconfirm --clean --onefile --windowed --name $Name --add-data 'data/catalog.json;data' --add-data 'data/planner_rules.json;data' --add-data 'data/builds.json;data' --add-data 'frontend;frontend' --add-data 'databody/update_install.ps1;databody' launch.py
if ($LASTEXITCODE -ne 0) { throw '打包失败' }
Copy-Item -LiteralPath '.\README.md' -Destination '.\dist\使用说明.md' -Force
$browserLauncher = "@echo off`r`nchcp 65001 >nul`r`nstart `"`" `"%~dp0$Name.exe`" --browser`r`n"
[IO.File]::WriteAllText((Join-Path $PSScriptRoot 'dist/浏览器兼容模式.cmd'), $browserLauncher, [Text.UTF8Encoding]::new($false))
New-Item -ItemType Directory -Path '.\dist\docs\images' -Force | Out-Null
Copy-Item -LiteralPath '.\docs\images\build-planner.png' -Destination '.\dist\docs\images\build-planner.png' -Force
Copy-Item -LiteralPath '.\docs\images\custom-build.png' -Destination '.\dist\docs\images\custom-build.png' -Force
