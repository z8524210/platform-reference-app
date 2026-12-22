"""用交付摘要和临时副本核对错配、遗漏与证据来源，不运行任何业务。"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import reconcile as r


class EvidenceChecks(TestCase):
    def setUp(self):
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.root = Path(local.name).resolve()

    def check(self, code, expected, *args):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = r.main(list(map(str, args)))
        self.assertEqual(status, code, output.getvalue())
        for text in expected:
            self.assertIn(text, output.getvalue())
        return output.getvalue()

    def fixture(self, name, status=0, **values):
        """用临时副本模拟不同批次及外层退出，原件始终只读。"""
        item = json.loads((r.PROGRAM.parent / 'WH-02.json').read_text())
        item['inputs']['program'] = r.digest(r.PROGRAM)
        item.update(purpose='business', **values)
        folder = self.root / name
        folder.mkdir()
        file = folder / 'summary.json'
        file.write_text(json.dumps(item))
        (folder / 'exit.json').write_text(json.dumps(dict(batch=item['batch'], exit=status, sha256=r.digest(file))))
        return file

    def test_reuse_needs_evidence(self):
        old = self.fixture('old')
        opts = ['--need', 'WH-02', '--reuse']
        self.check(0, ["本轮关联 [] 复用声明核对无差异 ['WH-02']"], *opts, old)
        with patch.object(r, 'program_digest', side_effect=r.Refusal):
            self.check(1, ['验证程序与本地清单不一致', '应验未选'], *opts, old)
        self.check(1, ['运行环境缺证', '应验未选'], *opts, self.fixture('env', versions={}))
        self.check(1, ['主库范围', '应验未选'], *opts, self.fixture('missing', scope=[]))
        self.check(1, ['未证回收', 'cleanupError', '应验未选'], *opts,
                   self.fixture('release', released=False, cleanupError={}))
        self.check(1, ['本轮与复用冲突', '应验未选'], *opts, old, old)

    def test_quarantine_and_input_order(self):
        first = self.fixture('first')
        other = self.fixture('other', released=False)
        opts = ['--need', 'WH-02', '--selected', 'WH-02']
        duplicate = self.check(1, ['重复引用'], *opts, first, first)
        self.assertEqual(duplicate.count('声明结果'), 1)
        expected = ['同批内容冲突', '已选无可关联记录', '本轮关联 []']
        result = self.check(1, expected, *opts, first, other)
        self.assertEqual(result.count('整批不采信'), 2)
        self.assertEqual(result, self.check(1, expected, *opts, other, first))
        exits = [p.parent / 'exit.json' for p in (first, other)]
        self.check(1, ['外层退出记录重复引用'], *opts, '--exit-record', exits[0], '--exit-record', exits[0], first)
        for one, two in (exits, exits[::-1]):
            self.check(1, ['外层退出记录冲突', '本轮关联 []'], *opts, '--exit-record', one,
                       '--exit-record', two, first)

    def test_retry_preserves_first_exit(self):
        first = self.fixture('failed', status=9, batch='f'*24, start='2026-12-21T00:00:00+08:00')
        retry = self.fixture('later', batch='a'*24, start='2026-12-21T01:00:00+08:00')
        expected = ['退出异常 9', 'f'*24 + '（失败或中断） → ' + 'a'*24]
        self.assertEqual(self.check(1, expected, first, retry), self.check(1, expected, retry, first))

    def test_wh_observations(self):
        for case in sorted(r.WH):
            item = json.loads((r.PROGRAM.parent / (case + '.json')).read_text())
            issues = []
            r.observations(item, issues)
            self.assertEqual(issues, [])
            if case == 'WH-04':
                item.pop('conflictAudit')
                item['window']['started'] = 2
                r.observations(item, issues)
                self.assertEqual(len(issues), 2)
            else:
                item['writes']['东']['version'] = ['1', '3']
                r.observations(item, issues)
                self.assertIn('东仓写入终态缺证或冲突', issues)

    def test_source_must_be_unique_and_supported(self):
        for opts in (['--wp05-checks', 'bad', '--wp05-checks', 'good'], ['--need', 'R10', '--selected', 'A22-03']):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                r.main(opts)
            self.assertEqual(error.exception.code, 2)

    def test_candidate_same_name_wrong_content(self):
        name = next(iter(r.platform_jars()))
        (self.root / 'platform').mkdir()
        (self.root / 'platform' / name).write_bytes(b'wrong')
        self.check(1, [name + ' 候选摘要差异', 'server.jar 候选缺件'], '--candidate', self.root)

    def test_scope(self):
        self.check(1, ['21:server 应验未选', '明确未执行', '范围冲突'], '--need', '21:server',
                   '--selected', '17:server', '--not-run', '17:server', '--excluded', '21:server')
        self.check(1, ['未核对范围完整性', '已选无可关联记录'], '--selected', 'WH-03')
        self.check(1, ['WH-03 应验未选', '缺外层退出记录'], '--need', 'WH-02', '--need', 'WH-03',
                   '--selected', 'WH-02', r.PROGRAM.parent / 'WH-02.json')

    def test_jdk(self):
        opts = ['--need', '17:server', '--selected', '17:server', '--jvm']
        self.check(0, ['17:server 退出 0'], *opts, r.S06)
        self.check(1, ['来源不匹配'], *opts, r.S06.parent / 's05')
        self.check(1, ['待核指定拒绝原因'], '--need', '21:missing-user', '--selected', '21:missing-user',
                   '--jvm', r.S06)
        lines = (r.S06 / 'verification.tsv').read_text().splitlines()
        (self.root / 'summary.tsv').write_bytes((r.S06 / 'summary.tsv').read_bytes())
        lines.append(lines[3].replace('server\t0', 'server\t1'))
        (self.root / 'verification.tsv').write_text('\n'.join(lines))
        self.check(1, ['来源不匹配', '重复步骤', '预期退出0 实测1'], *opts, self.root)

    def test_actual_drill_and_duplicate(self):
        archive = r.PROGRAM.parent
        self.check(1, ['演练', 'first', 'cleanupError', 'recovery', '重复引用', '缺外层退出记录'],
                   '--need', 'WH-02', '--selected', 'WH-02', archive / 'WH-02.json',
                   archive / 'failure.json', archive / 'WH-02.json')

    def test_conflict(self):
        item = json.loads((r.PROGRAM.parent / 'WH-04.json').read_text())
        item.update(purpose='business', released=False, exitError={}, first={})
        item['inputs']['web'] = '0' * 64
        file = self.root / 'summary.json'
        file.write_text(json.dumps(item))
        exit_file = self.root / 'exit.json'
        exit_file.write_text(json.dumps(dict(batch=item['batch'], exit=0, sha256='0' * 64)))
        self.check(1, ['未证回收', 'exitError', 'first', 'web差异', '退出记录错配'],
                   '--need', 'WH-04', '--selected', 'WH-04', file)
        exit_file.write_text(json.dumps(dict(batch=item['batch'], exit=1, sha256=r.digest(file))))
        self.check(1, ['退出异常'], file)
        file.write_text('{"batch":1,"batch":2}')
        self.check(2, ['核对未完成'], file)

    def test_a22_gap_and_extra(self):
        item = dict(case='A22-01', passed=True, released=True, connections=[0, 0, 0],
                    window=dict(registration=0, business=0, other=0, control=[0, 1], begin='A22-01',
                                end=True, samePending=False))
        issues = []
        r.observations(item, issues)
        self.assertIn('主库或独立回读缺证', issues)
        self.assertTrue(any('窗口完整' in issue for issue in issues))
        item['window'].update(registration=1, control=[1, 1])
        issues = []
        r.observations(item, issues)
        self.assertTrue(any('登记发送' in issue for issue in issues))


if __name__ == '__main__':
    main()
