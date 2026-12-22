#!/usr/bin/env bash
# 在限内存的 Docker 容器里跑 WSL/Linux 离线测试。用法（在仓库或任一 git worktree 内执行）：
#   tools/linux_tests/run.sh                          两套环境跑全部测试
#   tools/linux_tests/run.sh plain|ok [tests.test_x]  只跑一套环境，或只跑指定模块
# 环境变量：OKSP_TEST_MEMORY 总内存上限（如 6g，默认取 Docker 可用内存的一半，限在 4～12GB，不用 swap），
#           OKSP_TEST_JOBS 并行数（默认 4）。
# 多个终端或智能体同时调用时自动排队，任何时候只有一个容器在跑，总占用不超过上限。
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(git rev-parse --show-toplevel)
gitdir=$(cd "$(git rev-parse --git-common-dir)" && pwd)
key=$(cat "$here/Dockerfile" "$tree/requirements.txt" | sha256sum | cut -c1-12)
image=ok-sp-linux-tests:$key

memory=${OKSP_TEST_MEMORY:-}
if [ -z "$memory" ]; then
  half=$(( $(docker info --format '{{.MemTotal}}') / 2 / 1073741824 ))
  memory=$(( half < 4 ? 4 : half > 12 ? 12 : half ))g
fi

exec 9>"${XDG_RUNTIME_DIR:-/tmp}/ok-sp-linux-tests-$(id -u).lock"
flock -n 9 || { echo '另一组测试正在运行，排队等待…' >&2; flock 9; }

if ! docker image inspect "$image" >/dev/null 2>&1; then
  echo "首次使用或依赖有变化，构建 $image（需联网，约 2GB）…" >&2
  tar -c -C "$tree" requirements.txt -C "$here" Dockerfile | docker build -q -t "$image" - >&2
fi

# 已持有锁，此时若还有同名容器，只能是上次被强制中断留下的。
name=ok-sp-linux-tests-$(id -u)
docker rm -f "$name" >/dev/null 2>&1 || true

# 仓库 .git 只读挂载；只有当前目录树可写（部分用例在 tests/ 下建临时目录）。容器不联网。
exec docker run --rm --init --name "$name" --network none --pids-limit 512 \
  --memory "$memory" --memory-swap "$memory" \
  --user "$(id -u):$(id -g)" --tmpfs /tmp:size=512m,mode=1777 \
  -v "$tree:$tree" -v "$gitdir:$gitdir:ro" -v "$here:/linux_tests:ro" -w "$tree" \
  "$image" python /linux_tests/suite.py -j "${OKSP_TEST_JOBS:-4}" "$@"
