#!/usr/bin/env bash
# 交付前核对：字节码编译 + 端到端自测（Flask 测试客户端 + 临时 SQLite）。
# 含分页/跨页点选（T10），当前共 172 项断言。
# 用法：bash scripts/verify.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"

# 受限环境下若依赖装在项目内 .pydeps，自动加入路径（正常 pip install 后无此目录也无妨）
if [ -d ".pydeps" ]; then
  export PYTHONPATH="$(pwd)/.pydeps:${PYTHONPATH:-}"
fi

echo "== 1/2 编译检查 =="
"$PYTHON" -m compileall -q app run.py tests

echo "== 2/2 端到端自测 =="
"$PYTHON" tests/selftest.py
