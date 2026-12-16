import json
import math
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from _integration import integration
import uuid


INSTALLER = Path(__file__).resolve().parents[1] / '安装.ps1'
PWSH = shutil.which('pwsh') or shutil.which('powershell')
LOAD_FUNCTIONS = r'''
$ErrorActionPreference = 'Stop'
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$tree = [Management.Automation.Language.Parser]::ParseFile($env:J1_INSTALLER, [ref]$null, [ref]$null)
foreach ($f in $tree.FindAll({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst]}, $false)) {
  Invoke-Expression $f.Extent.Text
}
$Root = $env:J1_TEMP
$Bak = $env:J1_BACKUP
$Srv = Join-Path $Root 'mcp_server.py'
$Py = $env:J1_PYTHON
'''

class FirstUseDocsTests(unittest.TestCase):
    def test_first_use_matches_version_installer_step_and_path_free_commands(self):
        root = INSTALLER.parent
        readme = (root / 'README.md').read_text(encoding='utf-8')
        version = re.search(r"^VERSION = '([^']+)'", (root / 'council.py').read_text(encoding='utf-8'), re.M)[1]
        self.assertIn(f'**v{version}**', readme.split('##', 1)[0])
        first_use = readme.split('## 第一次使用', 1)[1].split('\n## ', 1)[0]
        for text in (r'pwsh -File .\安装.ps1', '5/7', '**Y**', '只需完全退出并重开', 'Quit',
                     '완전히 종료', '问问 Codex', 'Ask Codex', 'Codex에 물어봐 줘',
                     r'python -X utf8 .\council.py claude-login'):
            self.assertIn(text.casefold(), first_use.casefold())
        self.assertNotIn('D:\\', first_use)


@unittest.skipUnless(os.name == 'nt' and PWSH, 'Windows PowerShell installer')
@integration
class InstallerSafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name) / 'install'
        self.tmp.mkdir()
        self.profile = Path(tmp.name) / 'local'
        self.profile.mkdir()
        self.backups = self.profile / 'AI-Council-Backups'

    def run_ps(self, commands, success=True, private=False):
        backup = self.backups / uuid.uuid4().hex
        if not private:
            backup.mkdir(parents=True)
        env = dict(os.environ, J1_TEMP=str(self.tmp), J1_INSTALLER=str(INSTALLER),
                   J1_PYTHON=sys.executable, J1_BACKUP=str(backup), LOCALAPPDATA=str(self.profile),
                   PYTHONDONTWRITEBYTECODE='1')
        if private:
            commands = '$Bak = New-InstallBackupDirectory\n' + commands
        result = subprocess.run([PWSH, '-NoProfile', '-NonInteractive', '-Command',
                                 LOAD_FUNCTIONS + commands], cwd=self.tmp, env=env,
                                capture_output=True, timeout=40, encoding='utf-8', errors='replace')
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result

    def test_backup_failure_stops_skill_install_before_overwrite(self):
        (self.tmp / 'SKILL.md').write_bytes(b'custom\r\n')
        (self.tmp / 'source').write_text('new skill')
        self.run_ps("[IO.File]::WriteAllText((Join-Path $Bak 'claude-SKILL.md'), 'blocked')\n"
                    "Install-Skill (Join-Path $Root 'source') $Root 'claude'", success=False)
        self.assertEqual((self.tmp / 'SKILL.md').read_bytes(), b'custom\r\n')

    def test_private_backup_acl_and_recovery_content(self):
        if ctypes.windll.advapi32.IsTokenRestricted(ctypes.c_void_p(-4)):
            self.skipTest('Windows restricted token cannot write to an ACL granting only the current user')
        config = self.profile / 'desktop.json'
        original = b'{"mcpServers":{"ai-council":{"command":"python","env":{"TOKEN":"fixture-token"}}}}\r\n'
        config.write_bytes(original)
        self.run_ps(r'''
Install-McpConfig desktop (Join-Path $env:LOCALAPPDATA 'desktop.json')
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
foreach ($path in $Bak, (Split-Path $Bak), (Join-Path $Bak 'desktop-ai-council.json'), (Join-Path $Bak 'claude_desktop_config.json')) {
  $acl = Get-Acl -LiteralPath $path
  $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
  if ($rules.Count -ne 1 -or $rules[0].IdentityReference -ne $sid -or $rules[0].AccessControlType -ne 'Allow') { throw 'unexpected trustee' }
  if ([IO.Directory]::Exists($path) -and -not $acl.AreAccessRulesProtected) { throw 'unprotected directory' }
}
''', private=True)
        self.assertEqual(next(self.backups.rglob('claude_desktop_config.json')).read_bytes(), original)
        entry = json.loads(next(self.backups.rglob('desktop-ai-council.json')).read_bytes())
        self.assertEqual(entry['env'], {'TOKEN': 'fixture-token'})
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_existing_backup_directory_with_inherited_acl_is_rejected(self):
        self.backups.mkdir()
        failed = self.run_ps("[IO.File]::WriteAllText((Join-Path $Root 'ran'), 'yes')", success=False, private=True)
        self.assertIn('Unsafe backup permissions', failed.stderr)
        self.assertFalse((self.tmp / 'ran').exists())

    def test_staging_in_shared_parent_keeps_config_private_from_creation_to_publication(self):
        self.run_ps(r'''
$guest = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-546')
function GuestCanRead($path) {
  $rules = (Get-Acl -LiteralPath $path).GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
  return @($rules | Where-Object { $_.IdentityReference -eq $guest -and $_.AccessControlType -eq 'Allow' }).Count -gt 0
}
function MakeFixtureDirectory($path, $acl) {
  $dir = [IO.DirectoryInfo]::new($path)
  if ($PSVersionTable.PSEdition -eq 'Core') { [IO.FileSystemAclExtensions]::Create($dir, $acl) }
  else { $dir.Create($acl) }
}
$acl = Get-Acl -LiteralPath $Bak
$acl.SetAccessRuleProtection($true, $true)
$Bak = Join-Path $Root 'private'
MakeFixtureDirectory $Bak $acl
$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
  $guest, 'Read', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
$shared = Join-Path $Root 'shared'
MakeFixtureDirectory $shared $acl
$dst = Join-Path $shared 'client.json'
$source = Join-Path $Bak 'original'
[IO.File]::WriteAllText($source, '{"mcpServers":{"other":{"env":{"TOKEN":"fixture"}}}}')
[IO.File]::Move($source, $dst)
if (-not (GuestCanRead $shared) -or (GuestCanRead $dst)) { throw 'invalid ACL fixture' }
$oldAcl = Get-SecurityKey $dst
$create = ${function:New-McpStageFile}
function New-McpStageFile($tmp, $dst) {
  $handle = & $create $tmp $dst
  if ($handle.Length -ne 0 -or (GuestCanRead $tmp) -or (GuestCanRead (Split-Path $tmp))) { throw 'stage not private at creation' }
  $script:sawEmptyStage = $true
  return $handle
}
$publish = ${function:Publish-File}
function Publish-File($tmp, $dst, $originalHash) {
  if ((GuestCanRead $tmp) -or -not [IO.File]::ReadAllText($tmp).Contains('fixture')) { throw 'unsafe staged content' }
  $script:sawStagedConfig = $true
  & $publish $tmp $dst $originalHash
}
Install-McpConfig claude $dst
if (-not $sawEmptyStage -or -not $sawStagedConfig -or (Get-SecurityKey $dst) -cne $oldAcl) { throw 'publication ACL' }
if ([IO.Directory]::GetDirectories($shared).Count -ne 0) { throw 'staging residue' }
''')

    def test_client_saves_before_replacement_after_publication_and_during_rollback(self):
        for moment in ('replace', 'verify', 'rollback', 'rollback-move'):
            with self.subTest(moment=moment):
                (self.tmp / 'stage').write_bytes(b'installer')
                (self.tmp / 'config').write_bytes(b'original')
                failed = self.run_ps(r'''
$target = Join-Path $Root 'config'
$stage = Join-Path $Root 'stage'
$original = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash
function Get-FileHash($LiteralPath, $Algorithm) {
  $hash = Microsoft.PowerShell.Utility\Get-FileHash -LiteralPath $LiteralPath -Algorithm SHA256
  if ($LiteralPath -eq $target) {
    $script:checks += 1
    if ('MOMENT' -eq 'replace' -and $script:checks -eq 1) { [IO.File]::WriteAllText($target, 'client') }
    if ($script:checks -eq 2) {
      if ('MOMENT' -eq 'verify') {
        [IO.File]::WriteAllText($target, 'client')
        return Microsoft.PowerShell.Utility\Get-FileHash -LiteralPath $target -Algorithm SHA256
      }
      if ('MOMENT' -like 'rollback*') { throw 'verification failed' }
    }
    if ('MOMENT' -eq 'rollback' -and $script:checks -eq 3) { [IO.File]::WriteAllText($target, 'client') }
  }
  if ('MOMENT' -eq 'rollback-move' -and $LiteralPath.EndsWith('.rollback')) { [IO.File]::WriteAllText($target, 'client') }
  return $hash
}
Publish-File $stage $target $original
'''.replace('MOMENT', moment), success=False)
                self.assertIn('Recovery files', failed.stderr)
                self.assertEqual((self.tmp / 'config').read_bytes(), b'client')
                proposals = list(self.backups.rglob('*.proposed'))
                self.assertTrue(proposals)
                self.assertTrue(all(p.read_bytes() == b'installer' for p in proposals))

    def test_competing_creation_of_initially_missing_config_preserves_both(self):
        (self.tmp / 'stage').write_bytes(b'new')
        (self.tmp / 'config').write_bytes(b'client')
        failed = self.run_ps("Publish-File (Join-Path $Root 'stage') (Join-Path $Root 'config') '-'", success=False)
        self.assertIn('Recovery files', failed.stderr)
        self.assertEqual((self.tmp / 'config').read_bytes(), b'client')
        self.assertEqual(next(self.backups.rglob('*.proposed')).read_bytes(), b'new')

    def test_both_mcp_formats_preserve_options_arguments_and_other_servers(self):
        args = ['-u', r'C:\old path\mcp_server.py', '--extra', '中文']
        entry = {'command': 'python', 'args': args, 'env': {'CUSTOM': 'keep'}}
        claude = {'mcpServers': {'other': {'command': 'python'}, 'ai-council': entry}, 'theme': 'dark'}
        (self.tmp / 'claude.json').write_text(json.dumps(claude), encoding='utf-8')
        toml = """# literal 'python' remains
[mcp_servers.other]
command = 'python'
args = ['C:\\old path\\mcp_server.py']
[mcp_servers.ai-council]
command = 'python'
args = [
  '-u', 'C:\\old path\\mcp_server.py', '--extra', '中文',
]
startup_timeout_sec = 42
[mcp_servers.ai-council.env]
CUSTOM = "keep"
"""
        (self.tmp / 'codex.toml').write_text(toml, encoding='utf-8')
        # A second pass has to succeed without replacing even the backups.
        cmd = ("Install-McpConfig claude (Join-Path $Root 'claude.json')\n"
               "Install-McpConfig codex (Join-Path $Root 'codex.toml')\n")
        self.run_ps(cmd * 2)
        updated = dict(entry, command=sys.executable,
                       args=['-u', str(self.tmp / 'mcp_server.py'), '--extra', '中文'])
        self.assertEqual(json.loads((self.tmp / 'claude.json').read_text(encoding='utf-8')),
                         dict(claude, mcpServers={'other': {'command': 'python'}, 'ai-council': updated}))
        try:
            import tomllib
        except ImportError:
            from pip._vendor import tomli as tomllib
        edited = (self.tmp / 'codex.toml').read_text(encoding='utf-8')
        self.assertTrue(edited.startswith(toml.split('[mcp_servers.ai-council]')[0]))
        self.assertEqual(tomllib.loads(edited)['mcp_servers']['ai-council'],
                         dict(updated, startup_timeout_sec=42))
        for kind, old in [('claude', entry), ('codex', dict(entry, startup_timeout_sec=42))]:
            data = next(self.backups.rglob(kind + '-ai-council.json')).read_text(encoding='utf-8')
            self.assertEqual(json.loads(data), old)

    def test_mcp_verification_failure_restores_each_original_byte_for_byte(self):
        old = {
            'claude': b'{"mcpServers":{"ai-council":{"command":"python","args":["mcp_server.py"]}}}\r\n',
            'codex': b'[mcp_servers.ai-council]\r\ncommand="python"\r\nargs=["mcp_server.py"]\r\n',
        }
        for kind, original in old.items():
            with self.subTest(kind=kind):
                file = self.tmp / kind
                file.write_bytes(original)
                failure = self.run_ps(r'''
$target = Join-Path $Root 'KIND'
function Get-FileHash($LiteralPath, $Algorithm) {
  if ($LiteralPath -eq $target -and -not $script:failed -and
      [IO.File]::ReadAllText($target).Contains([IO.Path]::GetFileName($Py))) {
    $script:failed = $true
    throw 'simulated verification failure'
  }
  Microsoft.PowerShell.Utility\Get-FileHash -LiteralPath $LiteralPath -Algorithm SHA256
}
Install-McpConfig KIND $target
'''.replace('KIND', kind), success=False)
                self.assertIn('simulated verification failure', failure.stderr)
                self.assertEqual(file.read_bytes(), original)

    def test_bad_existing_desktop_config_cannot_become_empty_config(self):
        file = self.tmp / 'desktop.json'
        for text in ['', 'null', '{', '[]']:
            with self.subTest(text=text):
                file.write_text(text)
                self.run_ps("Install-McpConfig desktop (Join-Path $Root 'desktop.json')", success=False)
                self.assertEqual(file.read_text(), text)

    def test_mcp_and_desktop_backup_failures_leave_original_config(self):
        for kind, data in [
                ('claude', '{"mcpServers":{"ai-council":{"command":"python","args":["mcp_server.py"]}}}'),
                ('codex', '[mcp_servers.ai-council]\ncommand="python"\nargs=["mcp_server.py"]'),
                ('desktop', '{"theme":"dark"}')]:
            with self.subTest(kind=kind):
                file = self.tmp / kind
                file.write_bytes(data.encode('utf-8'))
                name = 'claude_desktop_config.json' if kind == 'desktop' else kind + '-ai-council.json'
                self.run_ps(f"[IO.File]::WriteAllText((Join-Path $Bak '{name}'), 'blocked')\n"
                            f"Install-McpConfig {kind} (Join-Path $Root '{kind}')", success=False)
                self.assertEqual(file.read_bytes(), data.encode('utf-8'))

    def test_toml_server_with_empty_or_missing_argv_receives_script(self):
        for suffix in ['', 'args = [ ]\n']:
            with self.subTest(suffix=suffix):
                file = self.tmp / 'config.toml'
                file.write_text('[mcp_servers.ai-council]\ncommand="python"\n' + suffix)
                self.run_ps("Install-McpConfig codex (Join-Path $Root 'config.toml')")
                self.assertIn('mcp_server.py', file.read_text(encoding='utf-8'))

    def test_claude_config_path_with_profile_override_and_legacy_file(self):
        self.run_ps(r'''
$env:USERPROFILE = $Root
$env:CLAUDE_CONFIG_DIR = ''
$env:CLAUDE_CODE_CUSTOM_OAUTH_URL = ''
if ((Get-ClaudeMcpConfigPath) -ne (Join-Path $Root '.claude.json')) { throw 'wrong default' }
$env:CLAUDE_CONFIG_DIR = Join-Path $Root 'profile'
[IO.Directory]::CreateDirectory($env:CLAUDE_CONFIG_DIR) | Out-Null
if ((Get-ClaudeMcpConfigPath) -ne (Join-Path $env:CLAUDE_CONFIG_DIR '.claude.json')) { throw 'wrong override' }
$legacy = Join-Path $env:CLAUDE_CONFIG_DIR '.config.json'
[IO.File]::WriteAllText($legacy, '{}')
if ((Get-ClaudeMcpConfigPath) -ne $legacy) { throw 'wrong legacy file' }
''')

    def test_codex_parser_is_checked_before_first_write(self):
        source = INSTALLER.read_text(encoding='utf-8-sig')
        self.assertLess(source.index('if ($hasCodex) { Test-CodexTomlParser }'),
                        source.index('$Bak = New-InstallBackupDirectory'))
        failed = self.run_ps("function SimulatedPython { $global:LASTEXITCODE = 1 }\n"
                             "$Py = 'SimulatedPython'\nTest-CodexTomlParser", success=False)
        self.assertIn('TOML', failed.stderr)

    def test_skills_resolve_inside_custom_client_homes(self):
        self.run_ps(r'''
$env:CLAUDE_CONFIG_DIR = Join-Path $Root 'claude-custom'
$env:CODEX_HOME = Join-Path $Root 'codex-custom'
$env:USERPROFILE = Join-Path $Root 'unused'
foreach ($client in 'claude','codex') {
  $path = Get-CouncilSkillDirectory $client
  $expected = Join-Path (Join-Path $Root "$client-custom") 'skills\ai-council'
  if ($path -ne $expected) { throw "wrong skill path $path" }
  $src = Join-Path (Split-Path $env:J1_INSTALLER) "技能\$client\SKILL.md"
  Install-Skill $src $path $client
  if (-not (Test-Path -LiteralPath (Join-Path $path 'SKILL.md'))) { throw 'skill missing' }
}
Install-McpConfig claude (Get-ClaudeMcpConfigPath)
Install-McpConfig codex (Join-Path $env:CODEX_HOME 'config.toml')
''')
        for name in ('council.py', 'mcp_server.py'):
            shutil.copyfile(INSTALLER.parent / name, self.tmp / name)
        import importlib
        for module in ('tomllib', 'tomli', 'pip._vendor.tomli', 'pip._vendor.toml'):
            try:
                tomllib = importlib.import_module(module)
                break
            except ImportError:
                continue
        else:
            self.fail('Installer registered Codex without a TOML parser')
        entries = [json.loads((self.tmp / 'claude-custom/.claude.json').read_text(encoding='utf-8-sig'))['mcpServers'],
                   tomllib.loads((self.tmp / 'codex-custom/config.toml').read_text(encoding='utf-8-sig'))['mcp_servers']]
        env = dict(os.environ, USERPROFILE=str(self.tmp), HOME=str(self.tmp), CODEX_HOME=str(self.tmp / 'codex-custom'),
                   CLAUDE_CONFIG_DIR=str(self.tmp / 'claude-custom'), PYTHONDONTWRITEBYTECODE='1')
        messages = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'clientInfo': {'name': 'fixture'}}},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
        for servers in entries:
            registered = servers['ai-council']
            completed = subprocess.run([registered['command'], *registered['args']], cwd=self.tmp, env=env,
                                       input=''.join(json.dumps(m) + '\n' for m in messages), capture_output=True,
                                       timeout=20, check=True, encoding='utf-8')
            replies = [json.loads(line)['result'] for line in completed.stdout.splitlines()]
            self.assertEqual(replies[0]['serverInfo']['name'], 'ai-council')
            tools = {tool['name']: tool for tool in replies[1]['tools']}
            self.assertEqual(len(tools), 8)
            self.assertIn('quote', tools['council_ask']['inputSchema']['properties'])

    def test_missing_config_creates_both_registrations(self):
        self.run_ps('''
Install-McpConfig codex (Join-Path $Root 'config.toml')
Install-McpConfig claude (Join-Path $Root 'config.json')
''')
        cfg = json.loads((self.tmp / 'config.json').read_text(encoding='utf-8'))
        self.assertEqual(cfg['mcpServers']['ai-council'],
                         dict(command=sys.executable, args=[str(self.tmp / 'mcp_server.py')]))
        self.assertIn('[mcp_servers.ai-council]', (self.tmp / 'config.toml').read_text(encoding='utf-8'))

    def test_path_switch_is_verified_and_keeps_other_directories(self):
        (self.tmp / 'old').mkdir()
        (self.tmp / 'old' / 'council.cmd').touch()
        for name in ('council.cmd', 'council.ps1'):
            shutil.copyfile(INSTALLER.parent / name, self.tmp / name)
        self.run_ps(r'''
$old = Join-Path $Root 'old'
$prev = $env:Path
$result = Get-VerifiedUserPath $Root "$old;$Root;tools" ''
if ($result -ne "$Root;$old;tools" -or $env:Path -cne $prev) { throw 'wrong PATH' }
if (-not (Test-CouncilPath (Get-Command (Join-Path $Root 'council.ps1')) $Root)) { throw 'ps1 rejected' }
if (-not (Test-CouncilPath (Get-Command (Join-Path $Root 'council.cmd')) $Root)) { throw 'cmd rejected' }
''')
        self.run_ps("Get-VerifiedUserPath $Root '' (Join-Path $Root 'old')", success=False)

    def run_path_step(self, setup):
        shutil.copyfile(INSTALLER.parent / 'council.cmd', self.tmp / 'council.cmd')
        # Keep the installer's comparison, retry and commit code. Replace only the Windows APIs.
        (self.tmp / 'fixture_registry.py').write_text("""
import ctypes, winreg
from pathlib import Path
from unittest.mock import Mock

path = Path('user-path')
race = Path('change-at-first-transaction')
if race.exists():
    path.write_text('during-prompt;%UNEXPANDED%;during-publish')
    race.unlink()
pending = [path.read_text() if path.exists() else None]
native = Mock()
native.CreateTransaction.return_value = 1
def open_key(root, name, reserved, access, handle, tx, extra):
    if not path.exists():
        return 2
    handle._obj.value = 7
    return 0
def create_key(root, name, reserved, cls, flags, access, security, handle, disposition, tx, extra):
    assert name == 'Environment' and tx.value == 1 and not path.exists()
    handle._obj.value = 7
    return 0
def query(key, name):
    assert key == 7 and name == 'Path'
    if pending[0] is None:
        raise FileNotFoundError
    return pending[0], winreg.REG_EXPAND_SZ
def commit(tx):
    assert tx.value == 1
    return path.write_text(pending[0])
native.RegOpenKeyTransactedW.side_effect = open_key
native.RegCreateKeyTransactedW.side_effect = create_key
native.CommitTransaction.side_effect = commit
ctypes.WinDLL = Mock(return_value=native)
ctypes.windll = Mock(advapi32=native)
winreg.QueryValueEx = query
winreg.SetValueEx = lambda key, name, reserved, kind, value: pending.__setitem__(0, value)
winreg.CloseKey = lambda key: None
""")
        self.run_ps(r'''
$env:Path = $Root
$verify = ${function:Get-VerifiedUserPath}
function Get-VerifiedUserPath($newRoot, $userPath, $machinePath) { & $verify $newRoot $userPath '' }
$pathFile = Join-Path $Root 'user-path'
function Get-RawUserPath { if ([IO.File]::Exists($pathFile)) { return [IO.File]::ReadAllText($pathFile) } }
''' + setup + r'''
$Py = 'Invoke-FixturePython'
function Invoke-FixturePython {
  $input | & $env:J1_PYTHON -X utf8 -c ("import fixture_registry`n" + $args[-1])
}
foreach ($statement in $tree.EndBlock.Statements) {
  if ($statement.Extent.Text.StartsWith("Say '6/7")) { $step = $true }
  if ($statement.Extent.Text.StartsWith("function Test-CouncilClaudeLogin")) { break }
  if ($step) { Invoke-Expression $statement.Extent.Text }
}
''')

    def test_path_changes_during_prompt_and_before_commit_are_preserved(self):
        (self.tmp / 'change-at-first-transaction').touch()
        self.run_path_step(r'''
[IO.File]::WriteAllText($pathFile, 'old;remove-at-prompt')
function Ask($t) { [IO.File]::WriteAllText($pathFile, 'old;during-prompt'); return $true }
''')
        self.assertEqual((self.tmp / 'user-path').read_text(), f'{self.tmp};during-prompt;%UNEXPANDED%;during-publish')
        saved = {p.name: json.loads(p.read_text(encoding='utf-8')) for p in self.backups.rglob('user-path-*.json')}
        self.assertEqual(saved, {'user-path-1.json': 'old;during-prompt',
                                 'user-path-2.json': 'during-prompt;%UNEXPANDED%;during-publish'})

    def test_new_profile_creates_environment_key_and_path_in_the_same_transaction(self):
        self.run_path_step('function Ask($t) { return $true }\n')
        self.assertEqual((self.tmp / 'user-path').read_text(), str(self.tmp))
        backups = list(self.backups.rglob('user-path-*.json'))
        self.assertEqual([p.name for p in backups], ['user-path-1.json'])
        self.assertIsNone(json.loads(backups[0].read_text(encoding='utf-8')))

    def test_login_uses_council_helper_and_rechecks_after_login(self):
        stub = self.tmp / 'council.py'
        stub.write_text("""from pathlib import Path
import sys
def claude_logged_in():
    with open('calls', 'a') as file:
        file.write('check\\n')
    return Path('signed-in').exists()
if __name__ == '__main__':
    assert sys.argv[1:] == ['claude-login']
    with open('calls', 'a') as file:
        file.write('login\\n')
    if not Path('deny').exists():
        Path('signed-in').touch()
""")
        self.run_ps("if (Test-CouncilClaudeLogin) { throw 'unexpected login' }\nConnect-CouncilClaude")
        self.assertEqual((self.tmp / 'calls').read_text().splitlines(), ['check', 'login', 'check'])
        (self.tmp / 'signed-in').unlink()
        (self.tmp / 'deny').touch()
        self.run_ps("Connect-CouncilClaude", success=False)

    def run_install_steps(self, scenario, success=True):
        # Exercise the installer's top-level steps with fake registrations and login.
        return self.run_ps(scenario + r'''
$env:APPDATA = $env:USERPROFILE = $env:CLAUDE_CONFIG_DIR = $env:CODEX_HOME = $Root
[IO.Directory]::CreateDirectory((Join-Path $Root 'Claude')) | Out-Null
function Install-Skill { }
function Get-Command { return $null }
function Install-McpConfig($kind, $dst) {
  if ($kind -eq $failRegistration) { throw 'fixture: registration failed' }
}
function Read-Host { }
function Ask($t) {
  if ($t -like '*PATH*') { return $false }
  if ($t -like '*desktop chat*') { return $selectDesktop }
  return $selectLogin
}
function Test-CouncilClaudeLogin {
  if ($failCheck) { throw 'fixture: check failed' }
  return $alreadySignedIn
}
function Connect-CouncilClaude {
  if ($failLogin) { throw 'fixture: login failed' }
}
foreach ($statement in $tree.EndBlock.Statements) {
  if ($statement.Extent.Text.StartsWith('Say "`n1/7')) { $steps = $true }
  if ($steps -and $statement -isnot [Management.Automation.Language.FunctionDefinitionAst]) {
    Invoke-Expression $statement.Extent.Text
  }
}
''', success=success)

    def test_optional_login_check_or_login_failure_preserves_registration_and_first_question(self):
        for scenario, reason in [('$failCheck = $true', 'fixture: check failed'),
                                 ('$selectLogin = $failLogin = $true', 'fixture: login failed')]:
            with self.subTest(reason=reason):
                out = self.run_install_steps('$hasClaude = $hasCodex = $selectDesktop = $true\n' + scenario).stdout
                self.assertIn(reason, out)
                summary = out.split('Installation complete', 1)[1]
                self.assertIn('已注册 / Registered / 등록됨 · Claude Code, Codex, Claude Desktop', summary)
                self.assertIn('登录待确认 / Sign-in unverified / 로그인 확인 필요', summary)
                self.assertIn(r'python -X utf8 .\council.py claude-login', summary)
                for host in ('Claude Desktop', 'Claude Code', 'Codex'):
                    self.assertRegex(summary, rf'Quit and reopen[^\n]+ · {host}\s*\n')
                self.assertIn('Ask Codex what this method might miss.', summary)

    def test_install_summary_uses_actual_entries_and_verified_login(self):
        out = self.run_install_steps('$hasClaude = $selectLogin = $true').stdout
        summary = out.split('Installation complete', 1)[1]
        self.assertRegex(summary, r'已注册 / Registered / 등록됨 · Claude Code\s*\n')
        self.assertIn('Signed in', summary)
        self.assertNotIn('Sign-in unverified', summary)
        self.assertIn('Open the panel', summary)
        self.assertNotIn('Claude Desktop', summary)
        empty = self.run_install_steps('$hasClaude = $hasCodex = $false').stdout
        self.assertIn('No chat entry registered this time', empty)
        self.assertNotIn('Quit and reopen', empty)

    def test_required_registration_failure_stops_before_completion_summary(self):
        failed = self.run_install_steps("$hasClaude = $hasCodex = $true\n$failRegistration = 'codex'", success=False)
        self.assertIn('fixture: registration failed', failed.stderr)
        self.assertNotIn('Installation complete', failed.stdout)

    def test_registers_in_empty_and_populated_toml_inline_tables(self):
        try:
            import tomllib
        except ImportError:
            from pip._vendor import tomli as tomllib
        path = self.tmp / 'config.toml'
        for existing in ['', ''' other = { command = "keep", env = { sample = "} # {" } } ''']:
            with self.subTest(existing=existing):
                source = ('# mcp_servers = {} is an example\nlabel = "{ keep me }"\n'
                          '"mcp_servers" = {' + existing + '} # comment\n[profile]\ntheme = "dark"\n')
                path.write_text(source, encoding='utf-8')
                command = "Install-McpConfig codex (Join-Path $Root 'config.toml')\n"
                self.run_ps(command * 2)
                edited = path.read_text(encoding='utf-8')
                expected = tomllib.loads(source)
                expected['mcp_servers']['ai-council'] = dict(command=sys.executable,
                                                             args=[str(self.tmp / 'mcp_server.py')])
                self.assertEqual(tomllib.loads(edited), expected)
                self.assertNotIn('[mcp_servers.ai-council]', edited)
                self.assertTrue(edited.startswith(source.split('"mcp_servers"')[0]))
                self.assertIn('} # comment\n[profile]', edited)

    def test_inline_registration_preserves_unrelated_toml_nan_on_reinstall(self):
        try:
            import tomllib
        except ImportError:
            from pip._vendor import tomli as tomllib
        path = self.tmp / 'config.toml'
        unrelated = 'measurements = [{ limit = nan, enabled = true }] # user setting\n'
        path.write_text(unrelated + 'mcp_servers = {}\n', encoding='utf-8')
        register = "Install-McpConfig codex (Join-Path $Root 'config.toml')"
        self.run_ps(register)
        first = path.read_bytes()
        text = first.decode('utf-8')
        parsed = tomllib.loads(text)
        self.assertIn(unrelated.rstrip(), text)
        self.assertTrue(math.isnan(parsed['measurements'][0]['limit']))
        self.assertIs(parsed['measurements'][0]['enabled'], True)
        self.assertEqual(parsed['mcp_servers'], {'ai-council': {
            'command': sys.executable, 'args': [str(self.tmp / 'mcp_server.py')]}})
        self.run_ps(register)
        self.assertEqual(path.read_bytes(), first)

    def assert_initialize(self, entry):
        for name in ('mcp_server.py', 'council.py'):
            shutil.copyfile(INSTALLER.parent / name, self.tmp / name)
        # Real stdio, isolated code/data, offline even when launching through uv.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', UV_OFFLINE='1', UV_NO_PROJECT='1',
                   UV_NO_CONFIG='1', UV_PYTHON_DOWNLOADS='never', UV_PYTHON=sys.executable,
                   UV_CACHE_DIR=str(self.tmp / 'uv-cache'))
        request = {'jsonrpc': '2.0', 'id': 7, 'method': 'initialize',
                   'params': {'protocolVersion': '2025-03-26', 'clientInfo': {'name': 'fixture'}}}
        reply = subprocess.run([entry['command'], *entry['args']], cwd=self.tmp, env=env,
                               input=json.dumps(request) + '\n', capture_output=True,
                               timeout=25, encoding='utf-8')
        self.assertEqual(reply.returncode, 0, reply.stderr)
        message = json.loads(reply.stdout)
        self.assertEqual((message['id'], message['result']['serverInfo']['name']), (7, 'ai-council'))

    def test_migrated_python_registration_initializes_real_server(self):
        path = self.tmp / 'client.json'
        path.write_text(json.dumps({'mcpServers': {'ai-council': {
            'command': 'python.exe', 'args': ['-u', '-X', 'utf8', 'old/mcp_server.py']}}}))
        self.run_ps("Install-McpConfig claude (Join-Path $Root 'client.json')")
        entry = json.loads(path.read_text(encoding='utf-8'))['mcpServers']['ai-council']
        self.assertEqual(entry['args'], ['-u', '-X', 'utf8', str(self.tmp / 'mcp_server.py')])
        self.assert_initialize(entry)

    def test_uv_run_keeps_its_executable_and_wrapper_arguments(self):
        try:
            import tomllib
        except ImportError:
            from pip._vendor import tomli as tomllib
        path = self.tmp / 'config.toml'
        uv = shutil.which('uv') or 'uv'
        for prefix in [['run'], ['run', '--python', sys.executable, '--', 'python', '-X', 'utf8']]:
            with self.subTest(prefix=prefix):
                path.write_text('mcp_servers = { ai-council = { command = ' + json.dumps(uv)
                                + ', args = ' + json.dumps(prefix + ['old/mcp_server.py']) + ' } }\n')
                self.run_ps("Install-McpConfig codex (Join-Path $Root 'config.toml')")
                updated = tomllib.loads(path.read_text(encoding='utf-8'))['mcp_servers']['ai-council']
                self.assertEqual(updated, dict(command=uv, args=prefix + [str(self.tmp / 'mcp_server.py')]))
                if shutil.which('uv'):
                    self.assert_initialize(updated)

    def test_unknown_launchers_and_ambiguous_script_positions_preserve_config(self):
        path = self.tmp / 'client.json'
        for command, prefix in [('custom.exe', ['run']), ('uv', ['run', 'echo']),
                                ('python', ['-m', 'runner']), ('python', ['-X'])]:
            with self.subTest(command=command, prefix=prefix):
                original = json.dumps({'mcpServers': {'ai-council': {
                    'command': command, 'args': prefix + ['mcp_server.py']}}}).encode()
                path.write_bytes(original)
                result = self.run_ps("Install-McpConfig claude (Join-Path $Root 'client.json')", success=False)
                self.assertIn('Unrecognized MCP launch command', result.stderr)
                self.assertEqual(path.read_bytes(), original)
