"""用交付摘要和临时副本核对错配、遗漏与证据来源，不运行任何业务。"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main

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
