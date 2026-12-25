"""只有显式选择的集成测试可以使用真实子进程或原生窗口。"""
import os
import sys
from pathlib import Path
import unittest


def integration(test):
    test.integration = True
    return unittest.skipUnless(os.environ.get('ROUNDBENCH_TEST_INTEGRATION') == '1',
                               'requires ROUNDBENCH_TEST_INTEGRATION=1')(test)


# Only these test methods may spawn a Python interpreter with an inline test worker.
WORKERS = {
    'test_cli_loads_the_http_client_on_its_first_network_operation',
    'test_actual_junction_parent_and_record_containment',
    'test_watch_window_exits_with_the_record_outcome',
    'test_process_exits_after_its_input_is_closed',
    'test_terminating_runner_reaps_its_model_tree',
    'test_runner_outlives_a_killed_launcher_tree',
    'test_interleaved_sessions_retrieve_in_reverse_and_keep_foreign_results_unread',
    'test_shared_transport_and_restarted_owner',
    'test_mcp_read_reports_eof_and_response_timeout',
    'test_parallel_config_writes_merge_and_allow_nested_lock',
    'test_real_pid_liveness_uses_process_exit_not_exit_code',
    'test_settings_merge_under_the_backend_process_lock',
    'test_open_panel_identifies_and_reuses_a_separate_preview_process',
    'test_parallel_processes_keep_all_notes_and_handoffs',
    'test_kernel_lock_survives_age_and_releases_on_process_exit',
    'test_killed_owner_and_killed_waiter_release_the_third_runner',
    'test_simultaneous_claims_of_the_head_run_it_only_once',
    'test_stop_ends_the_real_runner_and_its_engine_tree',
    'test_a_reused_process_number_is_never_ended',
    'test_stopping_the_head_lets_the_next_question_run',
}
PROCESS_TREE = {'test_streams_before_exit_and_preserves_log', 'test_timeout_terminates_model_and_grandchild',
                'test_terminating_runner_reaps_its_model_tree', 'test_stop_ends_the_real_runner_and_its_engine_tree'}


def allowed_command(case, argv, env, root, *, native=False):
    if not case or not isinstance(argv, (tuple, list)) or len(argv) < 2:
        return False
    exe, *args = map(os.fspath, argv)
    program = Path(exe).stem.lower()
    def private(path):
        return bool(path) and Path(path).resolve().is_relative_to(root)
    if case == 'test_launcher_never_loads_modules_from_the_project_folder':   # 只放行 start_detached 的中间进程
        return exe == sys.executable and args[:3] == ['-I', '-S', '-c'] and args[3].startswith('import subprocess,sys\n')
    if exe == sys.executable and '-c' in args:
        if len(args) <= args.index('-c') + 1:
            return False
        return case in (PROCESS_TREE if native else WORKERS) and args[:args.index('-c')] in (
            [], ['-B'], ['-X', 'utf8'], ['-B', '-X', 'utf8'])
    if native:
        return False
    if case == 'test_runner_outlives_a_killed_launcher_tree':   # 只允许结束测试自己启动的进程树
        return program == 'taskkill' and len(args) == 4 and args[:3] == ['/T', '/F', '/PID'] and args[3].isdigit()
    if case == 'test_launch_on_selected_port_reuses_only_current_preview':
        return (exe == sys.executable and args[:4] == ['-B', '-X', 'utf8', str(Path(__file__).resolve().parents[1] / '设计预览.py')]
                and args[4:] in ([], ['--ensure']) and private(env.get('COUNCIL_LIVE_HOME')))
    if case == 'test_trial_batch_resolves_the_script_from_its_own_directory':
        return (exe == os.environ['COMSPEC'] and args[:2] == ['/d', '/c'] and len(args) == 3
                and private(args[2]) and Path(args[2]).name == 'probe.cmd')
    if case in ('test_git_snapshot_changes_limit_and_language', 'test_git_shape_both_sides_and_read_only'):
        if (program != 'git' or '-C' not in args[:-1] or not private(args[args.index('-C') + 1])
                or env.get('GIT_OPTIONAL_LOCKS') != '0'):
            return False
        return next((a for a in args if not a.startswith('-') and '=' not in a and not os.path.isabs(a)), '') in {
            'log', 'status', 'diff', 'ls-files'}
    if case.startswith('InstallerSafetyTests.'):
        if program in ('pwsh', 'powershell'):
            return (len(args) == 4 and args[:3] == ['-NoProfile', '-NonInteractive', '-Command'] and private(env.get('J1_TEMP'))
                    and '$env:J1_INSTALLER' in args[3])
        if not private(args[-1]) or Path(args[-1]).name != 'mcp_server.py':
            return False
        if case.endswith('.test_uv_run_keeps_its_executable_and_wrapper_arguments'):
            return program == 'uv' and args[0] == 'run' and env.get('UV_OFFLINE') == '1'
        return exe == sys.executable and case.endswith(('.test_skills_resolve_inside_custom_client_homes',
                                                       '.test_migrated_python_registration_initializes_real_server'))
    if program not in ('pwsh', 'powershell') or args[0] != '-NoProfile':
        return False
    if case == 'test_powershell_shortcut_failure_keeps_the_old_entry_and_startup_uses_current_home':
        return ((args[1:4] == ['-ExecutionPolicy', 'Bypass', '-File'] and private(args[-1])
                 and Path(args[-1]).match('council-lnk-*.ps1')) or
                ('-Command' in args and 'WScript.Shell' in args[-1] and private(env.get('COUNCIL_LINK'))))
    watch = str(Path(__file__).resolve().parents[1] / 'watch.ps1')
    if case == 'test_watch_defaults_before_first_json':
        return '-Command' in args and env.get('WATCH_FIXTURE') == watch
    return (case == 'test_watch_window_exits_with_the_record_outcome' and len(args) == 8 and args[1:4] == ['-File', watch, '-Dir']
            and private(args[4]) and args[5:] == ['-NoPause', '-PythonPath', sys.executable])
