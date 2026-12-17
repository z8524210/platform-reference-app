"""L3 现有功能人工复验。只预览本轮固定页面，沿用原三岗独占库与安全输入方式。"""
import os
from pathlib import Path
import sys

import wp05_manual as manual


def use_local_tools():
    # 只在本进程使用本机已核对的工具。仍由原启动器逐项核验版本、镜像和制品。
    java = Path.home() / 'Library/Java/JavaVirtualMachines/azul-21.0.6-1/Contents/Home'
    node = Path.home() / '.local/share/fnm/node-versions/v22.16.0/installation/bin'
    if (java / 'bin/java').is_file():
        os.environ['JAVA_HOME'] = str(java)
        os.environ['PATH'] = str(java / 'bin') + os.pathsep + os.environ['PATH']
    if (node / 'node').is_file():
        os.environ['PATH'] = str(node) + os.pathsep + os.environ['PATH']


def configure():
    use_local_tools()
    manual.WEB = manual.APP / '.local/ux-review-20261218/review-02'
    manual.EVIDENCE = manual.APP / 'docs/evidence/ux-review'


def previous():
    # 原入口仍只认可其配套源码和页面。先用仓内历史清单核验副本，再从副本执行完整预检。
    base = manual.APP / '.local/ux-review-20261218/previous'
    original = manual.EVIDENCE / 'manual.sha256'
    copy = base / original.relative_to(manual.APP.parent)
    try:
        manual.check(copy.resolve() == copy and copy.read_bytes() == original.read_bytes(), '旧版清单不符')
        manual.verify(base, original)
        use_local_tools()
        os.chdir(base)
        script = base / 'platform-reference-app/ops/verification/wp05_manual.py'
        os.execv(sys.executable, [sys.executable, '-B', str(script), *sys.argv[2:]])
    except Exception:
        sys.exit('原体验版文件或环境无法核实。请按 manual.md 核对本机副本。')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--previous']:
        previous()
    configure()
    sys.exit(manual.main())
