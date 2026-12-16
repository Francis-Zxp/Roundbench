# Roundbench（AI 会商台）· 安装（只需运行一次；换电脑或移动了文件夹后，重新运行即可）
# 运行方法：在 PowerShell 里执行  pwsh -File "这个文件的完整路径"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
function Say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c }
function Ok($t) { Write-Host "  √ $t" -ForegroundColor Green }
function Warn($t) { Write-Host "  ! $t" -ForegroundColor Yellow }
function Ask($t) { return ((Read-Host $t) -match '^[Yy]') }

function Get-CouncilSkillDirectory($client) {
  $dir = if ($client -eq 'claude') { $env:CLAUDE_CONFIG_DIR } else { $env:CODEX_HOME }
  if (-not $dir) { $dir = Join-Path $env:USERPROFILE ".$client" }
  return Join-Path $dir 'skills\ai-council'
}

Say 'Roundbench 安装 / Install Roundbench / 라운드벤치 설치' 'Cyan'
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PyCmd) { Warn '找不到 python。请先安装 Python 3.9 以上（安装时勾选"加入 PATH"），再运行本脚本。'; Read-Host '按回车关闭'; exit 1 }
$Py = $PyCmd.Source
& $Py -X utf8 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"
if ($LASTEXITCODE -ne 0) { Warn '需要可用的 Python 3.9+ / Install Python 3.9+ and add it to PATH / Python 3.9 이상이 필요합니다.'; Read-Host '按回车关闭 / Press Enter'; exit 1 }
$Root = & $Py -X utf8 -c "import os,sys; print(os.path.realpath(sys.argv[1]))" $PSScriptRoot
if ($LASTEXITCODE -ne 0 -or -not $Root) { throw '安装目录无法解析 / Cannot resolve install directory / 설치 경로를 확인할 수 없습니다' }
$Srv = Join-Path $Root 'mcp_server.py'
Say "位置：$Root"
$hasClaude = [bool](Get-Command claude -ErrorAction SilentlyContinue)
$hasCodex = [bool](Get-Command codex -ErrorAction SilentlyContinue)
Say "Python：$Py"
Say ("Claude 命令行：" + $(if ($hasClaude) { '有' } else { '没有' }) + "　Codex 命令行：" + $(if ($hasCodex) { '有' } else { '没有' }))
Say 'Antigravity 可选 / Optional: install Antigravity and sign in to use Gemini. 未安装时仍可使用 Claude 与 Codex。'
Say ''
Say '将要做的事：' 'White'
Say "  1. Claude 技能 / Skill / 스킬 · $(Get-CouncilSkillDirectory 'claude')"
Say "  2. Codex 技能 / Skill / 스킬 · $(Get-CouncilSkillDirectory 'codex')"
Say '  3. 在 Claude Code 注册 MCP 服务 ai-council（用户级，所有项目都能用）'
Say '  4. 在 Codex 注册 MCP 服务 ai-council（Codex 桌面端和命令行共用）'
Say '  5. （可选，会再问你）让 Claude 桌面端的聊天窗口也能调用'
Say '  6. （可选，会再问你）把 council 命令加入 PATH'
Say '  7. 检查 Claude 命令行有没有登录订阅账号'
Say '备份保存在当前用户的本地数据目录。 / Backups use your local app data. / 백업은 현재 사용자의 로컬 데이터 폴더에 저장됩니다.' 'DarkGray'
if (-not (Ask '继续吗？输入 Y 回车')) { Say '已取消。'; exit }

function New-InstallBackupDirectory {
  $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
  $security = [Security.AccessControl.DirectorySecurity]::new()
  $security.SetOwner($sid)
  $security.SetAccessRuleProtection($true, $false)
  $security.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
    $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
  $base = Join-Path $env:LOCALAPPDATA 'AI-Council-Backups'
  $run = Join-Path $base ((Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N'))
  foreach ($path in $base, $run) {
    $dir = [IO.DirectoryInfo]::new($path)
    if (-not $dir.Exists) {
      if ($PSVersionTable.PSEdition -eq 'Core') { [IO.FileSystemAclExtensions]::Create($dir, $security) }
      else { $dir.Create($security) }
    }
    $acl = Get-Acl -LiteralPath $path
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    if (([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint) -or
        $acl.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid -or -not $acl.AreAccessRulesProtected -or
        $rules.Count -ne 1 -or $rules[0].IdentityReference -ne $sid -or $rules[0].AccessControlType -ne 'Allow' -or
        $rules[0].FileSystemRights -ne 'FullControl' -or $rules[0].InheritanceFlags -ne 'ContainerInherit,ObjectInherit' -or
        $rules[0].PropagationFlags -ne 'None') {
      throw "备份目录权限不安全 / Unsafe backup permissions / 백업 폴더 권한을 확인하세요 ($path)"
    }
  }
  return $run
}
function Test-CodexTomlParser {
  @'
from importlib import import_module
for name in ('tomllib', 'tomli', 'pip._vendor.tomli', 'pip._vendor.toml'):
    try:
        if import_module(name).loads('value = 1')['value'] == 1:
            break
    except ImportError:
        pass
else:
    raise SystemExit(1)
'@ | & $Py -X utf8 -
  if ($LASTEXITCODE -ne 0) {
    throw 'Codex 配置需要 TOML 解析器 / Codex configuration needs a TOML parser / Codex 설정에 TOML 파서가 필요합니다'
  }
}
if ($hasCodex) { Test-CodexTomlParser }
$Bak = New-InstallBackupDirectory
Say "备份 / Backups / 백업 · $Bak" 'DarkGray'
function Backup($path, $name) {
  if (Test-Path -LiteralPath $path) {
    $source = [IO.File]::OpenRead($path)
    try {
      $backup = [IO.File]::Open((Join-Path $Bak $name), 'CreateNew', 'Write', 'None')
      try { $source.CopyTo($backup) } finally { $backup.Dispose() }
    } finally { $source.Dispose() }
  }
}
function Restore-PublishedFile($dst, $previous, $held, $expected) {
  if (-not [IO.File]::Exists($dst) -or (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash -ne $expected) { return }
  # Claim the actual file. A client can save again between the hash and the rename.
  [IO.File]::Move($dst, $held)
  try {
    if ((Get-FileHash -LiteralPath $held -Algorithm SHA256).Hash -ne $expected) {
      [IO.File]::Move($held, $dst)
    } else {
      if ([IO.File]::Exists($previous)) { [IO.File]::Move($previous, $dst) }
      [IO.File]::Delete($held)
    }
  } catch {
    if ([IO.File]::Exists($held) -and -not [IO.File]::Exists($dst)) { [IO.File]::Move($held, $dst) }
    throw
  }
}
function Get-SecurityKey($path) {
  # ReplaceFile can add the auto-inherited flag, so compare owner and rules, not the SDDL text.
  $acl = Get-Acl -LiteralPath $path
  $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]) | ForEach-Object {
    '{0}|{1}|{2}|{3}|{4}|{5}' -f $_.IdentityReference.Value, [int]$_.FileSystemRights, $_.AccessControlType,
      $_.IsInherited, [int]$_.InheritanceFlags, [int]$_.PropagationFlags
  } | Sort-Object)
  return $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value + ';' + $acl.AreAccessRulesProtected + ';' + ($rules -join ';')
}
function New-McpStageDirectory($path) {
  # Create on the destination volume with the already verified private backup DACL.
  $security = Get-Acl -LiteralPath $Bak
  $dir = [IO.DirectoryInfo]::new($path)
  if ($PSVersionTable.PSEdition -eq 'Core') { [IO.FileSystemAclExtensions]::Create($dir, $security) }
  else { $dir.Create($security) }
  if (($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
      (Get-SecurityKey $path) -cne (Get-SecurityKey $Bak)) {
    throw "暂存目录权限不安全 / Unsafe staging permissions / 임시 폴더 권한을 확인하세요 ($path)"
  }
}
function New-McpStageFile($tmp, $dst) {
  $protect = -not [IO.File]::Exists($dst) -or (Get-Acl -LiteralPath $dst).AreAccessRulesProtected
  $file = [IO.File]::Open($tmp, 'CreateNew', 'ReadWrite', 'ReadWrite')
  if (-not $protect) { return $file }
  $file.Dispose()
  # Explicit file rules also survive a move from the private stage to a shared parent.
  $security = [Security.AccessControl.FileSecurity]::new()
  $security.SetAccessRuleProtection($true, $false)
  $rules = (Get-Acl -LiteralPath $tmp).GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
  foreach ($rule in $rules) {
    $security.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
      $rule.IdentityReference, $rule.FileSystemRights, $rule.AccessControlType))
  }
  [IO.File]::Delete($tmp)
  if ($PSVersionTable.PSEdition -eq 'Core') {
    return [IO.FileSystemAclExtensions]::Create([IO.FileInfo]::new($tmp), 'CreateNew', 'Read,Write', 'ReadWrite', 4096, 'None', $security)
  }
  return [IO.FileStream]::new($tmp, 'CreateNew', 'Read,Write', 'ReadWrite', 4096, 'None', $security)
}
function Publish-File($tmp, $dst, $originalHash) {
  $expected = (Get-FileHash -LiteralPath $tmp -Algorithm SHA256).Hash
  $stageSecurity = Get-SecurityKey $tmp
  $sibling = Join-Path ([IO.Path]::GetDirectoryName($dst)) ([IO.Path]::GetFileName($tmp))
  $previous = "$sibling.previous"
  $held = "$sibling.rollback"
  $proposalName = [IO.Path]::GetFileName($tmp) + '.proposed'
  $changed = '配置已被其他进程修改 / Concurrent configuration change / 다른 프로세스가 설정을 변경했습니다'
  $published = $false
  Backup $tmp $proposalName
  try {
    if ($originalHash -eq '-') {
      [IO.File]::Move($tmp, $dst)
    } else {
      if ((Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash -ne $originalHash) { throw $changed }
      # ReplaceFile keeps the actual displaced version, including a last-moment client save.
      $dstSecurity = Get-SecurityKey $dst
      $sameSecurity = $stageSecurity -ceq $dstSecurity
      [IO.File]::Replace($tmp, $dst, $previous, $sameSecurity)
    }
    $published = $true
    if ($originalHash -ne '-') {
      if ((Get-FileHash -LiteralPath $previous -Algorithm SHA256).Hash -ne $originalHash -or
          (Get-SecurityKey $previous) -cne $dstSecurity -or
          (Get-SecurityKey $dst) -cne $stageSecurity) { throw $changed }
    } elseif ((Get-SecurityKey $dst) -cne $stageSecurity) { throw $changed }
    if ((Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash -ne $expected) { throw $changed }
  } catch {
    $failure = $_.Exception.Message
    if ($published) {
      try { Restore-PublishedFile $dst $previous $held $expected } catch { $failure += " · $($_.Exception.Message)" }
    }
    foreach ($file in $previous, $held) {
      if ([IO.File]::Exists($file)) {
        Backup $file ([IO.Path]::GetFileName($file))
        [IO.File]::Delete($file)
      }
    }
    throw "$failure · 恢复文件 / Recovery files / 복구 파일 · $Bak"
  }
  [IO.File]::Delete($previous)
  [IO.File]::Delete((Join-Path $Bak $proposalName))
}
function Install-Skill($src, $dstDir, $tag) {
  $dst = Join-Path $dstDir 'SKILL.md'
  Backup $dst "$tag-SKILL.md"
  New-Item -ItemType Directory -Force -Path $dstDir | Out-Null
  $text = [IO.File]::ReadAllText($src, [Text.Encoding]::UTF8).Replace('{{HOME}}', $Root).Replace('{{PY}}', $Py)
  $tmp = Join-Path $dstDir ([guid]::NewGuid().ToString('N') + '.tmp')
  try {
    [IO.File]::WriteAllText($tmp, $text, [Text.UTF8Encoding]::new($false))
    $skillBackup = Join-Path $Bak "$tag-SKILL.md"
    $old = if ([IO.File]::Exists($skillBackup)) { (Get-FileHash -LiteralPath $skillBackup).Hash } else { '-' }
    Publish-File $tmp $dst $old
  } finally { [IO.File]::Delete($tmp) }
}

function Install-McpConfig($kind, $dst) {
  [IO.Directory]::CreateDirectory((Split-Path -Parent $dst)) | Out-Null
  $stage = "$dst.$([guid]::NewGuid().ToString('N')).stage"
  New-McpStageDirectory $stage
  $tmp = Join-Path $stage ([IO.Path]::GetFileName($stage) + '.tmp')
  $handle = $null
  try {
    $handle = New-McpStageFile $tmp $dst
    $old = @'
import copy, hashlib, json, math, re, sys
from pathlib import Path, PureWindowsPath

kind, target, stage, backups, command, script = sys.argv[1:]
path = Path(target)
try:
    original = path.read_bytes()
except FileNotFoundError:
    original = None
text = (original or b'').decode('utf-8-sig')
toml = kind == 'codex'
if toml:
    try:
        import tomllib
    except ImportError:  # Python 3.9/3.10
        try:
            import tomli as tomllib
        except ImportError:
            try:
                from pip._vendor import tomli as tomllib
            except ImportError:
                from pip._vendor import toml as tomllib
    parse, section = tomllib.loads, 'mcp_servers'
else:
    parse, section = json.loads, 'mcpServers'
config = {} if original is None else parse(text)
servers = config.setdefault(section, {})
name = 'ai-council'
entry = servers.get(name)
if name in servers and (not isinstance(entry, dict) or entry.get('type', 'stdio') != 'stdio' or 'url' in entry):
    raise ValueError('MCP 注册类型不兼容 / Incompatible MCP registration / 호환되지 않는 MCP 등록 유형')
updated = copy.deepcopy(entry) if entry is not None else {}
args = updated.get('args', [])
if not isinstance(args, list) or any(not isinstance(v, str) for v in args):
    raise ValueError('MCP 参数无效 / Invalid MCP arguments / 잘못된 MCP 인자')
positions = [i for i, arg in enumerate(args) if PureWindowsPath(arg).name.lower() == 'mcp_server.py']
if args and len(positions) != 1:
    raise ValueError('无法确定 MCP 脚本位置 / Ambiguous MCP script argument / MCP 스크립트 인자를 확인할 수 없습니다')

def python_executable(value):
    return isinstance(value, str) and re.fullmatch(r'pythonw?(?:\d+(?:\.\d+)*)?(?:\.exe)?',
                                                    PureWindowsPath(value).name, re.I)

def python_flags(prefix):
    options = iter(prefix)
    for arg in options:
        if arg == '--':
            return next(options, None) is None
        if arg in ('-X', '-W'):
            if not next(options, None):
                return False
        elif not re.fullmatch(r'-[bBdEIOPqsSuvx]+|-[XW].+', arg):
            return False
    return True

def uv_run_prefix(prefix):
    if prefix[:1] != ['run']:
        return False
    options = iter(prefix[1:])
    for arg in options:
        if arg in ('--project', '--directory', '--python', '--with'):
            if not next(options, None):
                return False
        elif arg in ('--no-project', '--no-sync', '--locked', '--frozen', '--offline'):
            continue
        else:
            if arg == '--':
                arg = next(options, None)
            return arg is None or (python_executable(arg) and python_flags(options))
    return True

if entry is not None:
    old_command = entry.get('command')
    exe = PureWindowsPath(old_command).name.lower() if isinstance(old_command, str) else ''
    prefix = args[:positions[0]] if positions else []
    if exe in ('uv', 'uv.exe') and positions and uv_run_prefix(prefix):
        command = old_command
    elif not (python_executable(old_command) and python_flags(prefix)):
        raise ValueError('无法识别原 MCP 启动命令，已保留配置 / Unrecognized MCP launch command, configuration preserved / 기존 MCP 실행 명령을 확인할 수 없어 설정을 보존했습니다')
if positions:
    args[positions[0]] = script
updated.update(command=command, args=args or [script])
if updated == entry:
    sys.exit(0)

def same_config(left, right):
    if isinstance(left, dict):
        return isinstance(right, dict) and left.keys() == right.keys() and all(
            same_config(value, right[key]) for key, value in left.items())
    if isinstance(left, list):
        return isinstance(right, list) and len(left) == len(right) and all(
            same_config(a, b) for a, b in zip(left, right))
    # A NaN value in an unrelated TOML field is valid and survives a reparse.
    if toml and isinstance(left, float) and isinstance(right, float) and math.isnan(left):
        return math.isnan(right)
    return type(left) is type(right) and left == right

if toml:
    desired = copy.deepcopy(config)
    def accept(candidate):
        global text
        try:
            if same_config(parse(candidate), desired):
                text = candidate
                return True
        except ValueError:
            pass
        return False

if toml and entry is not None:
    # A semantic comparison disambiguates identical paths in unrelated tables.
    tokens = re.compile(r"""#[^\n]*|\"\"\"(?:\\.|(?!\"\"\").)*?\"{3,5}|'''(?:(?!''').)*?'{3,5}|\"(?:\\.|[^\"\\\n])*\"|'[^'\n]*'""", re.S)
    def replace_value(old_value, new_value):
        global text
        if old_value == new_value:
            return
        for match in tokens.finditer(text):
            token = match.group()
            if token.startswith('#') or tomllib.loads('v=' + token)['v'] != old_value:
                continue
            candidate = text[:match.start()] + json.dumps(new_value, ensure_ascii=False) + text[match.end():]
            if accept(candidate):
                return
        raise ValueError('无法安全更新 TOML / Cannot safely update TOML / TOML을 안전하게 갱신할 수 없습니다')
    desired[section][name]['command'] = command
    replace_value(entry.get('command'), command)
    desired[section][name]['args'] = updated['args']
    if positions:
        replace_value(entry['args'][positions[0]], script)
    else:  # An omitted or empty args list is also valid for stdio.
        value = json.dumps(script, ensure_ascii=False)
        if 'args' in entry:
            candidates = (text[:m.end()] + value + text[m.end():] for m in re.finditer(r'\[', text))
        else:
            field = 'args = [' + value + ']'
            candidates = ['mcp_servers.ai-council.' + field + '\n' + text]
            for m in re.finditer(r'(?m)^[ \t]*\[[^\n]+\][^\n]*|\{', text):
                insertion = (field + ', ') if m.group() == '{' else ('\n' + field + '\n')
                candidates.append(text[:m.end()] + insertion + text[m.end():])
        if not any(accept(candidate) for candidate in candidates):
            raise ValueError('无法安全补入参数 / Cannot safely insert arguments / 인자를 안전하게 추가할 수 없습니다')
elif toml:
    desired[section][name] = updated
    fields = ['command = ' + json.dumps(command, ensure_ascii=False),
              'args = ' + json.dumps(updated['args'], ensure_ascii=False)]
    if not accept(text + '\n[mcp_servers.ai-council]\n' + '\n'.join(fields) + '\n'):
        # An inline table is closed to later declarations. Insert at its opening
        # brace and accept only the edit that adds exactly the intended entry.
        field = 'ai-council = { ' + ', '.join(fields) + ' }' + (', ' if servers else '')
        for match in re.finditer(r'\{', text):
            if accept(text[:match.end()] + field + text[match.end():]):
                break
        else:
            raise ValueError('无法安全插入 TOML 注册 / Cannot safely insert TOML registration / TOML 등록을 안전하게 추가할 수 없습니다')

servers[name] = updated
if not toml:
    text = json.dumps(config, indent=2, ensure_ascii=False) + '\n'
with Path(stage).open('r+', encoding='utf-8', newline='') as output:
    output.write(text)
if not same_config(parse(Path(stage).read_text(encoding='utf-8')), config):
    raise ValueError('配置校验失败 / Invalid staged configuration / 임시 설정 검증 실패')
if entry is not None:
    backup_dir = Path(backups)
    with (backup_dir / (kind + '-ai-council.json')).open('x', encoding='utf-8') as backup:
        json.dump(entry, backup, indent=2, ensure_ascii=False)
print(hashlib.sha256(original).hexdigest() if original is not None else '-')
'@ | & $Py -X utf8 - $kind $dst $tmp $Bak $Py $Srv
    if ($LASTEXITCODE -ne 0) { throw 'MCP 配置更新失败 / MCP update failed / MCP 설정 갱신 실패' }
    $handle.Dispose()
    if ($old) {
      if ($kind -eq 'desktop') { Backup $dst 'claude_desktop_config.json' }
      Publish-File $tmp $dst $old
    }
  } finally {
    if ($handle) { $handle.Dispose() }
    [IO.File]::Delete($tmp)
    if (-not [IO.Directory]::GetFileSystemEntries($stage).Count) { [IO.Directory]::Delete($stage) }
  }
}

Say "`n1/7 Claude 技能" 'White'
Install-Skill (Join-Path $Root '技能\claude\SKILL.md') (Get-CouncilSkillDirectory 'claude') 'claude'
Ok '已安装'

Say '2/7 Codex 技能' 'White'
Install-Skill (Join-Path $Root '技能\codex\SKILL.md') (Get-CouncilSkillDirectory 'codex') 'codex'
Ok '已安装'

function Get-ClaudeMcpConfigPath {
  $configDir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE '.claude' }
  $legacy = Join-Path $configDir '.config.json'
  if (Test-Path -LiteralPath $legacy) { return $legacy }
  $base = if ($env:CLAUDE_CONFIG_DIR) { $configDir } else { $env:USERPROFILE }
  $name = if ($env:CLAUDE_CODE_CUSTOM_OAUTH_URL) { '.claude-custom-oauth.json' } else { '.claude.json' }
  return Join-Path $base $name
}
Say '3/7 Claude Code 注册 MCP' 'White'
$registered = @()
if ($hasClaude) {
  Install-McpConfig 'claude' (Get-ClaudeMcpConfigPath)
  $registered += 'Claude Code'
  Ok '已注册'
} else { Warn '没有 Claude 命令行，跳过' }

Say '4/7 Codex 注册 MCP' 'White'
if ($hasCodex) {
  $codexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
  Install-McpConfig 'codex' (Join-Path $codexDir 'config.toml')
  $registered += 'Codex'
  Ok '已注册'
} else { Warn '没有 Codex 命令行，跳过 / Codex CLI not found; install and sign in before asking Codex.' }

Say '5/7 Claude 桌面聊天入口 / Claude Desktop chat / Claude 데스크톱 채팅 (Y/N)' 'White'
$dc = Join-Path $env:APPDATA 'Claude\claude_desktop_config.json'
if (-not (Test-Path -LiteralPath (Split-Path $dc))) { Say '  没装 Claude 桌面端，跳过' }
elseif (Ask '  启用桌面聊天入口？ / Enable for desktop chat? / 데스크톱 채팅에서 사용할까요? (Y/N)') {
  Install-McpConfig 'desktop' $dc
  $registered += 'Claude Desktop'
  Ok '已接入（完全退出并重新打开 Claude 桌面端后生效）'
} else { Say '  跳过' }

function Test-CouncilPath($hit, $newRoot) {
  if (-not $hit -or $hit.CommandType -notin 'Application','ExternalScript') { return $false }
  $rootPath = [IO.Path]::GetFullPath($newRoot)
  return [IO.Path]::GetFullPath($hit.Source) -in (Join-Path $rootPath 'council.ps1'), (Join-Path $rootPath 'council.cmd')
}
function Get-VerifiedUserPath($newRoot, $userPath, $machinePath) {
  $entries = @($userPath -split ';' | Where-Object {
    $_ -and ([Environment]::ExpandEnvironmentVariables($_.Trim().Trim('"')).TrimEnd('\') -ne $newRoot.TrimEnd('\'))
  })
  $candidate = (@($newRoot) + $entries) -join ';'
  $previous = $env:Path
  try {
    $env:Path = [Environment]::ExpandEnvironmentVariables("$machinePath;$candidate")
    $hit = Get-Command council -ErrorAction SilentlyContinue
    if (-not (Test-CouncilPath $hit $newRoot)) {
      throw "PATH 命中了其他命令 / PATH resolves another command / PATH에서 다른 명령을 찾았습니다 ($($hit.Source))"
    }
  } finally { $env:Path = $previous }
  return $candidate
}
function Get-RawUserPath {
  $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')
  try { if ($key) { return $key.GetValue('Path', $null, 'DoNotExpandEnvironmentNames') } }
  finally { if ($key) { $key.Dispose() } }
}
function Set-UserPathIfCurrent($before, $after) {
  # A registry transaction compares and publishes one value even with unrelated PATH writers.
  $transaction = @'
import ctypes, json, sys, winreg
from ctypes import wintypes

before, after = json.load(sys.stdin)
ktm = ctypes.WinDLL('KtmW32', use_last_error=True)
ktm.CreateTransaction.restype = wintypes.HANDLE
tx = ktm.CreateTransaction(None, None, 0, 0, 0, 0, None)
if tx == wintypes.HANDLE(-1).value:
    raise ctypes.WinError(ctypes.get_last_error())
tx = wintypes.HANDLE(tx)
try:
    key = wintypes.HKEY()
    root, access = wintypes.HKEY(int(winreg.HKEY_CURRENT_USER)), winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    result = ctypes.windll.advapi32.RegOpenKeyTransactedW(
        root, 'Environment', 0, access, ctypes.byref(key), tx, None)
    if result == 2:  # ERROR_FILE_NOT_FOUND on a fresh profile
        result = ctypes.windll.advapi32.RegCreateKeyTransactedW(
            root, 'Environment', 0, None, 0, access, None, ctypes.byref(key), None, tx, None)
    if result:
        raise ctypes.WinError(result)
    try:
        try:
            value, kind = winreg.QueryValueEx(key.value, 'Path')
        except FileNotFoundError:
            value, kind = None, winreg.REG_EXPAND_SZ
        if value != before:
            sys.exit(2)
        winreg.SetValueEx(key.value, 'Path', 0, kind, after)
        if winreg.QueryValueEx(key.value, 'Path') != (after, kind):
            raise ValueError('PATH 写入失败 / PATH update failed / PATH 갱신 실패')
    finally:
        winreg.CloseKey(key.value)
    if not ktm.CommitTransaction(tx):
        raise ctypes.WinError(ctypes.get_last_error())
except OSError as exc:
    if exc.winerror == 6800:  # ERROR_TRANSACTIONAL_CONFLICT
        sys.exit(2)
    raise
finally:
    ctypes.windll.kernel32.CloseHandle(tx)
ctypes.windll.user32.SendMessageTimeoutW(0xffff, 0x1a, 0, 'Environment', 2, 1000, None)
'@
  ConvertTo-Json -InputObject @($before, $after) -Compress | & $Py -X utf8 -c $transaction
  if ($LASTEXITCODE -eq 2) { return $false }
  if ($LASTEXITCODE -ne 0) { throw 'PATH 写入失败 / PATH update failed / PATH 갱신 실패' }
  return $true
}
function Add-CouncilUserPath($newRoot) {
  for ($attempt = 1; $attempt -le 4; $attempt++) {
    $before = Get-RawUserPath
    $candidate = Get-VerifiedUserPath $newRoot $before ([Environment]::GetEnvironmentVariable('Path', 'Machine'))
    if ($candidate -ceq $before) { return }
    [IO.File]::WriteAllText((Join-Path $Bak "user-path-$attempt.json"), (ConvertTo-Json -InputObject $before))
    if (Set-UserPathIfCurrent $before $candidate) { return }
  }
  throw "PATH 正在被其他程序修改 / Concurrent PATH change / 다른 프로그램이 PATH를 변경하고 있습니다 · $Bak"
}
Say '6/7 council 命令加入 PATH（可选）' 'White'
$up = Get-RawUserPath
$mp = [Environment]::GetEnvironmentVariable('Path', 'Machine')
$hit = Get-Command council -ErrorAction SilentlyContinue
if ((Test-CouncilPath $hit $Root) -and ($up -split ';')[0] -eq $Root) {
  $null = Get-VerifiedUserPath $Root $up $mp
  Ok '已经在 PATH 里'
}
elseif (Ask '  把 council 命令加入 PATH 吗？之后在任何新开的终端里都能直接输入 council (Y/N)') {
  Add-CouncilUserPath $Root
  Ok '已加入（新开的终端才生效）'
} else { Say '  跳过' }

function Test-CouncilClaudeLogin {
  $status = & $Py -X utf8 -c 'import sys; sys.path.insert(0, sys.argv[1]); import council; print(council.claude_logged_in())' $Root
  if ($LASTEXITCODE -ne 0 -or $status -notin 'True','False') {
    throw '无法检查专用账号 / Cannot check council account / 전용 계정을 확인할 수 없습니다'
  }
  return $status -ceq 'True'
}
function Connect-CouncilClaude {
  & $Py -X utf8 (Join-Path $Root 'council.py') claude-login | Out-Host
  if ($LASTEXITCODE -ne 0 -or -not (Test-CouncilClaudeLogin)) {
    throw '专用账号登录失败 / Council account login failed / 전용 계정 로그인 실패'
  }
}
Say '7/7 Claude 命令行登录状态' 'White'
$signedIn = $false
if ($hasClaude) {
  try {
    $signedIn = Test-CouncilClaudeLogin
    if (-not $signedIn) {
      Say '让 Claude 回答时需要登录。 / Sign in to get answers from Claude. / Claude의 답변을 받으려면 로그인하세요.'
      if (Ask '  现在用浏览器登录？ / Sign in via browser now? / 지금 브라우저에서 로그인할까요? (Y/N)') {
        Connect-CouncilClaude
        $signedIn = $true
      }
    }
  } catch { Warn $_.Exception.Message }
} else { Warn '没有 Claude 命令行，跳过' }

& $Py -X utf8 (Join-Path $Root 'council.py') shortcut --migrate
if ($LASTEXITCODE -ne 0) { Warn '快捷方式迁移未完成 / Shortcut migration incomplete / 바로 가기 이전 미완료' }

Say "`n安装完成 / Installation complete / 설치 완료" 'Green'
if ($registered.Count) { Ok ("已注册 / Registered / 등록됨 · " + ($registered -join ', ')) }
else { Warn '本次未注册聊天入口 / No chat entry registered this time / 이번 설치에서 등록된 채팅 도구 없음' }
if ($signedIn) { Ok 'Claude CLI · 已登录 / Signed in / 로그인됨' }
else {
  Warn 'Claude CLI · 登录待确认 / Sign-in unverified / 로그인 확인 필요'
  if ($hasClaude) { Say '  在解压目录运行 / From the extracted folder / 압축을 푼 폴더에서 실행 · python -X utf8 .\council.py claude-login' }
}
Say ('  · 自检（不花额度）：python -X utf8 "' + (Join-Path $Root 'council.py') + '" selftest')
if ($registered.Count) {
  Say '  升级前请等会商结束并退出小窗。 / Before upgrading, wait for sessions to finish and quit the widget. / 업그레이드 전에 회의가 끝나면 위젯을 종료하세요.'
  foreach ($client in $registered) {
    Say "  完全退出并重开 / Quit and reopen / 완전히 종료한 뒤 다시 열기 · $client"
  }
  if (($registered -contains 'Claude Desktop' -or $registered -contains 'Claude Code') -and $hasCodex) {
    Say '  问问 Codex，这个方法漏掉了什么？ / Ask Codex what this method might miss. / 이 방법에서 놓친 점이 있는지 Codex에 물어봐 줘.'
  } else { Say '  打开面板 / Open the panel / 패널을 열어 줘.' }
}
Read-Host '按回车关闭'
