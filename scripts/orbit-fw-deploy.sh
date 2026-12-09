#!/usr/bin/env bash
set -euo pipefail

repo_root=$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)
cd "$repo_root/ansible"

for arg in "$@"; do
  case "$arg" in
    --check|-C|--syntax-check|--list-hosts|--list-tasks|--list-tags)
      exec ansible-playbook playbooks/fw.yml "$@"
      ;;
  esac
done

if ! git diff --quiet HEAD --; then
  printf '%s\n' '추적 중인 파일에 변경이 있습니다. 배포할 커밋을 먼저 확인하세요.' >&2
  exit 1
fi

run_id=$(python3 -c 'import uuid; print(uuid.uuid4())')
source_commit=$(git rev-parse HEAD)
printf '방화벽 배포 실행 ID %s\n' "$run_id"
exec ansible-playbook playbooks/fw.yml "$@" \
  -e "fw_deploy_run_id=$run_id fw_deploy_git_commit=$source_commit
  "
