"""UX-R3 人工审核入口。使用独立的服务包和页面，沿用三岗回环练习环境。"""
import os
from pathlib import Path
import sys

from ux_manual import manual, use_local_tools


ROOT = manual.APP / '.local/ux-r3-20261219'


def check_tools():
    """仅为本机自检补齐已存在的浏览器路径。普通人工入口不依赖自动化浏览器。"""
    if '--check' not in sys.argv:
        return
    module = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs'
    chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    if module.is_file():
        os.environ.setdefault('PLAYWRIGHT_MODULE', str(module))
    if chrome.is_file():
        os.environ.setdefault('BROWSER_EXECUTABLE', str(chrome))


def configure():
    use_local_tools()
    manual.BACKEND = ROOT / 'verified/backend21'
    manual.WEB = ROOT / 'review-04b'
    manual.EVIDENCE = manual.APP / 'docs/evidence/ux-r3'


def previous():
    """对照运行整改前的 review-03。校验其独立清单并由原程序复核内层制品。"""
    original = manual.APP / 'docs/evidence/ux-r2/manual.sha256'
    base = ROOT / 'baseline'
    copied = base / original.relative_to(manual.APP.parent)
    try:
        manual.check(copied.resolve() == copied and copied.read_bytes() == original.read_bytes(), '对照清单不符')
        manual.verify(base, original)
        script = base / 'platform-reference-app/ops/verification/ux_r2_manual.py'
        os.chdir(base)
        os.execv(sys.executable, [sys.executable, '-B', str(script), *sys.argv[2:]])
    except Exception:
        sys.exit('无法核实对照版，请按人工审核指南核对本机原件。')


if __name__ == '__main__':
    check_tools()
    if sys.argv[1:2] == ['--previous'] and sys.argv[2:] in ([], ['--check']):
        previous()
    configure()
    sys.exit(manual.main())
