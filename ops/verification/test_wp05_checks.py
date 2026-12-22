"""复用脱敏原表，错误与末行失败仅用内存副本构造。"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase, main

import reconcile
from wp05_checks import checks

INDEX = Path(__file__).resolve().parents[2] / 'docs/evidence/wp05/reliability-stage5-supplement/checks.tsv'


class WP05Index(TestCase):
    def test_history(self):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(reconcile.main(['--wp05-checks', str(INDEX)]), 1)
        text = output.getvalue()
        self.assertIn('总数 88 ok=48 intermediate=29 failed=9 baseline-style=2 invalid=0', text)
        self.assertEqual(text.count('→ verification.md:'), 11)
        for line in (3, 18, 35, 45, 47, 53, 70, 76, 82):
            self.assertIn(f'checks.tsv:{line} failed ', text)
        self.assertIn('proof/platform check → verification.md:78', text)

    def test_last_failure_and_untrusted_source(self):
        rows = INDEX.read_bytes().splitlines()
        rows.append(rows.pop(81).replace(b'proof/platform', b'private-input'))
        notes = []
        with redirect_stdout(StringIO()) as output:
            checks(b'\n'.join(rows), notes)
        text = output.getvalue()
        self.assertIn('checks.tsv:89 failed', text)
        self.assertNotIn('private-input', text)
        self.assertNotIn('verification.md', text)
        self.assertTrue(any('来源不匹配' in note for note in notes))

    def test_invalid_records_do_not_hide_failures(self):
        rows = INDEX.read_bytes().splitlines()
        rows[1] = rows[1].replace(b'\tok', b'\tunknown')
        rows[3] = rows[3].replace(b'\t0\t', b'\t1\t')
        rows[4] = b'truncated'
        with redirect_stdout(StringIO()) as output, self.assertRaises(ValueError):
            checks(b'\n'.join(rows), [])
        for issue in ('未知状态', '状态与退出码冲突', '字段缺失', 'invalid=3', 'checks.tsv:82 failed'):
            self.assertIn(issue, output.getvalue())


if __name__ == '__main__':
    main()
