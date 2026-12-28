# Contribute to hemoscout

Describe the behavior you want to change and add a test that demonstrates it. Use fictional libraries and temporary state. Never point tests at a live app or include credentials, private addresses or real titles in a report.

On Ubuntu 24.04, install Git, curl, CA certificates, GCC, Clang 18, LLD 18, musl-dev, Python 3 and Node.js. From the checkout, run in Bash:

```bash
source .github/scripts/blood.sh
blood check
blood lint
blood test
blood build hemoscout.main --release -o ./hemoscout
python3 tests/run_all.py ./hemoscout
python3 tests/fake_engine.py ./hemoscout
for test in tests/*.mjs; do node "$test"; done
```

The script downloads [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25), checks the archive digest and fetches locked dependencies. The Linux tests use a dynamically linked executable for the network fixture. For the container, rebuild **on the target architecture** in that same shell:

```bash
export BLOOD_MUSL_SYSROOT=/
blood build hemoscout.main --release \
  --target "$(uname -m)-unknown-linux-musl" -o ./hemoscout
docker build -t hemoscout-local .
sh docker/smoke.sh hemoscout-local
```

Run `actionlint` after changing workflows. Include test results and any untested platforms in your pull request. For security issues use [private reporting](SECURITY.md).
