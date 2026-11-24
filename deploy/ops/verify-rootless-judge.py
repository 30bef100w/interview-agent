"""Run with the production sandbox settings, Docker client and rootless socket.

Exercises real toolchains and container isolation without any production user data.
"""
import json

from app.services.code_judger import _run_gen, run_examples
from app.services.code_runner import available_languages, run_code

cfg = {'method': 'solve', 'params': ['x'], 'examples': [{'args': [2], 'expected': 3}]}
programs = {
    'python': 'class Solution:\n def solve(self, x): return x + 1',
    'java': 'class Solution { public int solve(int x) { return x + 1; } }',
    'cpp': 'class Solution { public: int solve(int x) { return x + 1; } };',
    'go': 'func solve(x int) int { return x + 1 }',
}
scratch = {
    'python': 'import sys\nprint(int(sys.stdin.read()) + 1)',
    'java': 'import java.util.*; public class Main { public static void main(String[] args) { Scanner s = new Scanner(System.in); System.out.println(s.nextInt() + 1); } }',
    'cpp': '#include <iostream>\nint main(){int x; std::cin >> x; std::cout << x+1;}',
    'go': 'package main\nimport "fmt"\nfunc main(){var x int; fmt.Scan(&x); fmt.Println(x+1)}',
}
assert set(available_languages()) == set(programs)
for mode, sources in [('function', programs), ('scratch', scratch)]:
    for language, code in sources.items():
        result = run_code(code, cfg['examples'], language=language, coding_mode=mode, problem_cfg=cfg)
        assert not result['error'], (language, mode, result)
        assert result['results'] == [{'ok': True, 'result': 3}], (language, mode, result)
        print(f'LANGUAGE_PASSED {language} {mode}', flush=True)
wrong = run_examples('class Solution:\n def solve(self, x): return 999', cfg)
assert wrong['verdict'] == 'wrong_answer', wrong
print('WRONG_ANSWER_DETECTED', flush=True)
timeout = run_code('class Solution:\n def solve(self, x):\n  while True: pass', cfg['examples'], timeout_seconds=0.3)
assert timeout['timed_out'] and not timeout.get('unavailable'), timeout
print('TIMEOUT_DETECTED', flush=True)

isolation = _run_gen('''import os,socket,json,resource
from pathlib import Path
checks = {'non_root': os.getuid() == 10001,
          'no_production_env': not {'JWT_SECRET', 'DEEPSEEK_API_KEY', 'DATABASE_URL'} & os.environ.keys(),
          'no_production_files': not Path('/home/ubuntu/face-agent/.env').exists(),
          'no_docker_socket': not Path('/var/run/docker.sock').exists() and not Path('/run/deepask-judge/docker.sock').exists()}
try:
    Path('/escape.txt').write_text('x'); checks['read_only_root'] = False
except OSError:
    checks['read_only_root'] = True
try:
    socket.create_connection(('1.1.1.1', 53), timeout=1); checks['no_network'] = False
except OSError:
    checks['no_network'] = True
checks['memory_limit'] = int(Path('/sys/fs/cgroup/memory.max').read_text()) <= 512*1024*1024
checks['pid_limit'] = int(Path('/sys/fs/cgroup/pids.max').read_text()) <= 64
checks['file_descriptor_limit'] = resource.getrlimit(resource.RLIMIT_NOFILE)[0] <= 128
checks['file_size_limit'] = resource.getrlimit(resource.RLIMIT_FSIZE)[0] <= 16*1024*1024
print(json.dumps(checks))
''')
assert not isolation.get('error') and all(isolation.get('cases', {}).values()) and len(isolation['cases']) == 10, isolation
print(json.dumps({'result': 'ROOTLESS_JUDGE_SMOKE_PASSED', 'isolation': isolation['cases']}, ensure_ascii=False), flush=True)
