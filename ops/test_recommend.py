"""只读发现、资产维护和批次的定向回归。无需容器或生产制品。"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import recommend as r

sys.path.insert(0, str(r.ROOT / 'ops/verification'))
import reconcile
import verify


class Discovery(unittest.TestCase):
    def report(self, *args, status=0):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(status, r.main(args), out.getvalue())
        return out.getvalue()

    def test_current_authorization_paths_have_runnable_entries(self):
        for source in ('server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java',
                       'ops/verification/plat_auth.py', 'ops/verification/wp05_reliability_queue.py'):
            out = self.report('--after', source)
            self.assertIn('plat_auth.py --it-repo', out)
            self.assertIn('wp05_reliability_http.py --queue', out)
            self.assertIn('未核对业务证据', out)

    def test_shared_browser_helper_is_not_a_missing_test_or_proof(self):
        path = 'web/tests/wp05-browser-base.mjs'
        out = self.report('--after', '--all-callers', path, status=1)
        for item in ('公共夹具', 'wh_browser.mjs', 'a22_browser.mjs', 'ux-grant-edit.mjs',
                     '已有引用，待核覆盖', 'page/inputs.sha256'):
            self.assertIn(item, out)
        self.assertNotIn('待定位或补测', out)
        self.assertIn('推荐器自测样本', out)
        self.assertNotIn('python3 -B ops/test_recommend.py', out)

    def test_history_is_separate_without_losing_callers(self):
        shared = 'web/tests/wp05-compat.mjs'
        daily = self.report(shared)
        self.assertIn('wp05_reliability_browser.py', daily)
        self.assertNotIn('wp05_compat.py', daily)
        self.assertIn('--all-callers', daily)
        full = self.report('--all-callers', shared)
        self.assertIn('历史专用', full)
        self.assertIn('wp05_compat.py', full)
        self.assertIn('wp05_reliability_browser.py', full)
        old = self.report('--after', 'ops/verification/t04_http.py', status=1)
        self.assertIn('14 项权限', old)
        self.assertIn('program.sha256', old)
        self.assertNotIn('verify.py batch', old)
        self.assertNotIn('program.sha256', self.report('ops/verification/warehouse.json'))

    def test_known_browser_launchers_and_batch_only(self):
        expected = {
            'web/tests/ux-layout.mjs': {'ux_browser.py', 'f019_s4_browser.py'},
            'web/tests/ux-r3-history.mjs': {'ux_r3_browser.py', 'f019_browser.py'},
            'web/tests/role02-browser.mjs': {'role02.py', 'f019_s4_versions.py', 'f019_s4_browser.py'},
            'ops/verification/f019_s4_pages.mjs': {'f019_s4_pages.py'},
            'ops/verification/wh_browser.mjs': {'wh_cases.py', 'reconcile.py'},
            'ops/verification/a22_browser.mjs': {'a22_cases.py'},
            'web/tests/ux-grant-edit.mjs': set(),
        }
        _, _, links, _ = r.discover(set(expected), dict(r.assets()))
        for path, drivers in expected.items():
            self.assertEqual(drivers, {Path(p).name for p in links[path] - {path}}, path)
        out = self.report('--after', 'web/tests/ux-grant-edit.mjs', status=1)
        self.assertIn('原批驱动', out)
        self.assertNotIn('ux_browser.py', out)
        cost = self.report('--after', 'ops/verification/f019_s4_web_cost.py', status=1)
        self.assertIn('原批驱动', cost)
        self.assertNotIn('f019_s4_boundaries.py', cost)

    def test_bootstrap_discovery_and_test_only_commands(self):
        helper = 'bootstrap-tool/tests/terminal.py'
        out = self.report('--after', helper)
        for item in ('test_tool.py', 'test_runtime.py', 'bootstrap_tool.py', 'S06', 'bootstrap-tool.jar',
                     'unittest discover -s bootstrap-tool/tests'):
            self.assertIn(item, out)
        single = self.report('bootstrap-tool/tests/test_runtime.py')
        self.assertIn('-p test_runtime.py', single)
        self.assertNotIn('python3 -B bootstrap-tool/tests/', single)
        self.assertNotIn('--recovery', single)
        inventory = dict(r.assets())
        for fixture, driver in [('ProfileFixture.java', 'bootstrap_remote.py'),
                                ('ReceiptFixture.java', 'bootstrap_tool.py'),
                                ('T03AccountFixture.java', 't03_http.py')]:
            source = next(p for p in inventory if p.endswith('/' + fixture))
            self.assertIn('ops/verification/' + driver, r.discover({source}, inventory)[2][source])

    def test_after_keeps_candidate_and_evidence_checks(self):
        with patch('wh_inputs.candidate', return_value={}) as check, patch.object(reconcile, 'main', return_value=0) as audit:
            self.report('--after', 'web/tests/wp05-browser-base.mjs', '--candidate', '.', '--need', 'WH-04', status=1)
            check.assert_called_once_with(r.ROOT, True)
            audit.assert_called_once_with(['--need', 'WH-04', '--selected', 'WH-04'])
            audit.return_value = 2
            self.report('--after', 'ops/recommend.py', '--need', 'WH-02', status=2)

    def test_history_or_unrelated_text_does_not_prove_coverage(self):
        path = 'web/src/demo.ts'
        inventory = {'web/tests/t04-browser.mjs': '// covers: ' + path,
                     'web/tests/ux-grant-edit.mjs': '// covers: ' + path,
                     'web/tests/another.mjs': 'import "../src/demo.ts" // covers: web/src/demo.tsx'}
        self.assertEqual({path}, r.discover({path}, inventory)[3])
        self.assertIn('待定位或补测', self.report('--after', 'unknown.txt', status=1))

    def test_new_feature_and_regression(self):
        source = 'web/src/api/stock.ts'
        test = 'web/tests/stock.test.mjs'
        self.assertEqual({source}, r.discover({source}, {})[3])
        for text in ('import { read } from "../src/api/stock.ts"', '// covers: ' + source):
            _, _, matches, gaps = r.discover({source}, {test: text})
            self.assertEqual({test}, matches[source])
            self.assertFalse(gaps)

    def test_real_change_and_overlap(self):
        files = {'web/src/api/warehouseScope.ts', 'web/src/views/admin/WarehouseScopeDialog.vue'}
        cases, _, links, _ = r.discover(files, dict(r.assets()))
        self.assertTrue({'WH-02', 'WH-03', 'WP05-SCOPE'} <= cases <= set(verify.CHOICES))
        self.assertIn('web/tests/catalog.test.mjs', links['web/src/api/warehouseScope.ts'])
        self.assertNotIn('WP05-GOV', cases)

    def test_java_and_it_are_distinct(self):
        src = 'server/src/main/java/Demo.java'
        tests = {'server/src/test/java/DemoTest.java': 'new Demo()',
                 'server/src/test/java/ExampleIT.java': 'new Demo()',
                 'server/src/test/java/OtherTest.java': 'new DemoOld()'}
        with redirect_stdout(StringIO()) as out:
            r.commands(r.discover({src}, tests)[2][src])
        self.assertIn('-Dtest=DemoTest test', out.getvalue())
        self.assertIn('显式实库 IT ExampleIT', out.getvalue())
        self.assertNotIn('OtherTest', out.getvalue())

    def test_rule_change_and_retirement(self):
        with TemporaryDirectory() as tmp, patch.object(r, 'ROOT', Path(tmp)):
            source, test = 'web/src/view.vue', 'web/tests/view.test.mjs'
            body = {test: '// covers: ' + source}
            paths = {source, test}
            for file in paths:
                path = r.ROOT / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            links = r.discover(paths, body)[2]
            with redirect_stdout(StringIO()) as out:
                self.assertFalse(r.maintenance(paths, body, links))
                (r.ROOT / source).rename(r.ROOT / 'new.vue')
                self.assertIn(test, r.maintenance(paths, body, links))
            self.assertIn('同步变更', out.getvalue())
            self.assertIn('待迁移关联', out.getvalue())
            self.assertTrue((r.ROOT / test).is_file())

    def test_test_only_and_unmapped(self):
        test = 'web/tests/rolePermissions.test.mjs'
        cases, _, _, gaps = r.discover({test, 'unknown.txt'}, {test: ''})
        self.assertFalse(cases)
        self.assertEqual({'unknown.txt'}, gaps)

    def test_base_and_untracked(self):
        with patch('subprocess.check_output', side_effect=[b'abc\n', b'new.ts\0old.ts\0', b'new.test.mjs\0']) as git:
            with redirect_stdout(StringIO()):
                self.assertEqual({'old.ts', 'new.ts', 'new.test.mjs'}, r.changes('HEAD^'))
            self.assertIn('--no-renames', git.call_args_list[1].args[0])
            self.assertIn('abc', git.call_args_list[1].args[0])
            self.assertIn('--exclude-standard', git.call_args_list[2].args[0])


class Batch(unittest.TestCase):
    def test_scope_read_costs_do_not_conflate_batch_approval_and_locks(self):
        from wp05_reliability_cost import classify
        self.assertEqual('scopeVersion', classify(
            'SELECT COALESCE((SELECT version FROM reference_warehouse_scope WHERE subject_id=?),?)'))
        self.assertEqual('scopeLock', classify(
            'SELECT subject_id FROM reference_warehouse_scope WHERE subject_id=? AND version=? FOR SHARE'))
        self.assertEqual('scopeRevision', classify(
            'SELECT s.subject_id FROM (SELECT COUNT(*) FROM reference_warehouse_scope_item) d '
            'LEFT JOIN reference_warehouse_scope s ON s.subject_id=?'))
        self.assertEqual('scopeRevision', classify('SELECT s.version FROM s JOIN reference_warehouse_scope_item i'))
        self.assertEqual('scopeBatch', classify(
            'SELECT u.subject_id,s.subject_id,s.version FROM u LEFT JOIN reference_warehouse_scope s'))
        self.assertEqual('other', classify('SELECT warehouse_id FROM reference_warehouse_scope_item'))

    def group(self, *cases):
        return SimpleNamespace(cases=list(cases), candidate=Path.cwd(), warehouse=None, a22=None, need=[])

    def test_reject_before_start(self):
        with patch.object(verify, 'record_exit') as run:
            for options in (self.group('WH-01', 'WH-01'), self.group('WH-02', 'A22-01')):
                with self.assertRaises(verify.Refusal):
                    verify.batch(options)
            run.assert_not_called()

    def test_no_retry_or_false_completion(self):
        with patch.object(verify, 'record_exit', return_value=(2, None)) as run:
            with redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(2, verify.batch(self.group('WH-01', 'WP05-SCOPE')))
            run.assert_called_once()
            self.assertIn('未执行', err.getvalue())
            self.assertIn('WP05-SCOPE 已选无可关联记录', out.getvalue())
            self.assertIn('WP05-SCOPE 已选无可关联记录（明确未执行）', out.getvalue())
            self.assertIn('WH-01 已选无可关联记录', out.getvalue())
            self.assertNotIn('WH-01 已选无可关联记录（明确未执行）', out.getvalue())
            self.assertIn('未核对范围完整性', out.getvalue())

    def test_batch_plan_and_unknown_exit(self):
        args = self.group('WH-02', 'WP05-GOV')
        args.need = ['WH-01', 'WH-02']
        with patch.object(verify, 'record_exit', side_effect=OSError) as run:
            with redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(1, verify.batch(args))
        run.assert_called_once()
        self.assertIn('不重提', err.getvalue())
        self.assertIn('WH-01 应验未选', out.getvalue())
        self.assertIn('WP05-GOV 超出应验范围', out.getvalue())
        self.assertIn('WP05-GOV 已选无可关联记录（明确未执行）', out.getvalue())

    def test_wp05_requires_final_state(self):
        record = dict(case='WP05-GOV', scenario='governance', inputs={'fixture': 'governance'},
                      connections=[0, 0, 0], passed=True, released=True, ledger=[89, 40, 1, 69, 69], active=0)
        for change in ({}, {'active': 1}, {'ledger': [89, 40, 1, 69, 68]}, {'scenario': 'scope'}):
            issues = []
            reconcile.observations({**record, **change}, issues)
            self.assertEqual(bool(change), bool(issues))

    def test_early_pass_cannot_hide_process_failure(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            batch = 'b' * 24
            (root / batch).mkdir()
            summary = root / batch / 'summary.json'
            summary.write_text('{"passed":true}')
            child = root / 'fixture.py'
            child.write_text(f'print("BEGIN WH-02 .local/evidence/l3-verify-01/{batch}")\n'
                             'print("PASS WH-02")\nraise SystemExit(9)\n')
            with patch.object(verify, '__file__', str(child)), patch.object(verify, 'RUNS', root), redirect_stdout(StringIO()):
                self.assertEqual((9, summary), verify.record_exit('WH-02', root, None, True))
            self.assertEqual(json.loads((summary.parent / 'exit.json').read_text()),
                             dict(batch=batch, exit=9, sha256=verify.digest(summary)))

    def test_registered_cases(self):
        self.assertEqual(set(verify.CHOICES), reconcile.CASES)
        for _, _, group, _ in r.RULES:
            self.assertTrue(set(group.split()) <= reconcile.CASES)


if __name__ == '__main__':
    unittest.main()
