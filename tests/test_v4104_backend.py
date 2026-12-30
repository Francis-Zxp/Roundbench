"""v4.10.4 后端回归。临时目录、假引擎和模拟网络。"""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from _integration import integration
from unittest.mock import Mock, patch
import urllib.parse
import zipfile

from test_seen import CouncilEnv
import council as C
import mcp_server as MCP

real_ensure_taskbar = C.ensure_taskbar


class BackendTests(CouncilEnv, unittest.TestCase):
    def enter(self, p):
        p.start()
        self.addCleanup(p.stop)

    def setUp(self):
        self.setUpEnv()
        self.cfg = self.root / 'config.json'
        self.cfg.write_text('{"_model_defaults":"auto"}', encoding='utf-8')
        self.enter(patch.dict(os.environ, CODEX_HOME=str(self.root / 'codex'), CLAUDE_CONFIG_DIR=str(self.root / 'claude')))
        self.enter(patch.multiple(C, HOME=str(self.root), CFG_PATH=str(self.cfg), WIN_DIR=str(self.root / 'windows'),
                                 AG_DIR=str(self.root / 'ag'), PANEL_STATE=str(self.root / 'state.json'), PANEL_ON=False, DEPTH=0, codex_weekly_used=lambda: None,
                                 codex_quota=lambda: None, **{k: Mock(side_effect=AssertionError(k)) for k in (
                                     'launch_codex', 'launch_antigravity', 'handoff_to', 'call_codex', 'call_claude',
                                     'call_antigravity', 'ag_rpc', '_get_json', 'tailscale_exe', 'tailscale_status',
                                     '_serve_command')}))
        self.enter(patch.object(C.subprocess, 'Popen', side_effect=AssertionError('external process')))

    def test_reference_section_stops_before_private_notes(self):
        paper = 'Kim (2020). Indoor Air Quality in Schools.'
        for boundary in ('#### 待办', '###### Notes', '**附录：内部**', '__Notes__', '【附件】', '---', '附录：', '[Notes]', '附录：项目备注', 'Appendix A', '二、内部备注'):
            text = f'【参考文献】\n- {paper}\nProject Falcon is internal only.\n\n{boundary}\nLee (2021). Private draft.'
            with self.subTest(boundary=boundary):
                self.assertEqual(C.extract_refs([text]), [paper])
        self.assertFalse(C.extract_refs(['请查【参考文献】\n' + paper]))
        for private in ('Budget estimates for 2026. Private figures.', '内部项目调整计划，2026，暂不公开', '10.1234/'):
            self.assertFalse(C.extract_refs(['【参考文献】\n' + private]))
        self.assertEqual(C.extract_refs(['【参考文献】\n10.1234/abc']), ['10.1234/abc'])
        self.assertEqual(C.extract_refs(['**【参考文献】**\n- 10.1234/x\nKim, 2021, Title of paper, Journal']),
                         ['10.1234/x', 'Kim, 2021, Title of paper, Journal'])

    def test_project_preserves_topic_with_deleted_member(self):
        name = C.ensure_topic('shared')
        key = C.thread_key(name)
        jp, _, _ = C.thread_paths(name)
        rid = self.record('only-A', thread=name, origin={'app': 'test', 'title': 'A'})
        C.save_topic(jp, dict(C.require_topic(jp), turns=[{'id': rid}, {'id': 'gone-B', 'answer': 'only copy'}]))
        opts = dict(permanent=True, dry_run=True, purge=False)
        result = C.delete_items(projects=['test|A'], **opts)
        self.assertEqual((result['records'], result['topics']), (1, 0))
        self.assertEqual(C.delete_items(topics=[key], **opts)['topic_keys'], [key])
        for legacy in ({}, {'turns': [{'id': rid}], 'legacy_bytes': 128}):
            C.save_topic(jp, dict(name=name, sessions={}, **legacy))
            self.assertEqual(C.delete_items(projects=['test|A'], **opts)['topics'], 0)
        C.save_topic(jp, dict(name=name, sessions={}, turns=[{'id': rid}]))
        self.assertEqual(C.delete_items(projects=['test|A'], **opts)['topics'], 1)

    def test_invalid_keep_lists_block_cleanup_and_overwrite(self):
        for key in C.KEEP_KINDS.values():
            for bad in ('id', [{}], None, 123, ['id', False], ['  ']):
                data = {key: bad}
                C.save_json(C.KEEP_FILE, data)
                with self.subTest(key=key, bad=bad):
                    with self.assertRaises(C.CouncilError):
                        C.delete_items(dry_run=True, purge=False, force=True)
                    with self.assertRaises(C.CouncilError):
                        C.set_keep('record', 'other', True)
                    self.assertEqual(C.rjson(C.KEEP_FILE), data)
                    self.assertEqual(C.keep_state()[key], ['id'] if bad == ['id', False] else [])

    def codex_rows(self):
        rows = [C.capability('first', 'First', ['low', 'medium', 'high', 'max', 'ultra', 'persistent']),
                C.capability('previous', 'Previous', ['low', 'medium', 'high', 'max', 'ultra'])]
        self.enter(patch.object(C, 'model_capabilities', return_value=rows))
        return rows

    def test_catalog_priority_and_native_efforts(self):
        cache = Path(os.environ['CODEX_HOME']) / 'models_cache.json'
        cache.parent.mkdir()
        C.save_json(cache, {'models': [
            dict(slug='previous', visibility='list', priority=2, supported_reasoning_levels=[dict(effort='high')]),
            dict(slug='flagship', visibility='list', priority=1, supported_reasoning_levels=[dict(effort='persistent'), dict(effort='max')]),
            dict(slug='hidden', visibility='hide', priority=0)]})
        rows = C.model_capabilities('codex')
        self.assertEqual([r['id'] for r in rows], ['flagship', 'previous'])
        self.assertEqual(set(rows[0]['efforts']), {'persistent', 'max'})
        self.assertEqual(C.auto_choice('codex', {'role': 'moderator'}, C.load_cfg(), {})[:2], ('flagship', 'max'))

    def test_flagship_tracks_first_row_and_respects_overrides(self):
        rows = self.codex_rows() + [C.capability('gpt-6-astra', 'Old', ['max'])]
        cfg = C.load_cfg()
        self.assertEqual(cfg['codex']['strong_model'], 'auto')
        for job in ({'prompt': '审查代码'}, {'role': 'moderator'}):
            self.assertEqual(C._model_choice('codex', job, cfg, {}, rows)['model'], 'first')
        cfg['codex'].update(model='previous')
        strong = C.Participant('codex', cfg, strong=True).selected({'prompt': '翻译'}, cfg, {})
        self.assertEqual(strong['model'], 'first')
        self.assertNotIn(strong['effort'], ('ultra', 'persistent'))
        cfg['codex']['strong_model'] = 'previous'
        self.assertEqual(C.auto_choice('codex', {'role': 'moderator'}, cfg, {})[0], 'previous')

    def test_special_effort_permission_and_downgrade(self):
        rows = self.codex_rows()
        self.assertIsNone(C.nearest_effort('high', C.capability('x', 'x', ['persistent', 'ultra', 'future']), True))
        self.assertIsNone(C.nearest_effort('high', C.capability('x', 'x', ['ultra', 'persistent'])))
        cfg = C.load_cfg()
        choice = C._model_choice('codex', {'target': {'model': 'previous', 'effort': 'persistent'}}, cfg, {}, rows)
        self.assertEqual(choice['effort'], 'max')
        for lang, term in zip(('zh', 'en', 'ko'), ('持续执行', 'Persistent', '지속 실행')):
            self.assertIn(term, choice['choice_i18n'][lang])

    def test_settings_validate_both_routes_and_merged_pair(self):
        self.codex_rows()
        for patch_data in (dict(model='previous', effort='persistent'), dict(model='auto', strong_model='previous', effort='persistent'),
                           dict(strong_effort='persistent', strong_model='previous')):
            with self.assertRaises(C.CouncilError):
                C._write_settings_patch({'codex': patch_data})
        C._write_settings_patch({'codex': dict(model='first', effort='persistent')})
        with self.assertRaises(C.CouncilError):
            C._write_settings_patch({'codex': dict(model='previous')})
        self.assertEqual(C.load_cfg()['codex']['model'], 'first')

    def test_settings_unlisted_models_allow_only_known_efforts(self):
        with patch.object(C, 'ag_rpc', side_effect=C.CouncilError('offline')):
            for engine, model, effort in [('antigravity', 'gemini-4-argon', 'medium'),
                                          ('claude', 'opus[1m]', 'xhigh'), ('codex', 'custom', 'persistent')]:
                with self.subTest(engine=engine):
                    C._write_settings_patch({engine: dict(model=model, effort=effort)})
                    self.assertEqual(C.rjson(self.cfg)[engine], dict(model=model, effort=effort))
                    with self.assertRaises(C.CouncilError):
                        C._write_settings_patch({engine: dict(effort='unknown')})
                    self.assertEqual(C.load_cfg()[engine]['effort'], effort)
            with self.assertRaises(C.CouncilError):
                C._write_settings_patch({'claude': dict(model='opus', effort='ultra')})
            C._write_settings_patch({'codex': dict(model='auto', effort='high', strong_model='custom')})
            with self.assertRaises(C.CouncilError):
                C._write_settings_patch({'codex': dict(effort='persistent')})

    def test_settings_catalog_rpc_outside_config_lock(self):
        C.write_cfg({'panel': {'lang': 'en'}})
        lock = os.path.normcase(os.path.realpath(C.CFG_PATH) + '.lock')
        def catalog(*args, **kwargs):
            self.assertNotIn(lock, getattr(C._HELD_LOCKS, 'paths', ()))
            C.write_cfg({'panel': {'lang': 'ko'}})  # 模拟等待模型表时另一次保存。
            return {'clientModelConfigs': [{'label': 'Fixture (High)'}]}
        with patch.object(C, 'ag_rpc', side_effect=catalog) as rpc, patch.object(C, 'write_panel'):
            current = C.save_settings({'antigravity': dict(model='fixture', effort='high')})
            self.assertEqual(current['antigravity']['effort'], 'high')
            self.assertEqual(current['panel']['lang'], 'ko')
            with self.assertRaises(C.CouncilError):
                C.save_settings({'antigravity': dict(effort='low')})
            rpc.assert_called_once()
            self.assertEqual(C.load_cfg()['antigravity']['effort'], 'high')

    def test_long_effort_actual_timeout_in_result(self):
        self.codex_rows()
        for effort, seconds in (('ultra', 3600), ('persistent', 7200)):
            d = C.create_ask_job('codex', 'q', model='first', effort=effort)
            with patch.object(C, 'call_codex', return_value={'text': 'answer'}) as ask:
                C.run_job(d)
            self.assertEqual(ask.call_args.args[7], seconds)
            self.assertIn(str(seconds), C.result_text(d))

    def test_corrupt_new_config_preserves_auto(self):
        self.cfg.write_bytes(b'{')
        self.assertEqual(C.load_cfg()['codex']['effort'], 'auto')
        self.assertEqual(C.rjson(self.cfg)['_model_defaults'], 'auto')

    def test_fileless_history_io_error_keeps_implicit_presets(self):
        self.cfg.unlink()
        with patch.object(C, '_record_names', side_effect=PermissionError):
            self.assertTrue(C._fileless_history(self.cfg))
            C.write_cfg({'panel': {'lang': 'ko'}})
        self.assertNotIn('_model_defaults', C.rjson(self.cfg))
        self.assertEqual(C.load_cfg()['codex']['model'], C._LEGACY_PRESETS['codex']['model'])

    def test_corrupt_config_uses_marker_or_history_without_valid_backup(self):
        self.record('old')
        backup = self.root / 'config.json.bak'
        for bad, expected in [(b'{"panel":', None), (b'\xff"_model_defaults":', 'auto')]:
            for bak in (None, b'[]'):
                with self.subTest(bad=bad, bak=bak):
                    if bak is None:
                        backup.unlink(missing_ok=True)
                    else:
                        backup.write_bytes(bak)
                    self.cfg.write_bytes(bad)
                    model = C.load_cfg()['codex']['model']
                    self.assertEqual(model, expected or C._LEGACY_PRESETS['codex']['model'])
                    self.assertEqual(C.rjson(self.cfg).get('_model_defaults'), expected)
        for saved in (b'{}', b'{"panel":{"lang":"en"}}'):
            self.cfg.write_bytes(b'{"_model_defaults":')
            backup.write_bytes(saved)
            self.assertEqual(C.load_cfg()['codex']['model'], C._LEGACY_PRESETS['codex']['model'])
            self.assertEqual(C.rjson(self.cfg), json.loads(saved))

    def test_panel_ask_keeps_overrides_rejects_unsupported_fields(self):
        body = dict(target='codex', prompt='review', model='first', effort='low')
        self.codex_rows()
        with patch.object(C, 'spawn_runner'), patch.object(C, 'write_index'):
            result = C._panel_action('/api/ask', body, body.get)
            target = C.rjson(self.records / result['id'] / 'job.json')['target']
            self.assertEqual((target['model'], target['effort']), ('first', 'low'))
            for extra in ({'strong': True}, {'effort': False}, {'model': ['first']}, {'files': ['x']}):
                with self.assertRaises(C.CouncilError):
                    C._panel_action('/api/ask', dict(body, **extra), body.get)

    def test_stance_and_stats_agree_on_complete_sentences(self):
        for value, expected in [('无实质分歧，第二点我不认可。', None), ('无实质分歧。\n不过我反对第二点', None),
                                ('已无实质分歧', 'agree'), ('基本无实质分歧', 'agree'),
                                ('无实质分歧，只是表述上略有差异', 'agree'), ('仍有分歧，主要在证据', 'challenge'),
                                ('仍有分歧（样本量）', 'challenge'), ('无实质分歧，但第三点存疑', None),
                                ('无实质分歧。\n### 不过我反对第二点', None),
                                ('仍有分歧：无', None), ('没有实质分歧', 'agree')]:
            text = '【分歧状态】' + value
            with self.subTest(value=value):
                self.assertEqual(C.disagreement(text), expected)
                self.assertEqual(C._stats_ds(text), {'agree': 0, 'challenge': 1, None: 2}[expected])

    def test_stance_and_stats_accept_reference_tails(self):
        base = '五、【分歧状态】无实质分歧\n'
        for tail in ('\n---\n\n【参考文献】\n无', '参考文献：无', '**参考文献**：无', '以上。',
                     '***\n【参考文献】关于争议的研究', '参考文献: Smith, 2024', '谢谢。\n以上。'):
            with self.subTest(tail=tail):
                self.assertEqual(C.disagreement(base + tail), 'agree')
                self.assertEqual(C._stats_ds(base + tail), 0)
        self.assertEqual(C.disagreement('【分歧状态】\n---\n***\n无实质分歧'), 'agree')
        for tail in ('以上。\n---\n第二点我不认可。', '***\n\n可是样本量不足。', '补充说明\n**仍有异议**'):
            with self.subTest(tail=tail):
                self.assertIsNone(C.disagreement(base + tail))
                self.assertEqual(C._stats_ds(base + tail), 2)

    def test_ctrl_c_and_verification_resume_without_rebilling(self):
        d = C.create_debate_job('resume', rounds=0, a='mock', b='mock', moderator='mock', verify=True)
        calls = []
        def answer(p, prompt, **kw):
            calls.append(kw.get('persist'))
            if kw.get('persist') is False:
                if calls.count(False) == 1:
                    raise KeyboardInterrupt
                return {'text': 'saved summary'}
            return {'text': '【参考文献】\n- 10.1234/xyz'}
        with patch.object(C.Participant, 'ask', answer), patch.object(C, 'verify_refs_md', side_effect=[KeyboardInterrupt, 'verified']):
            for stage in ('summary', 'verify'):
                with self.assertRaises(KeyboardInterrupt):
                    C.run_job(d)
                st = C.read_job_status(d)
                self.assertEqual(st['progress_detail']['stage'], stage)
                self.assertIn('council resume', C.result_text(d))
            before = Path(d, 'transcript.md').read_bytes()
            with patch.object(C, '_cli_receipt') as receipt, patch.object(C, 'VERBOSE', False), patch('sys.stdout', io.StringIO()):
                self.assertEqual(C.main(['resume', Path(d).name]), 0)
                receipt.assert_called_once()
            self.assertEqual(before, Path(d, 'transcript.md').read_bytes())
            self.assertEqual(calls.count(False), 2)
            self.assertEqual(len(calls), 4)
            self.assertIn('saved summary', C.result_text(d))
            self.assertIn('verified', C.result_text(d))

    def test_resume_hint_requires_resumable_checkpoint(self):
        d = self.records / self.record('debate', kind='debate')
        exited = dict(state='running', stale_reason='exited', partial_round=0, partial_offset=0)
        for stage in ('partial', 'done', 'round', 'summary', 'verify'):
            st = dict(exited, progress_detail={'stage': stage})
            with self.subTest(stage=stage):
                self.assertEqual('council resume' in C.resume_hint(d, st), stage in ('round', 'partial', 'summary', 'verify'))
        for state in ('error', 'interrupted'):
            for offset in (None, -1, True, 0):
                st = dict(state=state, partial_round=0, partial_offset=offset)
                self.assertEqual(bool(C.resume_hint(d, st)), offset == 0)
        self.assertFalse(C.resume_hint(d, {'state': 'queued'}))
        ask = self.records / self.record('ask')
        self.assertFalse(C.resume_hint(ask, dict(state='error', partial_round=0, partial_offset=0)))

    def test_resume_hint_checks_legacy_round_without_mutating_status(self):
        d = self.records / self.record('legacy', kind='debate')
        st = dict(state='running', stale_reason='exited', progress_detail={'stage': 'round', 'round': 1})
        C.save_json(d / 'round-1.json', {'a': {'text': 'saved'}})
        self.assertFalse(C.resume_hint(d, st))
        (d / 'transcript.md').write_text('## 第 1 轮 · 质询\n', encoding='utf-8')
        self.assertIn('council resume legacy', C.resume_hint(d, st))
        self.assertNotIn('partial_round', st)
        self.assertNotIn('partial_offset', st)

    def test_resume_legacy_exited_verification_and_help(self):
        with patch('sys.stdout', io.StringIO()) as out, self.assertRaises(SystemExit):
            C.main(['--help'])
        self.assertIn('resume', out.getvalue())
        d = C.create_debate_job('resume', rounds=0, a='mock', b='mock', moderator='mock', verify=True)
        with patch.object(C.Participant, 'ask', return_value={'text': '【参考文献】\n10.1234/abc'}) as ask, \
                patch.object(C, 'verify_refs_md', side_effect=[KeyboardInterrupt, 'verified']):
            with self.assertRaises(KeyboardInterrupt):
                C.run_job(d)
            st = C.read_job_status(d)
            st.pop('summary_offset')
            st.pop('moderator_used')
            C.save_json(Path(d, 'status.json'), dict(st, state='running', pid=42))
            with patch.object(C, 'pid_alive', side_effect=lambda pid: pid != 42):
                C.run_job(d)
            self.assertEqual(ask.call_count, 3)
            self.assertIn('verified', C.result_text(d))

    def test_replaced_ag_session_rebuilds_cross_examination(self):
        self.enter(patch.object(C, 'ensure_ag_ready', return_value=({}, False)))
        rows = [C.capability('old', 'Old', ['high']), C.capability('new', 'New', ['high'])]
        old_caps = C.model_capabilities
        self.enter(patch.object(C, 'model_capabilities', side_effect=lambda engine: rows if engine == 'antigravity' else old_caps(engine)))
        file = self.root / 'source.txt'
        file.write_text('material excerpt', encoding='utf-8')
        d = C.create_debate_job('original question', rounds=1, a='mock', b='antigravity:old:high',
                                moderator='none', verify=False, files=[str(file)])
        prompts = []
        def answer(p, prompt, **kw):
            if p.engine == 'mock':
                return {'text': 'opponent'}
            prompts.append((p.session_id, prompt))
            if len(prompts) == 2:
                raise C.CouncilError('offline')
            p.session_id = 'session'
            return {'text': 'my statement'}
        with patch.object(C.Participant, 'ask', answer):
            with self.assertRaises(C.CouncilError):
                C.run_job(d)
            self.assertIn('council resume', C.result_text(d))
            rows.pop(0)
            C.run_job(d)
        self.assertIsNone(prompts[-1][0])
        for text in ('original question', 'material excerpt', 'my statement', 'opponent'):
            self.assertIn(text, prompts[-1][1])

    def test_moderator_after_failed_substitute(self):
        d = C.create_debate_job('summary', rounds=0, a='mock', b='mock', moderator='claude', verify=False)
        def answer(p, prompt, **kw):
            if p.engine == 'claude':
                raise C.CouncilError('offline')
            if p.engine == 'codex':
                raise KeyboardInterrupt
            return {'text': 'statement'}
        with patch.object(C.Participant, 'ask', answer), self.assertRaises(KeyboardInterrupt):
            C.run_job(d)
        self.assertEqual(C.read_job_status(d)['moderator_used']['engine'], 'codex')
        with patch.object(C.Participant, 'ask', return_value={'text': 'summary'}):
            C.run_job(d)
        self.assertEqual(C.read_job_status(d)['moderator_used']['engine'], 'claude')
        summary = C.job_summary(d, C.load_cfg())
        self.assertEqual(summary['moderator_engine'], 'claude')
        self.assertFalse(summary.get('moderator_note'))

    def test_exited_attempt_invalidates_previous_receipt(self):
        d = C.create_debate_job('x', rounds=0, a='mock', b='mock', moderator='mock', verify=False)
        C.set_status(d, state='running', pid=42, attempt_id='first', partial_round=0, partial_offset=1,
                     progress_detail={'stage': 'summary'}, fetched_at=123)
        with patch.object(C, 'pid_alive', return_value=False), patch.object(C, 'run_debate'):
            receipt = {'version': C.result_version(C.read_job_status(d))}
            C.run_job(d)
            st = C.read_job_status(d)
            self.assertEqual(st['stale_reason'], 'exited')
            self.assertFalse(C.receipt_matches(st, receipt))
            self.assertNotIn('fetched_at', st)

    def test_synchronous_cli_debate_acknowledges_printed_result(self):
        with patch.object(C, 'create_debate_job', return_value='fixture'), patch.object(C, 'run_job'), \
                patch.object(C, 'cli_origin'), patch.object(C, 'result_text', return_value='done'), \
                patch.object(C, '_cli_receipt') as receipt, patch.object(C, 'VERBOSE', False), patch('sys.stdout', io.StringIO()):
            self.assertEqual(C.main(['debate', 'q']), 0)
            receipt.assert_called_once_with('fixture')

    def test_doi_only_and_failed_reference_do_not_abort_batch(self):
        with patch.object(C, '_get_json', return_value={'title': 'Paper', 'publication_year': 2020}):
            verdict, _ = C.verify_ref('10.1234/id')
            self.assertEqual(C.verify_kind(verdict), 'verified')
            self.assertNotIn('相符', verdict)
        with patch.object(C, 'verify_ref', side_effect=[ValueError(), ('✅ 找到', 'Paper')]), patch.object(C.time, 'sleep'):
            md = C.verify_refs_md(['bad', 'good'])
            self.assertIn('未能核验', md)
            self.assertIn('Paper', md)

    def test_full_comma_title_and_balanced_doi(self):
        title = 'Learning, Teaching and Research in Higher Education'
        citation = f'Kim (2021). {title}.'
        paper = {'title': title, 'publication_year': 2021}
        with patch.object(C, '_get_json', return_value={'results': [dict(paper, title='Learning'), paper]}) as get:
            self.assertEqual(C.verify_kind(C.verify_ref(citation)[0]), 'verified')
            self.assertIn(title, urllib.parse.unquote(get.call_args.args[0]))
        with patch.object(C, '_get_json', return_value=paper) as get:
            for doi in ('10.1016/S0001-1234(02)00123-4', '10.0000/test', '10.0000/a(b)'):
                self.assertEqual(C.verify_kind(C.verify_ref(citation + ' (' + doi + ')。')[0]), 'verified')
                self.assertTrue(urllib.parse.unquote(get.call_args.args[0]).endswith(doi))

    def test_verdict_codes_stable_and_old_translations_readable(self):
        d = str(self.records / self.record('verify', state='running', kind='debate'))
        for lang, text in [('zh', '❓ 标题相近，年份不符'), ('en', '❓ Similar title, year differs'), ('ko', '❓ 유사한 제목, 연도 불일치')]:
            C.save_json(self.cfg, {'panel': {'lang': lang}})
            old = f'## 参考文献核验\n| # | 题名 | 核验结果 |\n|---|---|---|\n| 1 | abc | {text} |'
            self.assertEqual(C.stats_summary(old)['vr'], ['found_year'])
            with patch.object(C, '_get_json', return_value={'results': [{'title': 'Example Study', 'publication_year': 2019}]}), \
                    patch.object(C.time, 'sleep'):
                md = C.verify_refs_md(['Lee (2020). Example Study.'], d)
            self.assertEqual(C.read_job_status(d)['verify_codes'], ['found_year'])
            self.assertIn(text, md)
            self.assertEqual(C.stats_summary('## 参考文献核验\n' + md)['vr'], ['found_year'])

        Path(d, 'summary.md').write_text('## 参考文献核验\n' + md, encoding='utf-8')
        C.save_json(self.cfg, {'panel': {'lang': 'en'}})
        for shown in (C.result_text(d, dict(C.read_job_status(d), state='done')), C.record_view_js(d)):
            self.assertIn('❓ Similar title, year differs', shown)
            self.assertNotIn('유사한 제목', shown)
        self.assertIn('유사한 제목', Path(d, 'summary.md').read_text(encoding='utf-8'))

    def test_docx_only_visible_results_and_layout(self):
        path = self.root / 'zotero.docx'
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', '<w:document xmlns:w="urn:test"><w:p><w:r><w:instrText>' + 'ZOTERO' * 14000 +
                       '</w:instrText><w:t>Lee (2020)</w:t><w:tab/><w:t>结论</w:t><w:br/><w:t>next</w:t></w:r>'
                       '<w:del><w:r><w:t>hidden</w:t><w:tab/></w:r></w:del><w:r><w:delText>deleted</w:delText></w:r>'
                       '</w:p></w:document>')
        self.assertEqual(C.read_text_file(path, 80000), 'Lee (2020)\t结论\nnext\n')

    def test_docx_visible_equations_skip_deleted_math(self):
        path = self.root / 'math.docx'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('word/document.xml', '<w:document xmlns:w="urn:w" xmlns:m="urn:m"><w:p><w:r><w:t>结果</w:t></w:r>'
                       '<m:oMath><m:r><m:t>x</m:t></m:r><m:r><m:t>=42</m:t></m:r></m:oMath>'
                       '<w:del><m:t>old</m:t></w:del><w:moveFrom><m:t>hidden</m:t></w:moveFrom></w:p></w:document>')
        self.assertEqual(C.read_text_file(path, 1000), '结果x=42\n')

    def test_windows_text_encodings_and_ambiguity(self):
        path = self.root / 'data.csv'
        for enc, text in [('utf-16', '标题,Coffee'), ('utf-32', '제목,Coffee'), ('utf-8-sig', '正文'), ('utf-8', '한글')]:
            path.write_bytes(text.encode(enc))
            with self.subTest(enc=enc):
                self.assertEqual(C.read_text_file(path, 1000), text)
        for enc, text in [('utf-16-le', 'Title,Coffee'), ('gb18030', '丂'), ('gb18030', '正文')]:
            path.write_bytes(text.encode(enc))
            with self.subTest(text=text):
                decoded = C.read_text_file(path, 1000)
                self.assertTrue(decoded.startswith(text + '\n'))
                self.assertIn('编码可能有误', decoded)
        path.write_bytes(b'\xff\xff\xff')
        self.assertEqual(C.read_text_file(path, 1000).splitlines()[0], '\ufffd' * 3)

    def test_gb18030_citations_and_csv_keep_chinese(self):
        path = self.root / 'data.csv'
        for text in ('[1] 张三, 李四. 示例积木组件拼装方法[J]. 示例手册, 2019.',
                     '编号,姓名,性别,年级\n1,张三,男,大二', '你好', '车内空气质量', '材料', '研究报告', '环境'):
            path.write_bytes(text.encode('gb18030'))
            with self.subTest(text=text):
                decoded = C.read_text_file(path, 1000)
                self.assertEqual(decoded[:len(text)], text)
                note = decoded[len(text):]
                self.assertIn('GB18030', note)
                self.assertIn('编码可能有误', note)

    def test_cp949_threshold_counts_non_ascii_letters(self):
        path = self.root / 'data.csv'
        for text, korean in [('주제,한글', False), ('안녕하세요', False), ('A1,실내 공기질 연구 보고서', True),
                             ('ASCII,가나다라마바', True), ('가' * 19 + '漢', True), ('가' * 18 + '漢', False)]:
            raw = text.encode('cp949')
            path.write_bytes(raw)
            with self.subTest(text=text):
                body, _, note = C.read_text_file(path, 1000).partition('\n')
                self.assertEqual(body, text if korean else raw.decode('gb18030'))
                self.assertIn('CP949' if korean else 'GB18030', note)

    def test_attachment_notices_and_cp1252_job_snapshots(self):
        path = self.root / 'data.csv'
        raw = 'PM2.5 (µg/m³)'.encode('cp1252')
        expected = raw.decode('utf-8', errors='replace')
        path.write_bytes(raw)
        for d in (C.create_ask_job('mock', 'q', files=[path]),
                  C.create_debate_job('q', a='mock', b='mock', moderator='none', files=[path], verify=False)):
            materials = Path(d, 'materials.md').read_text(encoding='utf-8')
            self.assertIn(expected, materials)
            self.assertIn('UTF-8', materials)
        for lang, word in [('zh', '编码'), ('en', 'encoding'), ('ko', '인코딩')]:
            C.save_json(self.cfg, {'_model_defaults': 'auto', 'panel': {'lang': lang}})
            for data, enc in [('车内空气质量'.encode('gb18030'), 'GB18030'), ('실내 공기질 연구'.encode('cp949'), 'CP949'), (raw, 'UTF-8')]:
                path.write_bytes(data)
                with self.subTest(lang=lang, enc=enc):
                    body, note = C.read_text_file(path, 1000).rsplit('\n', 1)
                    self.assertIn(enc, note)
                    self.assertIn(word, note.lower())
                    if data == raw:
                        self.assertEqual(body, expected)

    def test_queue_progress_outlives_single_call_but_is_bounded(self):
        topic = C.ensure_topic('queue')
        jp, _, lp = C.thread_paths(topic)
        d = self.records / self.record('last', state='queued', thread=topic)
        C.save_json(jp + '.queue', {'jobs': ['one', 'two', d.name]})
        cfg = C.load_cfg()
        cfg['limits'].update(call_timeout_seconds=2, queue_timeout_seconds=8)
        with patch.object(C, 'job_status_readonly', return_value=dict(state='running', stale_reason='timeout')):
            with self.assertRaises(C.TopicBusy):
                C._pending_tickets([d.name], cfg, {})
        clock = [0.]
        def advance(seconds):
            clock[0] = round(clock[0] + seconds, 2)
        def ahead(tickets, *args):
            return ['one', 'two'] if clock[0] < 1.8 else ['two'] if clock[0] < 4.8 else []
        with patch.object(C.time, 'monotonic', lambda: clock[0]), patch.object(C.time, 'sleep', advance), \
                patch.object(C, 'job_status_readonly', lambda *a: dict(state='queued' if clock[0] < 4 else 'running', updated=str(clock[0]), pid=42)), \
                patch.object(C, '_pending_tickets', side_effect=ahead) as pending:
            with C.topic_turn(str(d), topic, jp, lp, cfg):
                self.assertGreaterEqual(clock[0], 4.8)
            clock[0] = 0.
            pending.side_effect = lambda *a: ['one']
            with self.assertRaises(C.TopicBusy), C.topic_turn(str(d), topic, jp, lp, cfg):
                self.fail('unexpected turn')
            self.assertEqual(clock[0], 8)

    def test_return_normalizes_windows_and_legacy_newlines(self):
        name = C.ensure_topic('return')
        jp, mp, _ = C.thread_paths(name)
        C.add_topic_note(name, 'A\r\nB\rC', 'test', request_id='return-1')
        info = C.require_topic(jp)
        self.assertEqual(info['notes'][0]['text'], 'A\nB\nC')
        request = dict(request_id='return-1', path='/api/bring', topic=name, state='pending')
        self.assertEqual(C._panel_evidence(request)['status'], 200)
        info['notes'][0]['text'] = 'A\r\nB\rC'
        C.save_topic(jp, info)
        old = Path(mp).read_bytes().replace(b'A\r\nB\r\nC', b'A\r\r\nB\rC')
        Path(mp).write_bytes(old)
        view = Path(jp).with_suffix('.view.js')
        view.write_text(view.read_text(encoding='utf8').replace(r'A\nB\nC', r'A\n\nB\nC'), encoding='utf8')
        self.assertEqual(C._panel_evidence(request)['status'], 200)
        self.assertEqual(C._panel_evidence(request, repair=True)['status'], 200)
        self.assertEqual(Path(mp).read_bytes().count(b'return:'), 1)
        self.assertIn(r'A\nB\nC', view.read_text(encoding='utf8'))
        info['notes'][0].pop('tagged', None)
        C.save_topic(jp, info)
        Path(mp).write_bytes(old.split(b'<!-- roundbench-return:')[0])
        self.assertEqual(C._panel_evidence(request, repair=True)['status'], 200)
        self.assertEqual(Path(mp).read_bytes().count(b'B\rC'), 1)
        self.assertEqual(Path(mp).read_bytes().count(b'<!-- roundbench-return:'), 1)
        self.assertEqual(Path(mp).read_text(encoding='utf8').count('带回'), 1)

    def test_latest_return_body_precedes_paths_and_cursor(self):
        turns = [dict(question='q' * 900, answer='a' * 3500) for _ in range(2)]
        note = dict(text='start' + 'b' * 4300 + '【结论改成B】', files=[str(i) + 'x' * 290 for i in range(22)])
        info = dict(notes=[note], turns=turns)
        history, cursor, _ = C.topic_preamble(info, 'codex', None, None)
        self.assertLessEqual(len(history), 8000)
        for word in ('start', '【结论改成B】', '节选'):
            self.assertIn(word, history)
        self.assertEqual(cursor, 0)
        full, cursor, _ = C.topic_preamble(info, 'codex', dict(id='session', notes_seen=cursor, turns_seen=2), None)
        self.assertIn(note['text'], full)
        self.assertEqual(cursor, 1)
        self.assertLessEqual(len(full), 8000)

    def test_handoff_requires_absolute_matching_installation(self):
        for path in ('mcp_server.py', str(self.root / 'other' / self.root.name / 'mcp_server.py')):
            self.assertFalse(C._server_is_ours({'args': [path]}))
        self.assertTrue(C._server_is_ours({'args': ['-u', str(self.root / 'x' / '..' / 'mcp_server.py')]}))

    def test_custom_codex_home_for_backfill_and_storage(self):
        home = Path(os.environ['CODEX_HOME'])
        (home / 'sessions').mkdir(parents=True)
        sid = '12345678-1234-4567-8abc-123456789012'
        (home / 'session_index.jsonl').write_text(json.dumps(dict(id=sid, thread_name='custom')), encoding='utf-8')
        rollout = home / 'sessions' / f'rollout-{sid}.jsonl'
        rollout.write_text(json.dumps(dict(type='session_meta', payload=dict(id=sid, cwd=C.WORK_DIR))), encoding='utf-8')
        self.assertEqual(C._codex_threads()[sid]['index_name'], 'custom')
        self.assertIn((str(rollout), sid), C._codex_files())
        self.assertIn(sid, C._codex_rollouts())

    def test_widget_birth_and_legacy_pid(self):
        widget = self.root / 'widget.json'
        row = dict(kind='widget', pid=11, birth='1234', app='')
        with patch.multiple(C, TASKBAR_STATE=str(widget), TASKBAR_PY=__file__, PANEL_STATE=str(self.root / 'panel.json'),
                            IS_WIN=True, PANEL_ON=True, _client_processes=lambda: [row], pid_birth=lambda pid: '1234',
                            pid_alive=lambda pid: True, launcher_command=lambda: ('fake', None)), \
                patch.object(C.subprocess, 'Popen') as start:
            for birth, running in [({'birth': '9999'}, False), ({'birth': '1234'}, True), ({}, True)]:
                start.reset_mock()
                C.save_json(widget, dict(pid=11, version='old', code='old', entry='old', **birth))
                self.assertTrue(real_ensure_taskbar())
                self.assertEqual(start.called, not running)
                self.assertEqual(bool(C.detect_stale_clients()), running)

    def test_damaged_client_cache_skips_only_bad_rows(self):
        row = dict(kind='mcp', pid=12, birth='1234', app='Test', version='old')
        with patch.multiple(C, PANEL_STATE=str(self.root / 'panel.json'), _client_processes=lambda: [], pid_birth=lambda pid: '1234'):
            rows = [dict(pid=11, kind='mcp'), None, dict(row, app=[]), row, row]
            self.assertEqual(C.stale_client_list({'stale_clients': rows}), [dict(kind='mcp', app='Test', version='old', n=2)])
            C.save_json(C.PANEL_STATE, {'mcp_clients': {'11': None, '12': dict(row, code='old', entry='old')}})
            self.assertEqual(C.detect_stale_clients(), [row])

    def test_mcp_checks_before_side_effects_and_boxes_paths(self):
        with patch.multiple(C, create_ask_job=Mock(return_value='ask'), create_debate_job=Mock(return_value='debate')), \
                patch.multiple(MCP, origin=lambda a: {}, start_job=lambda d: 'ticket', wait_done=lambda *a: ('', False)):
            for name, base, bad in [
                ('council_ask', {'target': 'codex', 'prompt': 'q'}, [('target', 'mock'), ('prompt', 1), ('thread', 3),
                    ('files', 1), ('dirs', ['path', False]), ('out_dir', 3), ('quote', 'bad')]),
                ('council_debate', {'question': 'q'}, [('rounds', v) for v in (True, False, 1.5, '2', -1, 5)] +
                    [(k, 2) for k in ('a', 'b', 'c', 'moderator', 'files', 'dirs', 'question')])]:
                for key, value in bad:
                    with self.subTest(key=key, value=value), self.assertRaises(C.CouncilError):
                        MCP.tool_call(name, {**base, key: value})
            C.create_ask_job.assert_not_called()
            C.create_debate_job.assert_not_called()
            MCP.tool_call('council_ask', dict(target='codex', prompt='q', files='one.txt', dirs='folder'))
            self.assertEqual(C.create_ask_job.call_args.args[2:4], (['one.txt'], ['folder']))

    def test_mcp_optional_nulls_are_omitted(self):
        for name, required in [('council_ask', dict(target='codex', prompt='q')), ('council_debate', dict(question='q')),
                               ('council_handoff', dict(brief='q')), ('council_result', {})]:
            props = next(t['inputSchema']['properties'] for t in MCP.TOOLS if t['name'] == name)
            args = dict.fromkeys(props)
            args.update(required)
            with self.subTest(name=name):
                self.assertEqual(MCP._validated_args(name, args), required)
                for key in required:
                    with self.assertRaises(C.CouncilError):
                        MCP._validated_args(name, dict(required, **{key: None}))

    def test_mcp_wait_seconds_uses_clamp(self):
        with patch.multiple(MCP, session_record=Mock(return_value='job'), wait_done=Mock(), origin=Mock(), start_job=Mock()), \
                patch.object(C, 'create_ask_job', return_value='job'):
            for value, expected in [('30', 30), (30.0, 30), (2.8, 2), ('999', MCP.MAX_WAIT), (-0.5, 0), (None, None)]:
                for name, args, default in [('council_result', {}, 0), ('council_ask', dict(target='codex', prompt='q'), 45)]:
                    with self.subTest(name=name, value=value):
                        MCP.tool_call(name, dict(args, wait_seconds=value))
                        self.assertEqual(MCP.wait_done.call_args.args[1], default if expected is None else expected)

    def test_mcp_template_aliases_before_enum(self):
        for alias, name in C.ALIASES.items():
            args = MCP._validated_args('council_debate', dict(question='q', template=alias))
            self.assertEqual(args['template'], name)
        with self.assertRaises(C.CouncilError):
            MCP._validated_args('council_debate', dict(question='q', template='other'))

    def test_mcp_null_params_and_non_call_methods(self):
        with patch.object(MCP, 'send') as send, patch.object(MCP, 'CLIENT', {}), patch.object(MCP, 'tools_with_models', return_value=[]):
            for method in ('initialize', 'tools/list', 'ping'):
                for params in (None, []):
                    with self.subTest(method=method, params=params):
                        send.reset_mock()
                        MCP.handle(dict(id=7, method=method, params=params))
                        self.assertIn('result', send.call_args.args[0])
            MCP.handle(dict(id=8, method='unknown', params=[]))
            self.assertEqual(send.call_args.args[0]['error']['code'], -32601)

    def test_malformed_mcp_params_reply_and_release_call(self):
        with patch.object(MCP, '_CALLS', {}), patch.object(MCP, 'send') as send:
            MCP.handle(dict(id=7, method='tools/call', params=[]))
            self.assertEqual(send.call_args.args[0]['error']['code'], -32602)
            self.assertFalse(MCP._CALLS)
            for params in ([], 'bad', None, {'name': 'council_list', 'arguments': []}):
                MCP._CALLS[7] = None
                MCP.handle_call(7, params)
                self.assertNotIn(7, MCP._CALLS)
                self.assertEqual(send.call_args.args[0]['error']['code'], -32602)
            send.side_effect = OSError('disconnected')
            MCP._CALLS[7] = None
            with self.assertRaises(OSError):
                MCP.handle_call(7, [])
            self.assertNotIn(7, MCP._CALLS)

    def test_translated_legacy_ask_progress_and_watch(self):
        d = self.records / self.record('ask')
        for lang, label, waiting, brand in [('en', 'Done', 'Waiting', 'Roundbench'), ('ko', '완료', '답변', '라운드벤치')]:
            C.save_json(self.cfg, {'panel': {'lang': lang}})
            C.set_status(str(d), progress='等待 Codex 回答')
            self.assertIn(waiting, C.status_text(str(d)))
            self.assertIn(waiting, C.result_text(str(d), dict(state='running', progress='等待 Codex 回答')))
            self.assertIn(waiting, C.record_view_js(str(d)))
            C.set_status(str(d), progress='完成')
            for text in (C.status_text(str(d)), C.list_text()):
                self.assertNotIn('完成', text)
                self.assertIn(label, text)
            with patch('sys.stdout', io.StringIO()) as out:
                self.assertEqual(C.main(['status', str(d), '--watch-json']), 0)
            watch = json.loads(out.getvalue())
            self.assertEqual(watch['progress'], label)
            self.assertEqual(watch['watch_ui']['brand'], brand)
            self.assertNotIn('会商完成', watch['watch_ui']['done'])

    def test_offline_remote_retries_with_backoff_and_rechecks_registration(self):
        import http.server
        class Server:
            def __init__(self, address, handler):
                self.server_port = address[1]
            def serve_forever(self):
                pass
            def server_close(self):
                pass

        def thread(target, **kwargs):
            return Mock(ident=None, start=target if target.__name__ == 'watchdog' else lambda: None)

        def tick(seconds):
            clock[0] += seconds
            if clock[0] == 120 and change:
                C._save_remote(dict(rc, **change))
            return clock[0] > 480

        def probe():
            probes.append(clock[0])
            if clock[0] < 150:
                raise C.CouncilError('offline')
            return {'dns': 'local.test', 'owner': 'fixture', 'exe': 'fake'}

        def publish(current, ts, port):
            self.assertEqual((current, port), (rc, rc['port']))
            C._save_remote(dict(rc, suspended=False))

        rc = dict(enabled=True, suspended=True, pending=False, token='fixture', port=19022, dns='local.test', owner='fixture')
        with patch.multiple(C, REMOTE_FILE=str(self.root / 'remote.json'), _RC={'t': 0, 'v': {}},
                            tailscale_status=probe, _server_registration=lambda: {}, _suspend_for_exit=Mock()), \
                patch.object(http.server, 'ThreadingHTTPServer', Server), patch.object(C.threading, 'Thread', thread), \
                patch.object(C.time, 'monotonic', lambda: clock[0]):
            for change in ({}, {'enabled': False}, {'token': 'different'}, {'owner': 'other'}):
                probes, clock = [], [0]
                C._save_remote(rc)
                event = Mock(wait=tick, is_set=lambda: False)
                with patch.object(C.threading, 'Event', return_value=event), patch.object(C, '_publish_remote', side_effect=publish) as send:
                    C.serve_panel(port=0)
                    self.assertEqual(probes, [0, 60] if change else [0, 60, 180])
                    self.assertEqual(send.call_count, 0 if change else 1)


class WatchTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('pwsh') or shutil.which('powershell'), '需 PowerShell')
    @integration
    def test_watch_defaults_before_first_json(self):
        ps = shutil.which('pwsh') or shutil.which('powershell')
        script = Path(__file__).resolve().parents[1] / 'watch.ps1'
        command = """
        function Get-FixtureStatus {}
        foreach ($lang in 'zh-CN','en-US','ko-KR') {
            [Globalization.CultureInfo]::CurrentUICulture = $lang
            . $env:WATCH_FIXTURE -Dir (Join-Path $env:TEMP 'watch-fixture') -PythonPath Get-FixtureStatus -NoPause
            Write-Output $ui.close
        }
        """
        result = subprocess.run([ps, '-NoProfile', '-NonInteractive', '-Command', command], creationflags=C.NO_WINDOW,
                                capture_output=True, encoding='utf-8', timeout=15, check=True, env=dict(os.environ, WATCH_FIXTURE=str(script)))
        for lang in ('zh', 'en', 'ko'):
            with patch.object(C, 'load_cfg', return_value={'panel': {'lang': lang}}):
                labels = C.watch_ui()
            self.assertIn(labels['brand'] + ' · watch-fixture', result.stdout)
            self.assertIn(labels['close'], result.stdout)


class MCPTargetAliases(unittest.TestCase):
    def test_engine_aliases_old_clients_used_still_pass_validation(self):
        import mcp_server as MCP
        for alias, name in (('gemini', 'antigravity'), ('Gemini', 'antigravity'), ('Claude', 'claude')):
            with self.subTest(alias=alias):
                self.assertEqual(MCP._validated_args('council_ask', {'target': alias, 'prompt': 'q'})['target'], name)
        with self.assertRaises(C.CouncilError):
            MCP._validated_args('council_ask', {'target': 'xyz', 'prompt': 'q'})
