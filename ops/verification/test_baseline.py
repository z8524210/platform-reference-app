"""多清单只读对照。仅用临时目录，模拟已知工程结构。"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import baseline as b


class BaselineChecks(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(b, 'APP', self.root))

    def write(self, name, text):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def check(self, paths, *scopes):
        notes, output = [], StringIO()
        with redirect_stdout(output):
            b.compare(paths, scopes, notes)
        return output.getvalue(), notes

    def test_test_only_change(self):
        prod = self.write('web/src/page.vue', 'view')
        test = self.write('web/tests/test.mjs', 'v1')
        index = self.write('a.sha256', f'{b.digest(prod)}  web/src/page.vue\n{b.digest(test)}  web/tests/test.mjs')
        self.assertEqual(self.check([index], 'web')[1], [])
        test.write_text('v2')
        output, notes = self.check([index], 'web')
        self.assertIn('一致=1 修改=1', output)
        self.assertEqual(len(notes), 1)
        self.assertIn('测试 web/tests/test.mjs 修改', notes[0])

    def test_overlapping_manifests(self):
        jar = self.write('target/server-1.jar', 'v1')
        previous = self.write('a.sha256', f'{b.digest(jar)}  target/server-1.jar')
        jar.write_text('v2')
        current = self.write('b.sha256', f'{b.digest(jar)}  target/server-1.jar')
        with patch.object(b, 'digest', wraps=b.digest) as read:
            output, notes = self.check([previous, current], 'target')
            read.assert_called_once_with(jar)
        self.assertIn('清单2 条目 1 一致=1', output)
        self.assertIn('清单1 制品 target/server-1.jar 修改', notes[0])
        self.assertIn('清单间同路径摘要不同', notes[1])

    def test_scope_and_private_evidence(self):
        self.write('ops/verification/new.py', 'new')
        private = self.write('.local/secret/server.jar', 'old')
        index = self.write('a.sha256', ''.join('0' * 64 + '  ' + n + '\n' for n in (
            'platform-parent/README.md', 'platform-reference-app/.local/secret/server.jar',
            'platform-reference-app/docs/missing.md')))
        with patch.object(b, 'digest', wraps=b.digest) as read:
            output, notes = self.check([index], 'ops')
            read.assert_called_once_with(private)
        self.assertIn('修改=1 缺失=1 未核=1', output)
        self.assertNotIn('secret', output + str(notes))
        self.assertIn('文档 docs/missing.md 已删除或原件缺失', notes[1])
        self.assertIn('新增或漏列 验证程序 ops/verification/new.py', notes)
        self.assertIn('未指定 --scope', self.check([index])[1][-1])

    def test_invalid_inputs(self):
        (self.root / 'server').symlink_to(self.root)
        for entry in ('../other', '/other', 'server//x', 'server/x', 'ops/x\n' + '0' * 64 + '  ops/x'):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.check([self.write('a.sha256', '0' * 64 + '  ' + entry)])
        with self.assertRaises(ValueError):
            self.check([self.write('a.sha256', 'broken  ops/test.py')])
        with self.assertRaises(ValueError):
            self.check([self.write('a.sha256', '0' * 64 + '  README.md')], '../ops')


if __name__ == '__main__':
    main()
