import json
import http.server
import os
import socket
import subprocess
import tempfile
import threading
import urllib.request
import unittest
from pathlib import Path
from unittest.mock import patch

import council as C


class RemoteForwardingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.dns = 'panel.example.test'
        self.host = self.dns + ':443'
        self.port = 19011
        self.changes = []
        self.serve = {}
        for p in (patch.multiple(C, REMOTE_FILE=str(root / 'remote.json'), SERVER_FILE=str(root / 'server.json'),
                                 _RC={'t': 0, 'v': {}}, panel_url=lambda **kw: None, _panel_identity=lambda server: True,
                                 tailscale_status=lambda: {'dns': self.dns, 'owner': 'reader', 'exe': 'test-ts'},
                                 tailscale_exe=lambda: 'test-ts', detect_stale_clients=lambda: []),
                  patch.object(C.subprocess, 'run', side_effect=self.cli)):
            p.start()
            self.addCleanup(p.stop)
        C.wjson(C.SERVER_FILE, {'port': self.port, 'code': C.LOADED_CODE})

    def cli(self, argv, **kwargs):
        self.assertEqual(argv[:2], ['test-ts', 'serve'])
        args = argv[2:]
        if args == ['status', '--json']:
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.serve).encode(), b'')
        self.changes.append(args)
        if args == ['--https=443', '--set-path=/', 'off']:
            del self.serve['Web'][self.host]['Handlers']['/']
            if not self.serve['Web'][self.host]['Handlers']:
                del self.serve['Web'][self.host]
                del self.serve['TCP']['443']
        else:
            self.assertEqual(args, ['--bg', '--https=443', '--set-path=/', f'http://127.0.0.1:{self.port}'])
            self.serve = {'TCP': {'443': {'HTTPS': True}}, 'Web': {self.host: {'Handlers': {'/': {'Proxy': args[-1]}}}}}
        return subprocess.CompletedProcess(argv, 0, b'', b'')

    def test_revoke_rotate_and_preserve_other_mounts(self):
        C.remote_on()
        token = C.remote_cfg(True)['token']
        self.assertTrue(token)
        C.remote_on()
        self.assertEqual(C.remote_cfg(True)['token'], token)
        self.serve['Web'][self.host]['Handlers']['/docs'] = {'Text': 'another app'}
        C.remote_off()
        self.assertNotIn('token', C.remote_cfg(True))
        self.assertEqual(self.serve['Web'][self.host]['Handlers'], {'/docs': {'Text': 'another app'}})
        self.assertEqual(len(self.changes), 2)
        self.serve = {}  # 另一个应用自行关闭了它的监听器
        C.remote_on()
        self.assertNotEqual(C.remote_cfg(True)['token'], token)

    def test_foreign_mapping_is_never_modified_even_if_port_or_target_matches(self):
        for self.serve in (
                {'TCP': {'443': {'TCPForward': 'localhost:9'}}},
                {'Foreground': {'session': {'TCP': {'443': {'HTTPS': True}}}}},
                {'TCP': {'443': {'HTTPS': True}}, 'Web': {self.host: {'Handlers': {'/': {'Proxy': f'http://127.0.0.1:{self.port}'}}}}}):
            with self.subTest(config=self.serve):
                with self.assertRaises(C.CouncilError):
                    C.remote_on()
                C.remote_off()
                self.assertFalse(self.changes)
        C.wjson(C.REMOTE_FILE, {'enabled': True, 'dns': self.dns, 'port': self.port + 1, 'token': 'old'})
        C.remote_off()
        self.assertNotIn('token', C.remote_cfg(True))
        self.assertFalse(self.changes)

    def test_failed_status_persistence_or_identity_cannot_enable_forwarding(self):
        for ctx in (patch.object(C, '_panel_identity', return_value=False),
                    patch.object(C, '_serve_command', return_value=b'invalid json'),
                    patch.object(C, 'wjson', return_value=False)):
            with ctx, self.assertRaises(C.CouncilError):
                C.remote_on()
            self.assertFalse(self.changes)
        C.remote_on()
        with patch.object(C, '_serve_command', side_effect=C.CouncilError('offline')), self.assertRaises(C.CouncilError):
            C.remote_off()
        rc = C.remote_cfg(True)
        self.assertFalse(rc['enabled'])
        self.assertNotIn('token', rc)
        self.assertTrue(rc['pending'])
        C.remote_off()
        self.assertFalse(C.remote_cfg(True)['pending'])

    def test_fixed_port_conflict_retires_only_own_forward_and_serves_locally(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            self.port = occupied.getsockname()[1]
            C.wjson(C.SERVER_FILE, {'port': self.port, 'code': C.LOADED_CODE})
            C.remote_on()
            Path(C.SERVER_FILE).unlink()
            def listen(server):
                self.assertNotEqual(server.server_port, self.port)
                self.assertEqual(C.remote_info()['state'], 'lost')
                self.assertNotIn('443', self.serve['TCP'])
            with patch.object(http.server.ThreadingHTTPServer, 'serve_forever', listen), patch.object(C, 'write_panel'), patch.object(C, 'write_index'):
                C.serve_panel(port=0)
        self.assertFalse(Path(C.SERVER_FILE).exists())
        self.assertTrue(C.remote_cfg(True)['enabled'])

    def test_revoke_owned_forwarding_even_if_registration_file_is_locked(self):
        C.remote_on()
        old = C.remote_cfg(True)['token']
        with patch.object(C, 'wjson', return_value=False), self.assertRaises(C.CouncilError):
            C.remote_off()
        self.assertNotIn('443', self.serve['TCP'])
        C.remote_on()
        self.assertNotEqual(C.remote_cfg(True)['token'], old)

    def test_activation_rolls_back_when_final_save_fails(self):
        save = C.wjson
        with patch.object(C, 'wjson', side_effect=lambda p, rc: False if rc.get('enabled') else save(p, rc)):
            with self.assertRaises(C.CouncilError):
                C.remote_on()
        self.assertNotIn('443', self.serve['TCP'])
        self.assertFalse(C.remote_cfg(True)['pending'])
        self.assertNotIn('token', C.remote_cfg(True))

    def test_interrupted_loop_keeps_listener_until_forwarding_is_retired(self):
        Path(C.SERVER_FILE).unlink()
        ports = []
        suspend = C._suspend_remote
        def listen(server):
            port = server.socket.getsockname()[1]
            ports.append(port)
            if len(ports) == 1:
                self.port = port
                C.remote_on()
                raise KeyboardInterrupt
            self.assertEqual(len(ports), 2)
            self.assertFalse(C.rjson(C.SERVER_FILE).get('stopping'))
            self.assertIn('443', self.serve['TCP'])
        def revoke(rc):
            if len(ports) == 1:
                raise C.CouncilError('offline')
            return suspend(rc)
        with patch.object(http.server.ThreadingHTTPServer, 'serve_forever', listen), \
                patch.object(C, '_suspend_remote', side_effect=revoke), patch.object(C, 'write_panel'), \
                patch.object(C, 'write_index'), self.assertRaises(KeyboardInterrupt):
            C.serve_panel(port=0)
        self.assertEqual(ports, [self.port, self.port])
        self.assertFalse(Path(C.SERVER_FILE).exists())
        self.assertNotIn('443', self.serve['TCP'])

    def test_quit_and_upgrade_restore_the_original_link_and_verify_the_mapping(self):
        Path(C.SERVER_FILE).unlink()
        for run in range(2):
            ready = threading.Event()
            def capture(server):
                self.port = server.server_port
                ready.set()
            with patch.object(C, 'write_panel'), patch.object(C, 'write_index'):
                thread = threading.Thread(target=C.serve_panel, kwargs={'port': 0, 'on_ready': capture}, daemon=True)
                thread.start()
                self.assertTrue(ready.wait(8))
                if run == 0:
                    expected = C.remote_on()['key_url']
                    # v2.5 登记格式不含 suspended 或 pending。
                    C._save_remote({k: v for k, v in C.remote_cfg(True).items() if k in ('enabled', 'dns', 'owner', 'token', 'port', 'since')})
                else:
                    self.assertEqual((C.remote_info()['state'], C.remote_info()['key_url']), ('active', expected))
                req = urllib.request.Request(f'http://127.0.0.1:{self.port}/api/quit', data=b'{}', headers={'X-Council': '1'})
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as reply:
                    self.assertEqual(reply.status, 200)
                thread.join(8)
                self.assertFalse(thread.is_alive())
            rc = C.remote_cfg(True)
            self.assertTrue(rc['enabled'] and rc['suspended'])
            self.assertTrue(expected.endswith(rc['token']))
            self.assertNotIn('443', self.serve['TCP'])
        self.assertEqual(len(self.changes), 4)

    def test_offline_tailscale_never_blocks_quit_or_upgrade(self):
        Path(C.SERVER_FILE).unlink()
        ready = threading.Event()
        def capture(server):
            self.port = server.server_port
            ready.set()
        with patch.object(C, 'write_panel'), patch.object(C, 'write_index'):
            thread = threading.Thread(target=C.serve_panel, kwargs={'port': 0, 'on_ready': capture}, daemon=True)
            thread.start()
            self.assertTrue(ready.wait(8))
            C.remote_on()
            before, changes = C.remote_cfg(True), list(self.changes)
            with patch.object(C, 'tailscale_status', side_effect=C.CouncilError('Tailscale NoState')):
                req = urllib.request.Request(f'http://127.0.0.1:{self.port}/api/quit', data=b'{}', headers={'X-Council': '1'})
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as reply:
                    self.assertEqual(reply.status, 200)
                thread.join(8)
                self.assertFalse(thread.is_alive())
                # 已经在跑的旧版服务拒绝退出时，也能直接换掉。
                with patch.object(C, '_panel_identity', return_value=True), patch.object(C, 'pid_alive', return_value=False),                         patch.object(C, 'ag_port_open', return_value=False), patch.object(C.os, 'kill') as terminate:
                    self.assertTrue(C.stop_panel_server({'port': self.port, 'pid': os.getpid() + 1}))
                    terminate.assert_called_once()
        self.assertEqual((C.remote_cfg(True), self.changes), (before, changes))   # 登记、口令和转发都没动

    def test_external_reset_stays_lost_across_restart_until_explicit_restore(self):
        with socket.socket() as available:
            available.bind(('127.0.0.1', 0))
            self.port = available.getsockname()[1]
        C.wjson(C.SERVER_FILE, {'port': self.port, 'code': C.LOADED_CODE})
        original = C.remote_on()['key_url']
        rc = C.remote_cfg(True)
        self.serve = {}
        C._suspend_remote(rc)
        self.assertFalse(C.remote_cfg(True).get('suspended'))
        self.assertEqual(C.remote_info()['state'], 'lost')
        before = list(self.changes)
        Path(C.SERVER_FILE).unlink()
        ports = []
        with patch.object(http.server.ThreadingHTTPServer, 'serve_forever', lambda server: ports.append(server.server_port)), \
                patch.object(C, 'write_panel'), patch.object(C, 'write_index'):
            C.serve_panel(port=0)
        self.assertEqual(ports, [self.port])
        self.assertEqual(self.changes, before)
        self.assertEqual(C.remote_info()['state'], 'lost')
        C.wjson(C.SERVER_FILE, {'port': self.port, 'code': C.LOADED_CODE})
        self.assertEqual(C.remote_on()['key_url'], original)

    def test_foreign_root_and_changed_owner_cannot_be_resumed(self):
        C.remote_on()
        rc = C.remote_cfg(True)
        C._suspend_remote(rc)
        suspended = C.remote_cfg(True)
        ts = C.tailscale_status()
        with self.assertRaises(C.CouncilError):
            C._publish_remote(suspended, dict(ts, owner='other'), self.port)
        self.serve = {'TCP': {'443': {'TCPForward': 'localhost:9'}}}
        before = list(self.changes)
        with self.assertRaises(C.CouncilError):
            C._publish_remote(suspended, ts, self.port)
        self.assertEqual(self.changes, before)
        self.assertEqual(C.remote_cfg(True), suspended)

    def test_failed_quit_cannot_force_close_a_registered_forwarded_port(self):
        C.wjson(C.REMOTE_FILE, {'port': self.port, 'pending': True})
        with patch.object(C.urllib.request, 'build_opener') as opener, \
                patch.object(C.os, 'kill') as terminate:
            opener.return_value.open.side_effect = OSError('offline')
            self.assertFalse(C.stop_panel_server({'port': self.port, 'pid': os.getpid() + 1}))
            terminate.assert_not_called()


    def test_activation_link_from_timeout_stdout_and_failed_process(self):
        link = b'https://login.tailscale.com/f/serve?node=fixture'
        cli = self.cli
        for failure in (subprocess.CompletedProcess([],1,b'Enable Serve at '+link,b'failed'),
                        subprocess.TimeoutExpired([],45,output=b'Enable Serve at '+link)):
            def runner(args,**kwargs):
                if '--bg' in args:
                    if isinstance(failure, Exception):
                        raise failure
                    return failure
                return cli(args,**kwargs)
            with self.subTest(failure=failure), patch.object(C.subprocess,'run',side_effect=runner):
                with self.assertRaisesRegex(C.CouncilError,'Enable') as error:
                    C.remote_on()
                self.assertIn(link.decode(),str(error.exception))
                self.assertFalse(C.remote_cfg(True).get('enabled'))

    def test_offline_status_and_off_revoke_locally_then_cleanup(self):
        import contextlib
        import io
        C.remote_on()
        out=io.StringIO()
        with patch.object(C,'tailscale_status',side_effect=C.CouncilError('Tailscale 没有连上')),contextlib.redirect_stdout(out):
            self.assertEqual(C.main(['remote','status']),0)
            self.assertIn('没有连上',out.getvalue())
            self.assertNotIn('没有开启',out.getvalue())
            self.assertEqual(C.main(['remote','off']),0)
            self.assertTrue(C.remote_cfg(True)['pending'])
            self.assertNotIn('token',C.remote_cfg(True))
        C.remote_off()
        self.assertFalse(C.remote_cfg(True)['pending'])
        self.assertNotIn('443',self.serve['TCP'])

if __name__ == '__main__':
    unittest.main()
