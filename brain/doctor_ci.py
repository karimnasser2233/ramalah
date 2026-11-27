# CI gate for the Windows build (see .github/workflows/windows-ci.yml).
# Assert only the two build-relevant doctor checks are green:
# brain answers (127.0.0.1:8000) and orb loads (127.0.0.1:3000).
# The doctor's overall ok flag demands a fully configured LAPTOP
# (voice loop + watcher running, Telegram token, API keys, scheduled
# tasks, vault, nightly cycle) - none of which exist on a fresh CI
# runner, by design. The CI gate is only brain + orb.
# Matching uses the ASCII parenthesised part of each check name only,
# so this file stays pure ASCII and PowerShell never mangles it.
import sys

sys.path.insert(0, 'brain')
from doctor import run_doctor

r = run_doctor()
print(r)
by = {c['name_ar']: c['status'] for c in r['checks']}
brain = [v for k, v in by.items() if '(brain server)' in k]
orb = [v for k, v in by.items() if k.strip().endswith('(orb)')]
assert brain and brain[0] == 'green', 'brain not green'
assert orb and orb[0] == 'green', 'orb not green'
print('CI doctor gate: brain + orb green')
