# Wazuh 커스텀 탐지 규칙

## 규칙 목록

| 규칙 ID | 로그 소스 | 탐지 대상 | 알림 |
| --- | --- | --- | --- |
| [100117](#100117-vault-시크릿-생성변경) | Vault 감사 로그 | `orbit/` 하위 시크릿의 생성·변경·삭제 성공 | Discord |
| [100124](#100124-공용-orbit-계정-ssh-인증-성공) | SSH 인증 로그 | 공용 `orbit` 계정 SSH 인증 성공 | Discord |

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

[#160](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/160)은 방화벽 정책 파일의 변경을 Discord로 알리고, 승인 시 지정 Agent에서 읽기 전용 조사를 실행한다. 첫 검증 대상은 `fw-1`이다.

### 배포

Manager의 `fw_policy_response` 태그는 Vault의 `secret/orbit/infra/wazuh-fw-response`에서 `ingest_key`를 읽는다. 배포 토큰에는 `secret/data/orbit/infra/wazuh-fw-response` 읽기 권한이 필요하다. 미리보기에서도 Vault를 조회한다.

`fw_policy_response` 태그는 `secure`에 `fw_response_bot_user`로 지정한 로그인 불가 시스템 계정을 만들고 봇 키를 해당 계정 소유로 배치한다. 처음 미리보기에서 계정이나 설정 디렉터리 생성이 예정되면 봇 키 배치는 건너뛴다. Vault 조회와 키 형식 검사는 계속 실행한다.

생성된 전용 계정으로 Discord 봇을 실행하고 `FW_INGEST_KEY_FILE=/etc/orbit-fw-response/ingest-key`를 지정한다. 키를 교체하면 Ansible을 다시 적용한 뒤 봇을 재시작한다.

`astra` SSH 세션의 인프라 저장소 `ansible/`에서 SSH 인증과 Vault 토큰을 준비하고 미리보기부터 실행한다. `orbit-fw-bot`을 전용 봇 계정명으로 사용한다.

```bash
ansible-playbook playbooks/wazuh-central.yml --limit secure --tags fw_policy_response -e fw_response_bot_user=orbit-fw-bot -K --check
ansible-playbook playbooks/wazuh-agent.yml --limit fw-1 --tags fw_policy_response -e fw_policy_response_test=true -K --check
```

부하 시험 종료 후 설정 변경과 재시작 예정 범위를 확인하고 `--check`를 제거한다. 승인 역할과 단일 Agent로 제한된 Wazuh API 계정을 준비해 봇을 시작한다.

### 승인과 결과 확인

테스트 파일 `/var/lib/wazuh-fw-policy-test/probe.txt`가 FIM에 등록되면 내용을 수정한다. Discord 요청에서 대상 Agent를 확인하고 승인 역할로 버튼을 한 번 누른다. Wazuh의 조사 결과 이벤트와 원래 Discord 메시지를 같은 요청 ID로 대조한다. 승인 전, 무권한, 만료, 중복 요청에서는 Agent 실행 결과가 생성되지 않는지 확인한다. 전달기와 봇의 키가 불일치하면 로컬 수신기가 HTTP 401을 반환한다.
