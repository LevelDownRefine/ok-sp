"""容器内的测试入口：每个测试文件一个进程并行执行，汇总结果和内存峰值。由 run.sh 调用。

用法：suite.py [-j N] [plain|ok|both] [tests.test_x ...]，不写模块名则跑 tests/ 下全部 test_*.py。
任一模块失败、超时或因内存超限被结束时返回 1。
"""
import argparse
import concurrent.futures
import os
import pathlib
import re
import subprocess
import tempfile
import time

PYTHON = {'plain': '/venv/bin/python', 'ok': '/venv-ok/bin/python'}
TIMEOUT = 600
# 单独占用超过 1GB 的文件，逐个执行，不与其他文件并行。
HEAVY = {'tests.test_launcher', 'tests.test_offline_replay', 'tests.test_vine_redeal'}
# 部分用例会替换 sys.modules；NumPy/OpenCV 的扩展每个进程只能加载一次，所以先导入。
BOOT = ("import sys, numpy, cv2, unittest; sys.argv[0] = 'python -m unittest'; "
        "unittest.main(module=None)")


def run(env, module):
    started = time.monotonic()
    with tempfile.TemporaryFile('w+', encoding='utf-8', errors='replace') as log:
        process = subprocess.Popen(['timeout', str(TIMEOUT), PYTHON[env], '-c', BOOT, module],
                                   stdout=log, stderr=subprocess.STDOUT)
        _, status, usage = os.wait4(process.pid, 0)
        code = process.returncode = os.waitstatus_to_exitcode(status)
        log.seek(0)
        output = log.read()
    ran = re.search(r'^Ran (\d+) test', output, re.M)
    skipped = re.search(r'skipped=(\d+)', output)
    if code == 5 and ran:  # 3.12 起全部跳过时返回 5
        code = 0
    return {'env': env, 'module': module, 'code': code, 'output': output,
            'ran': int(ran[1]) if ran else 0, 'skipped': int(skipped[1]) if skipped else 0,
            'seconds': time.monotonic() - started, 'mb': usage.ru_maxrss // 1024}


def reason(result):
    if result['code'] in (-9, 137):
        return '被强制结束，通常是内存超限；可单独运行该文件，或调高 OKSP_TEST_MEMORY'
    if result['code'] == 124:
        return f'超过 {TIMEOUT} 秒'
    return f"退出码 {result['code']}"


def main():
    parser = argparse.ArgumentParser(description='每个测试文件一个进程并行执行，并汇总内存峰值')
    parser.add_argument('-j', type=int, default=4, dest='jobs', help='并行进程数')
    parser.add_argument('targets', nargs='*', metavar='plain|ok|both|tests.test_x',
                        help='先写环境（省略为 both），再写测试模块（省略为全部）')
    options = parser.parse_args()
    envs, modules = ['plain', 'ok'], options.targets
    if modules and modules[0] in ('plain', 'ok', 'both'):
        envs = envs if modules[0] == 'both' else [modules[0]]
        modules = modules[1:]
    modules = modules or ['tests.' + path.stem for path in sorted(pathlib.Path('tests').glob('test_*.py'))]
    started = time.monotonic()
    pairs = [(env, module) for env in envs for module in modules]
    with concurrent.futures.ThreadPoolExecutor(max(1, options.jobs)) as pool:
        results = list(pool.map(lambda pair: run(*pair), [p for p in pairs if p[1] not in HEAVY]))
    results += [run(*pair) for pair in pairs if pair[1] in HEAVY]

    failed = [r for r in results if r['code']]
    for result in failed:
        print(f"=== 失败 [{result['env']}] {result['module']}：{reason(result)}\n{result['output'][-8000:]}")
    for env in envs:
        rows = [r for r in results if r['env'] == env]
        print(f"[{env}] {len(rows)} 个文件，{sum(r['ran'] for r in rows)} 项，"
              f"跳过 {sum(r['skipped'] for r in rows)}，失败文件 {sum(bool(r['code']) for r in rows)}")
    top = sorted(results, key=lambda r: -r['mb'])[:5]
    print('内存最高：' + '，'.join(f"{r['module'][6:]}[{r['env']}] {r['mb']}MB" for r in top)
          + f'；用时 {time.monotonic() - started:.0f} 秒')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
