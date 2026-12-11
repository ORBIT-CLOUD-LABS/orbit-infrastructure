# Wazuh 커스텀 탐지 규칙

## 규칙 목록

| 규칙 ID                                   | 로그 소스          | 탐지 대상                                               | 알림            |
| --------------------------------------- | -------------- | --------------------------------------------------- | ------------- |
| [100117](#100117-vault-시크릿-생성변경)        | Vault 감사 로그    | `orbit/` 하위 시크릿의 생성·변경·삭제 성공                        | Discord       |
| [100124](#100124-공용-orbit-계정-ssh-인증-성공) | SSH 인증 로그      | 공용 `orbit` 계정 SSH 인증 성공                             | Discord       |
| [100160](#방화벽-정책-변경-승인-기반-조사)           | Wazuh FIM      | `/etc/nftables.conf` 수정·삭제                          | Discord       |
| [100161](#방화벽-정책-변경-승인-기반-조사)           | Agent 조사 결과 로그 | 승인 후 방화벽 조사 결과                                      | Discord 카드 갱신 |
| [100162](#방화벽-정책-변경-승인-기반-조사)           | Wazuh FIM      | 시험 모드의 `/var/lib/wazuh-fw-policy-test/probe.txt` 수정 | Discord       |
| [100163](#방화벽-정책-변경-승인-기반-조사) | Agent 배포 기록 | Ansible 방화벽 정책 배포 결과 | Discord 카드 갱신 |

## 규칙 추가 및 검증

1. `secure`의 `/var/ossec/etc/rules/`와 `/var/ossec/ruleset/rules/`에서 사용할 규칙 ID가 이미 있는지 확인한다.
2. 규칙 XML을 [`wazuh_central` 역할의 `files/`](../ansible/roles/wazuh_central/files/)에 추가하고, 대상 VM으로 배포하는 태스크를 Ansible 역할에 추가한다.
3. Ansible 문법 검사와 `--check`를 수행한 뒤 적용한다. Manager에서 설정 검사 결과와 서비스 상태를 확인한다.
4. 탐지 조건을 만족하는 이벤트와 제외 조건에 해당하는 이벤트를 각각 발생시킨다. Wazuh Dashboard 또는 Manager의 `/var/ossec/logs/alerts/alerts.json`에서 규칙 ID를 기준으로 경보를 확인한다. 외부 알림을 연동했다면 수신 결과도 확인한다.
5. 규칙 목록과 상세 절에 탐지 범위, 적용 방법, 검증 결과를 추가한다.

## 100117 Vault 시크릿 생성·변경

[#117](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/117)에서 Vault KV 시크릿 쓰기 성공 이벤트를 Discord로 전송하도록 구성했다. [Vault 감사 로그 수집](wazuh-agent.md#vault-감사-로그-수집)으로 `vault` VM의 감사 이벤트가 `secure` VM의 Wazuh Manager에 전달되어야 한다.

### 탐지 조건

| 항목 | 조건 |
| --- | --- |
| 로그 파일 | `/var/log/vault/audit.log` |
| 이벤트 유형 | `response` |
| Vault API 경로 | `secret/data/orbit/` 하위 및 영구 삭제 시 `secret/metadata/orbit/` 하위 |
| 작업 | 데이터 경로의 `create`, `update`, `patch`, `delete` 및 메타데이터 경로의 `delete` |
| 성공 판별 | 오류 표지가 없는 응답. 생성·교체·부분 수정은 `response.data.version`이 양의 정수여야 한다. |

요청과 응답 중 응답을 기준으로 경보를 생성한다. 데이터 경로의 삭제는 최신 버전 논리 삭제이고, 메타데이터 경로의 삭제는 시크릿 경로 전체의 영구 삭제다. 조회나 실패 응답은 탐지 조건에서 제외한다. [규칙 XML](../ansible/roles/wazuh_central/files/vault-kv-write_rules.xml)

### 배포

Discord 통합 태스크에는 `never` 태그가 지정되어 있으므로 배포 시 `--tags vault_discord`를 명시한다.

Discord 웹훅 URL은 Vault KV의 `secret/orbit/infra/wazuh-discord` 경로에 `webhook_url` 키로 저장한다. 배포에 사용하는 Vault 토큰에는 API 경로 `secret/data/orbit/infra/wazuh-discord`에 대한 `read` 권한이 필요하다. Ansible은 조회한 URL을 `secure`의 `/var/ossec/etc/vault-discord-webhook`에 `0640 root:wazuh`로 배치한다. [Ansible 통합 태스크](../ansible/roles/wazuh_central/tasks/vault-discord.yml)

`astra` SSH 세션에서 `secure`와 `vault`에 접속할 수 있는 SSH 인증서와 `VAULT_TOKEN`을 준비한다. `~/orbit-infrastructure/ansible`에서 다음 명령으로 배포 범위를 확인한다.

```bash
cd ~/orbit-infrastructure/ansible &&
  ansible-playbook playbooks/wazuh-central.yml \
    --limit secure --tags vault_discord -K --check
```

`failed=0`, `unreachable=0`이고 예정된 변경 사항을 확인했으면 `--check`를 빼고 적용한다. Manager 통합 블록이 변경되면 Ansible이 설정 검사와 서비스 재시작을 수행한다. 탐지 규칙 XML만 변경한 경우에는 설정 검사와 재시작을 별도로 수행한다.

`secure` SSH 세션의 홈 디렉터리에서 Manager 상태를 확인한다. 정상 상태는 `active`다.

```bash
systemctl is-active wazuh-manager
```

### Discord 알림

| 작업 | 카드 제목 | 색상 |
| --- | --- | --- |
| `create` | 🆕 [VAULT] 시크릿 생성 | 초록 |
| `update` | 🔄 [VAULT] 시크릿 값 교체 | 파랑 |
| `patch` | ✏️ [VAULT] 시크릿 필드 수정 | 주황 |
| `delete` · 데이터 경로 | 🗑️ [VAULT] 시크릿 삭제 | 빨강 |
| `delete` · 메타데이터 경로 | 🗑️ [VAULT] 시크릿 영구 삭제 | 빨강 |

카드 상단에 시크릿 경로를 인라인 코드로 표시한다. 그 아래에 주체와 작업 결과, KST 시각(`YYYY-MM-DD HH:mm:ss KST`), 요청 ID를 표시한다. 시각 변환은 카드 생성 시 적용한다. 요청 ID로 Vault 감사 로그와 Wazuh 경보를 대조할 수 있다. 영구 삭제 카드에는 “의도한 삭제가 아니라면 Vault 스냅샷에서 복구 가능 여부를 확인하세요.”를 덧붙인다.

### 검증 결과

| 날짜 (KST) | 항목 | 확인 결과 |
| --- | --- | --- |
| 2026-12-03 | Ansible 배포 미리보기 | 카드 디자인 변경에서 전송 스크립트만 변경 예정으로 표시됐으며 `failed=0`, `unreachable=0`이었다. |
| 2026-12-02 | Wazuh 탐지 | 테스트 경로의 `create`, `update`, `patch` 성공 응답마다 규칙 `100117`의 경보가 한 건씩 생성됐다. 요청 ID는 Vault 감사 로그와 일치했다. |
| 2026-12-02 | 제외 조건 | 같은 테스트 경로의 조회와 CAS 불일치로 실패한 쓰기는 규칙 `100117`의 경보 조회 결과에 나타나지 않았다. |
| 2026-12-03 | Discord 수신 | 세 작업의 카드가 각각 한 장씩 수신됐다. 제목·이모지·색상과 인라인 코드 경로, 주체, 작업 결과, UTC 시각, 요청 ID를 확인했다. |
| 2026-12-03 | #127 공통 웹훅 전환 및 KST 수신 | 공통 웹훅 조회와 URL 검사가 통과했다. 배포 후 테스트 시크릿의 `create`, `update`, `patch` 카드가 각각 한 장 도착했다. Vault CLI의 `08:13:26 UTC`와 카드의 `17:13:26 KST`가 일치했다. |
| 2026-12-03 | #132 삭제 알림 수신 | 최신 버전 논리 삭제와 경로 전체 영구 삭제 카드가 Discord에 각각 한 장씩 도착했다. 두 카드에 KST 시각과 요청 ID가 표시됐고, Vault 스냅샷 확인 문구는 영구 삭제 카드에만 표시됐다. |

## 100124 공용 orbit 계정 SSH 인증 성공

[#124](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/124)에서 공용 계정의 SSH 인증 성공을 Discord로 전송하도록 구성했다. 대상 VM의 `sshd` 로그가 Wazuh Manager로 수집되어야 한다.

### 탐지 조건

| 항목 | 조건 |
| --- | --- |
| 상위 규칙 | `5715` (SSH 인증 성공) |
| 대상 계정 | `orbit`과 정확히 일치 |
| 경보 | 규칙 `100124`, 레벨 5 |

[규칙 XML](../ansible/roles/wazuh_central/files/orbit-ssh-login_rules.xml)

### 배포

Vault KV의 `secret` 마운트에 있는 `orbit/infra/wazuh-discord`에서 `webhook_url`을 조회한다. 배포에 사용하는 Vault 토큰에는 API 경로 `secret/data/orbit/infra/wazuh-discord`에 대한 `read` 권한이 필요하다. 통합 태스크에는 `never` 태그가 지정되어 있으므로 배포 시 `--tags orbit_ssh_discord`를 명시한다. [Ansible 통합 태스크](../ansible/roles/wazuh_central/tasks/orbit-ssh-discord.yml)

`astra` SSH 세션의 `~/orbit-infrastructure/ansible`에서 개인 SSH 인증서와 `VAULT_TOKEN`을 준비하고 미리보기를 실행한다.

```bash
ansible-playbook playbooks/wazuh-central.yml \
  --limit secure --tags orbit_ssh_discord -K --check
```

웹훅 조회와 URL 형식 검사가 성공하고 예정된 변경을 확인했으면 `--check`를 빼고 적용한다. 규칙 XML이나 Manager 통합 설정이 변경되면 설정 검사 후 Manager를 재시작한다.

### Discord 알림

주황색 카드에 시각(KST), 대상 VM, 계정, 출발지 IP 순서로 표시한다. 각 라벨과 값은 같은 줄에 표시한다. 출발지 IP는 SSH 서버가 관측한 주소다.

### 검증 결과

| 날짜 (KST) | 항목 | 확인 결과 |
| --- | --- | --- |
| 2026-12-03 | 배포 미리보기 | Vault 웹훅 읽기와 URL 검사가 통과했다. `failed=0`, `unreachable=0`이었다. |
| 2026-12-03 | 실제 배포 | 규칙·스크립트·보호 파일·통합 설정이 배치됐고 Manager 설정 검사와 재시작이 성공했다. |
| 2026-12-03 | 규칙 매칭 | `wazuh-logtest`에서 공용 `orbit` 계정의 SSH 성공 예시가 규칙 `100124`에 매칭됐다. |
| 2026-12-03 | Discord 수신 | `astra`의 실제 공용 계정 SSH 인증 성공 카드가 수신됐다. 레이아웃 갱신을 배포한 뒤 새 카드 수신을 확인했다. |

개인 계정 로그인 성공과 SSH 인증 실패에 대한 운영 환경 검증 결과는 미기록이다.

## 방화벽 정책 변경 승인 기반 조사

[#160](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/160)은 방화벽 정책 파일의 변경을 Discord로 알리고, 승인 시 변경을 감지한 Agent에서 읽기 전용 조사를 실행한다. 변경 알림과 승인 기반 조사 대상은 `fw-1 (010)`과 `fw-2 (011)`이다. 봇의 Wazuh API 계정에는 두 Agent에 대한 Active Response 실행 권한이 필요하다.

### 탐지 조건

| 구분 | 경로 또는 이벤트 | 규칙 |
| --- | --- | --- |
| 운영 | `/etc/nftables.conf` 수정·삭제 | `100160` |
| 시험 모드 | `/var/lib/wazuh-fw-policy-test/probe.txt` 수정 | `100162` |
| 조사 결과 | Agent의 조사 결과 로그 | `100161` |
| 배포 기록 | `/var/log/orbit-fw-policy-deploy.jsonl` | `100163` |

[규칙 XML](../ansible/roles/wazuh_central/files/fw-policy-rules.xml) · [조사 스크립트](../ansible/roles/wazuh_agent/files/fw-policy-response.py)

### 배포

Manager는 Vault KV의 `secret` 마운트에 있는 `orbit/infra/wazuh-fw-response`에서 `ingest_key`를 읽는다. 봇을 서비스로 배포할 때 같은 항목에서 `discord_bot_token`, `wazuh_username`, `wazuh_password`를 읽는다. 배포 토큰에는 `secret/data/orbit/infra/wazuh-fw-response`의 읽기 권한이 필요하다. 봇은 전용 시스템 계정 `orbit-fw-bot`으로 실행되며, Ansible이 systemd 서비스의 부팅 시 자동 시작을 활성화한다. [Manager 배포 태스크](../ansible/roles/wazuh_central/tasks/fw-policy-response.yml) · [봇 서비스 배포 태스크](../ansible/roles/wazuh_central/tasks/fw-response-bot-service.yml)

`astra` SSH 세션의 `~/orbit-infrastructure/ansible`에서 SSH 인증과 `VAULT_TOKEN`을 준비한다. 아래 세 Discord ID를 실제 숫자 ID로 바꾼다. 시험할 때는 두 시험 변수 모두 `true`로 바꾼다. 먼저 `--check`로 실행 범위를 확인하고, 실제 적용 시에는 해당 옵션을 제거한다. 봇 서비스 설치 및 기동은 실제 적용에서 수행한다. Agent에는 한 대씩 적용한다.

```bash
ansible-playbook playbooks/wazuh-central.yml \
  --limit secure --tags fw_policy_response \
  -e fw_response_bot_user=orbit-fw-bot \
  -e fw_response_bot_service_enabled=true \
  -e fw_response_bot_test_enabled=false \
  -e fw_response_discord_guild_id=REPLACE_GUILD_ID \
  -e fw_response_discord_channel_id=REPLACE_CHANNEL_ID \
  -e fw_response_discord_approver_role_id=REPLACE_ROLE_ID -K --check

ansible-playbook playbooks/wazuh-agent.yml \
  --limit fw-1 --tags fw_policy_response \
  -e fw_policy_response_test=false -K --check

ansible-playbook playbooks/wazuh-agent.yml \
  --limit fw-2 --tags fw_policy_response \
  -e fw_policy_response_test=false -K --check
```

### Discord 알림

| 상태 | 카드 표시 | 색상 |
| --- | --- | --- |
| 승인 대기 | ⏳ 승인 대기 | 파랑 |
| 승인 후 결과 대기 | 🔎 조사 중 | 파랑 |
| 결과 수신 | ✅ 조사 완료 또는 ❌ 조사 실패 | 초록 또는 빨강 |
| 승인 만료 또는 결과 대기 초과 | ⌛ 승인 만료 또는 조사 결과 대기 초과 | 회색 |

카드에는 감지 파일 경로, 대상 Agent, 이벤트, KST 감지 시각, 요청 ID가 표시된다. 지정된 Discord 역할이 **🔎 조사 실행 승인**을 누르면 봇은 원래 카드를 갱신하고 승인자 ID를 표시한다. 조사 결과에는 `/etc/nftables.conf`의 SHA-256과 `nft -s list ruleset` 출력의 SHA-256을 표시한다. 각 해시는 이전 정상 배포 시점의 같은 항목과 대조할 수 있다.

### 변경 출처 판정

`fw_policy_attribution` 태그로 두 방화벽의 Agent에 운영 파일 who-data와 배포 기록 수집을 구성한다. Manager와 봇은 기존 `fw_policy_response` 태그로 먼저 갱신한다. astra의 `~/orbit-infrastructure/ansible`에서 한 호스트씩 적용하고 Agent가 다시 연결됐는지 확인한다.

```bash
ansible-playbook playbooks/wazuh-agent.yml --limit fw-2 --tags fw_policy_attribution -K --check
ansible-playbook playbooks/wazuh-agent.yml --limit fw-2 --tags fw_policy_attribution -K
```

승인된 정책 배포는 astra의 같은 디렉터리에서 `bash ../scripts/orbit-fw-deploy.sh -K`로 실행한다. 이 명령은 Git 커밋과 배포 ID를 전달한다. 같은 Agent와 경로에서 who-data의 변경 PID, 시각, 변경 후 SHA-256이 성공한 배포 기록과 일치하면 정상 배포로 표시한다. 확인된 sudo 파일 변경 패턴은 직접 수정 정황으로 표시한다. 나머지는 판정 보류로 표시한다. 봇이 실행 중이면 최대 10분 동안 늦게 도착한 기록으로 기존 카드를 갱신한다.

### 검증 결과

| 날짜 (KST) | 항목 | 확인 결과 |
| --- | --- | --- |
| 2026-12-07 | 배포 미리보기 | Manager와 `fw-1` Agent에서 `failed=0`, `unreachable=0`을 확인했다. |
| 2026-12-08 | 실제 배포 | `secure`의 Manager 설정 검사와 재시작, `fw-1` Agent 설정 적용과 재시작, Discord 봇 서비스 설치 및 기동이 성공했다. |
| 2026-12-08 | 감지·승인·결과 수신 | `fw-1`의 `probe.txt` 수정으로 Discord 카드가 도착했다. 승인 후 같은 카드가 초록색 조사 완료 상태로 바뀌고, 승인자 ID와 설정 파일·적용 룰셋의 SHA-256이 표시됐다. |
| 2026-12-08 | 승인 만료 | 승인하지 않은 카드가 회색 승인 만료 상태로 바뀌고 버튼이 사라졌다. 해당 요청 ID의 Agent 결과 로그는 0건이었다. |
| 2026-12-08 | 운영 모드 전환 | 봇의 `enabled`, `active`, `FW_TEST_ENABLED=false`, `127.0.0.1:8786` 수신 상태를 확인했다. `fw-1`의 시험 경로 감시를 해제하고 시험 파일을 삭제했다. |
| 2026-12-10 | fw-1 변경 출처 판정 | 시험 주석 제거 배포에서 정상 배포와 실행 ID 일치를 확인했다. `sudo tee`로 시험 주석을 추가하면 직접 수정 정황, 배포 기록 없이 Ansible로 주석을 제거하면 판정 보류가 표시됐다. |
| 2026-12-10 | fw-2 배포 및 승인 조사 | 시험 주석 제거 배포에서 정상 배포와 실행 ID가 표시됐다. 승인 후 같은 카드가 조사 완료로 갱신됐다. 감지 시점과 조사 시점의 설정 파일 SHA-256이 일치했고 적용 룰셋 SHA-256도 표시됐다. |
| 2026-12-10 | who-data 시험 환경 정리 | `fw-1`의 시험 경로 감시와 시험 파일을 제거했다. 운영 설정 파일 SHA-256이 시험 전 값과 일치했고, `auditd`와 Wazuh Agent 실행 상태 및 `/etc/nftables.conf` 감사 규칙을 확인했다. |

권한 없는 클릭과 중복 승인 시험은 이번 검증에서 생략했다.
