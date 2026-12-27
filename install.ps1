[CmdletBinding()]
param(
    [string]$PythonExe,
    [switch]$InstallSkill,
    [switch]$ShowMcpConfig
)

$ErrorActionPreference = 'Stop'
if ($InstallSkill) {
    $skillParent = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
    $target = [System.IO.Path]::GetFullPath((Join-Path $skillParent 'skills\solidwork-interface'))
    if ($target -ne $PSScriptRoot) {
        if (Test-Path -LiteralPath $target) {
            throw "技能目录已存在，请从已有目录运行 install.ps1，或备份并移开后再安装新版。目录为 $target"
        }
        $files = @('SKILL.md', 'README.md', 'install.ps1', 'requirements.txt',
                   'agents\openai.yaml', 'references\project-workflow.md')
        $files += Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'scripts') -File -Filter '*.py' |
            ForEach-Object { Join-Path 'scripts' $_.Name }
        foreach ($file in $files) {
            $source = Join-Path $PSScriptRoot $file
            if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "技能包缺少 $source" }
        }
        New-Item -ItemType Directory -Path $target -ErrorAction Stop | Out-Null
        foreach ($folder in @('agents', 'references', 'scripts')) {
            New-Item -ItemType Directory -Path (Join-Path $target $folder) | Out-Null
        }
        foreach ($file in $files) {
            Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $target $file)
        }
        Write-Host "已复制技能文件到 $target"
        & (Join-Path $target 'install.ps1') -PythonExe $PythonExe -ShowMcpConfig:$ShowMcpConfig
        exit $LASTEXITCODE
    }
}

$venvDir = Join-Path $PSScriptRoot '.venv'
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
$requirements = Join-Path $PSScriptRoot 'requirements.txt'
$server = Join-Path $PSScriptRoot 'scripts\sw_mcp_server.py'

function Test-CompatiblePython {
    param([string]$Executable, [string[]]$LauncherArgs = @())
    # 旧版 PowerShell 会把 py 找不到指定版本的诊断消息当作错误。
    $ErrorActionPreference = 'SilentlyContinue'
    $probe = 'import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32 else 1)'
    & $Executable @LauncherArgs -I -c $probe 2>$null
    return $LASTEXITCODE -eq 0
}

function Find-BasePython {
    if ($PythonExe) {
        $path = (Get-Item -LiteralPath $PythonExe -ErrorAction Stop).FullName
        if (-not (Test-CompatiblePython $path)) {
            throw '请用 -PythonExe 指定 64 位 Python 3.10 至 3.13 的 python.exe。'
        }
        return $path
    }
    $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($launcher) {
        foreach ($version in '-3.10', '-3.11', '-3.12', '-3.13') {
            if (Test-CompatiblePython $launcher.Source @($version)) {
                return $launcher.Source, $version
            }
        }
    }
    $candidates = Get-Command python.exe, python3.exe -All -CommandType Application -ErrorAction SilentlyContinue
    foreach ($candidate in $candidates) {
        if ($candidate.Source -like '*\Microsoft\WindowsApps\*') { continue }
        if (Test-CompatiblePython $candidate.Source) { return $candidate.Source }
    }
    throw '未找到兼容的 64 位 Python。请安装 Python 3.10 至 3.13，或用 -PythonExe 指定完整路径。'
}

if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    $command = @(Find-BasePython)
    $launcherArgs = @($command | Select-Object -Skip 1)
    & $command[0] @launcherArgs -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { throw '创建 .venv 失败，请检查 Python 安装和目录写入权限。' }
}
if (-not (Test-CompatiblePython $venvPython)) {
    throw '现有 .venv 的 Python 不兼容或已损坏。请将该目录移走后重新运行安装脚本。'
}
& $venvPython -X utf8 -m pip install -r $requirements
if ($LASTEXITCODE -ne 0) { throw '安装 Python 依赖失败，请检查上方 pip 输出。' }
& $venvPython -X utf8 $server --self-test
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host '依赖安装和环境自检已完成。'

if ($ShowMcpConfig) {
    $pythonPath = ConvertTo-Json -InputObject $venvPython -Compress
    $serverPath = ConvertTo-Json -InputObject $server -Compress
    @"
[mcp_servers.solidworks_local]
command = $pythonPath
args = ["-X", "utf8", $serverPath]
startup_timeout_sec = 30
tool_timeout_sec = 180
enabled = true
"@
}
