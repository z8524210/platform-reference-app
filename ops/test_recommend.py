"""只读发现、资产维护和批次的定向回归。无需容器或生产制品。"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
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
    def group(self, *cases):
        return SimpleNamespace(cases=list(cases), candidate=Path.cwd(), warehouse=None, a22=None)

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

    def test_wp05_requires_final_state(self):
        record = dict(case='WP05-GOV', scenario='governance', inputs={'fixture': 'governance'},
                      connections=[0, 0, 0], passed=True, released=True, ledger=[89, 40, 1, 69, 69], active=0)
        for change in ({}, {'active': 1}, {'ledger': [89, 40, 1, 69, 68]}, {'scenario': 'scope'}):
            issues = []
            reconcile.observations({**record, **change}, issues)
            self.assertEqual(bool(change), bool(issues))

    def test_registered_cases(self):
        self.assertEqual(set(verify.CHOICES), reconcile.CASES)
        for _, _, group, _ in r.RULES:
            self.assertTrue(set(group.split()) <= reconcile.CASES)


if __name__ == '__main__':
    unittest.main()
