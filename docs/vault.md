# Vault, SSH CA와 앱 비밀값

Vault는 2026-11-20 재설계부터 `vault` VM(`10.10.0.1`)에서 운영한다. 팀원 SSH 인증서 서명(SSH CA), k3s 앱과 인프라의 비밀값(KV), 펌웨어 서명(Transit)을 맡고, 스냅샷을 매일 S3에 올린다.
관련 이슈와 적용 기록은 [맨 아래](#적용-기록)에 둔다.
이 문서에는 이름과 절차만 기록한다. unseal 키, 토큰, 비밀번호, GitHub PAT 값은 Git·Issue·PR·문서·채팅 어디에도 남기지 않는다.

## 구성

| 항목 | 값 |
| --- | --- |
| 위치 | astra 위 VM `vault` (관리 구역, 1 vCPU, 2GB, 20GB). systemd `vault`, 버전 고정·apt hold |
| 주소 | `https://vault.orbit-labs.space:8200` (Cloudflare DNS only, `10.10.0.1`). Ansible은 `https://10.10.0.1:8200`, VM 안 `https://127.0.0.1:8200`. 팀원은 Tailscale subnet router(astra) 경유, 클러스터는 fw 경유 |
| TLS | 내부 CA `/opt/vault/tls/vault-ca.crt` (2036년 만료, astra에서 옮겨 온 같은 CA), 서버 인증서 `vault.crt` (SAN `vault`, `vault.orbit-labs.space`, `localhost`, `127.0.0.1`, `10.10.0.1`) |
| 저장소 | 단일 노드 Raft `/opt/vault/data`, `node_id`는 `astra` (`hvault_node_id`. 옮기기 전 노드 이름 그대로). 8201은 `127.0.0.1`에만 염 |
| 방화벽 | 8200은 `lo`, `enp1s0`(VM NIC)에서만 받음 (INPUT 맨 앞 `ORBIT-VAULT` 체인). 구역 사이 허용은 fw가 맡음 |
| 웹 UI | `https://vault.orbit-labs.space:8200/ui` (`ui = true`). API와 같은 리스너·인증서. 브라우저가 내부 CA를 신뢰해야 경고가 없음 ([CA 등록](#브라우저에-내부-ca-등록)) |
| unseal | Shamir 5개 중 2개. 팀원 5명이 하나씩 보관. 같은 정족수로 임시 root를 만들 수 있음 (`generate-root`) |
| 감사 로그 | `/var/log/vault/audit.log` (`0600 vault`). 매일 회전, 14개 보관 |
| SSH CA | 엔진 `ssh-client-signer`. 역할은 사람마다 `personal-<계정명>`, 비상용 공용 `orbit`. CA 키 ed25519 |
| 인증서 | 본인 계정명 하나(공용 역할은 `orbit`), 최대 8시간, 인증서 ID는 서버가 정함 (`github-<아이디>`, `userpass-<이름>`) |
| 로그인 | GitHub (`ORBIT-CLOUD-LABS`의 `orbit` 팀), 비상용 userpass `breakglass1`, `breakglass2`. 토큰 기본 8시간, 최대 24시간 |
| 노드 | 인벤토리 전체(물리 호스트 6대, VM 24대)가 `/etc/ssh/trusted-user-ca-keys.pem`을 신뢰 (`sshd_config.d/10-orbit-ssh-ca.conf`). 기존 `authorized_keys`는 그대로 |
| 비밀값 | KV v2 `secret/`. k3s 앱 `orbit/k3s/<앱 이름>`(ESO 연동 후 Kubernetes Secret으로 복제), 인프라 `orbit/infra/<서비스 이름>`(ESO 접근 불가). 원본은 Vault에서 관리 |
| Kubernetes 인증 | 클러스터마다 `auth/kubernetes-<클러스터 이름>`(`ota-main` 등 4개), API는 그 클러스터 VIP `https://10.10.<구역>.100:6443`, 별도 reviewer JWT 없이 로그인 JWT로 TokenReview ([k3s 문서](k3s.md)) |
| ESO 역할 | `eso`: `external-secrets/external-secrets`만 허용, `eso-orbit` 정책, 토큰 기본·최대 수명 1시간 |

## 플레이북

astra 개인 계정으로 실행한다([Ansible 실행](personal-accounts.md#ansible-실행)). `-K`에는 자기 sudo 비밀번호를 넣는다. 비상 계정이 이미 있으면 `--ask-vault-pass`(`vault.yml`)는 필요 없고, 새로 만들어야 할 때만 `vault.yml`이 있는 `orbit` 계정에서 실행한다.

| 플레이북 | 하는 일 |
| --- | --- |
| `playbooks/vault.yml` | 설치, TLS, 방화벽, 감사 로그 회전, 상태 확인. `VAULT_TOKEN`이 있으면 Vault 안의 설정(감사 장치, SSH CA, 정책, 로그인)까지 |
| `playbooks/ssh-ca.yml` | 노드와 VM이 SSH CA를 신뢰하게 함. 한 대씩 적용하고, 검증에 실패하면 그 노드를 원래대로 되돌린 뒤 멈춤 |

- Vault 안의 설정은 관리자 토큰이 있을 때만 바뀐다. 토큰 없이 실행하면 설치와 확인만 한다.
- **버전(`hvault_version`)이나 `vault.hcl`이 바뀌면 Vault가 재시작되어 sealed가 된다.** unseal할 사람 2명이 있을 때 실행한다.
- SSH CA 키는 없을 때만 만들고 다시 만들지 않는다. 같은 경로에 다른 종류의 엔진·감사 장치가 있으면 덮어쓰지 않고 멈춘다.
- 비상 계정 비밀번호는 `inventory/group_vars/all/vault.yml`(ansible-vault)의 `vault_breakglass1_password`, `vault_breakglass2_password`. 계정을 처음 만들 때만 쓰인다.
- 관리자 토큰으로 실행하면 미리보기에서도 `hvault_k8s_clusters`의 클러스터마다 `-1`에 SSH·sudo로 접속해 k3s CA를 읽는다. 읽기 실패 시 Vault 내부 설정을 쓰기 전에 멈춘다. `hvault_k8s_clusters`를 비우면 k3s CA를 읽지 않고 Kubernetes 인증 설정을 읽지도 바꾸지도 않는다.
- CA 개인키(`/opt/vault/tls/vault-ca.key`)가 없으면 새 CA를 만들지 않고 멈춘다. 새로 만들어야 할 때만 `-e hvault_ca_create=true`를 붙인다.
- `secret/`은 `type=kv`, `options.version=2`여야 한다. KV v1·다른 엔진이나 같은 경로의 다른 인증 방식은 자동 전환하지 않는다. 기존 별도 reviewer JWT가 있어도 중단한다.

## 비밀값 경로와 권한

비밀값은 모두 Vault에 둔다. k3s에서 쓰는 값과 인프라 관리용 값은 경로로 나누고, ESO는 k3s 구역만 읽는다. Elasticsearch 관리자 비밀번호처럼 k3s에 노출하면 안 되는 값은 인프라 구역에 둔다.

| 구분 | k3s 앱 | 인프라 |
| --- | --- | --- |
| 용도 | k3s 앱·에이전트가 쓰는 값 (예: `orbit-server`, k3s Fluent Bit 쓰기 계정) | Ansible·관리자가 쓰는 값 (예: `efk`의 Elasticsearch 관리자·Kibana·호스트 수집 계정) |
| CLI 경로 | `vault kv put -mount=secret orbit/k3s/<앱 이름> ...` | `vault kv put -mount=secret orbit/infra/<서비스 이름> ...` |
| Vault ACL·API 경로 | `secret/data/orbit/k3s/<앱 이름>` | `secret/data/orbit/infra/<서비스 이름>` |
| ESO | Store `path: secret`, `version: v2`. ExternalSecret `remoteRef.key: orbit/k3s/<앱 이름>`, `property: <키 이름>` | 읽을 수 없음 |

`orbit/` 바로 아래나 두 구역 밖에는 새 경로를 만들지 않는다. 비상 계정 비밀번호처럼 Vault가 없거나 고장 났을 때 필요한 값만 ansible-vault(`vault.yml`)에 둔다.

| 주체 | 정책 | 허용 범위 |
| --- | --- | --- |
| GitHub `orbit` 팀 | `ssh-orbit`, `orbit-secrets-write`, `firmware-sign` | 기존 SSH 서명 + `secret/orbit/`(k3s·인프라 두 구역) 비밀값 전체 권한 + 펌웨어 서명 `transit/sign/firmware-signing`과 공개 키 조회 |
| GitHub 사용자 (개인 명단) | `ssh-personal-<계정명>` | 본인 역할 `ssh-client-signer/sign/personal-<계정명>`의 서명만. 팀 정책에 더해짐. 명단에서 빠지면 Vault 플레이북이 삭제 ([개인 계정 문서](personal-accounts.md#vault-개인-ssh-역할정책)) |
| GitHub 사용자 중 `vault_admin: true` (지금 hyn128) | `vault-admin` | 모든 경로 관리 (root와 같은 범위). 개인 정책과 함께 사용자 매핑에 붙음. 이 로그인 토큰으로 Vault 안의 설정을 적용 ([관리자 권한](#관리자-권한)) |
| ESO SA | `eso-orbit` | `secret/data/orbit/k3s/*` 읽기, 자기 토큰 조회·폐기. 앱별 격리가 아닌 k3s 앱 공용 권한. 인프라 구역은 읽지 못함 |
| 비상 userpass 계정 | `ssh-orbit` | SSH 서명만 |
| 임시 root | `root` | 관리자 GitHub 계정을 쓸 수 없을 때만. 완료 후 폐기 |

쓰기 정책은 `secret/orbit/` 아래 비밀값의 조회·생성·교체·부분 수정·삭제·복구·영구 삭제와 경로 목록·버전 정보 조회를 모두 허용한다. SSH 서명 권한은 없다. SSH 서명은 별도 `ssh-orbit` 정책으로 허용한다. 이 정책들은 VM의 파일 권한이나 sudo 권한을 바꾸지 않는다. 현재는 orbit 팀원 전원이 k3s 앱과 인프라의 비밀값을 모두 읽고 바꿀 수 있다.

### 펌웨어 서명 (Transit)

펌웨어 서명 키는 Transit 엔진(`transit/`)의 `firmware-signing`(ed25519)이다. 키는 Vault 밖으로 내보내지 않고, 플레이북은 키가 없을 때만 만든다. 같은 이름으로 다시 만들면 이전 서명을 검증할 수 없으므로 키를 지우지 않는다.

`firmware-sign` 정책은 `transit/sign/firmware-signing` 서명과 `transit/keys/firmware-signing` 조회만 허용한다. 키 삭제·회전·설정 변경은 관리자(`vault-admin` 또는 root)만 한다. 서명 결과는 `vault:v<버전>:<base64>` 형식이고, 서버와 에이전트는 같은 버전의 공개 키로 검증한다.

```bash
vault write -field=signature transit/sign/firmware-signing input=<base64 서명 대상>
vault read -format=json transit/keys/firmware-signing | jq -r '.data.keys["1"].public_key'
```

### 부하 시험 실행 서버 AppRole

io의 부하 시험 실행 서버(orbit-loadtest)가 사람 로그인 없이 회차마다 펌웨어에 서명하려고 AppRole `loadtest-runserver`로 로그인한다(#259).

| 항목 | 값 |
| --- | --- |
| 정책 | `firmware-sign` 하나 (서명과 공개 키 조회만). `secret/` 등 다른 경로는 거부 |
| 토큰 | 15분, 갱신 포함 최대 1시간 (`hvault_loadtest_token_*`) |
| 출발지 | 로그인(`secret_id_bound_cidrs`)과 토큰 사용(`token_bound_cidrs`) 모두 io `10.10.10.207`만 |
| secret id | 발급 뒤 12일(`hvault_loadtest_secret_id_ttl`). 반납(12/28)까지만 쓴다 |
| 경로 | io → fw 바깥 VIP → Vault `8200` ([네트워크](network.md)) |

역할은 `playbooks/vault.yml`(관리자 토큰)이 만들지만 secret id는 발급하지 않는다. io가 인벤토리 밖이라 넣을 곳이 없기 때문이다. 관리자(`vault-admin`)가 발급하고, io에 넣는 사람(관리자가 아니어도 됨)에게 넘긴다. 값은 Git·이슈·채팅·공유 폴더에 남기지 않는다.

1. 관리자가 발급한다. secret id는 원문 대신 응답 래핑(wrapping token)으로 넘긴다. wrapping token은 1시간 안에 한 번만 풀 수 있어서, 메신저에 남아도 원문이 드러나지 않고, 누가 먼저 풀었다면 받는 사람이 풀 때 실패해 알 수 있다. role id는 비밀값이 아니다.

   ```bash
   # 관리자 로그인 상태
   vault read -field=role_id auth/approle/role/loadtest-runserver/role-id
   vault write -f -wrap-ttl=1h -field=wrapping_token auth/approle/role/loadtest-runserver/secret-id   # hvs.로 시작
   ```

2. 받은 사람이 Mac에서 터미널 두 개로 넣는다. secret id를 클립보드에 넣은 뒤 다른 것을 복사하면 덮어써지므로, 설치 스크립트가 secret id를 물을 때까지 먼저 띄워 두고 그때 푼다. `~/.orbit/vault-ca.crt`가 있어야 io에 Vault CA가 올라간다.

   ```bash
   # 창 A (orbit-loadtest). "Vault AppRole secret id"를 물으면 그대로 둠
   ./deploy/io/install.sh <io> --ask-optional --vault-role-id <role id>

   # 창 B. read에서 wrapping token을 붙여 넣음 (한 번만 실행. 다시 실행하면 이미 풀린 토큰이라 실패하고 클립보드가 비워짐)
   export VAULT_ADDR=https://vault.orbit-labs.space:8200 VAULT_CACERT=~/.orbit/vault-ca.crt
   read -rs WRAP && VAULT_TOKEN=$WRAP vault unwrap -field=secret_id | pbcopy; unset WRAP; echo "끝"

   # 창 A에서 Cmd+V, Enter. 끝나면 클립보드 비우기
   pbcopy </dev/null
   ```

io에는 `/etc/orbit-loadtest/vault-secret-id`(root `0600`)와 실행 서버의 `-vault-role-id`로 들어간다. `install.sh <io> status`의 `Vault AppRole 로그인` 점검이 `[ok]`이면 된다.

설치 스크립트는 값이 이미 있는 자격증명은 묻지 않고 덮어쓰지 않는다. secret id를 바꿀 때(만료, 재발급, `[다름] … HTTP 400`)는 io에서 파일 내용을 먼저 비운 뒤 위 2를 다시 한다. 파일 권한은 그대로 둔다.

```bash
sudo truncate -s 0 /etc/orbit-loadtest/vault-secret-id
```

role id는 실행 서버 설정에 이미 있으면 바꾸지 않는다(`/etc/orbit-loadtest/runserver.env`의 `-vault-role-id`). 역할을 지우고 다시 만들어 role id가 바뀌었을 때만 그 파일을 고친다.

확인 (io에서 root로. 토큰은 변수에만 둔다):

```bash
CA=/etc/orbit-loadtest/vault-ca.crt; V=https://vault.orbit-labs.space:8200/v1
T=$(printf '{"role_id":"%s","secret_id":"%s"}' "<role id>" "$(cat /etc/orbit-loadtest/vault-secret-id)" |
  curl -s --cacert $CA -X POST --data-binary @- $V/auth/approle/login |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["auth"]["client_token"])')
curl -s -o /dev/null -w 'sign %{http_code}\n' --cacert $CA -H "X-Vault-Token: $T" -X POST -d '{"input":"aGVsbG8="}' $V/transit/sign/firmware-signing   # 200
curl -s -o /dev/null -w 'kv   %{http_code}\n' --cacert $CA -H "X-Vault-Token: $T" $V/secret/data/orbit/infra/oauth2-proxy                         # 403
unset T
```

io가 아닌 곳에서 같은 role id·secret id로 로그인하면 거부된다(`secret_id_bound_cidrs`).

다시 발급·폐기:

- secret id가 만료됐거나 새어 나갔으면 기존 것을 지우고 위 발급을 다시 한다. 지울 때는 accessor로 지운다.
  ```bash
  vault list auth/approle/role/loadtest-runserver/secret-id    # accessor 목록
  vault write auth/approle/role/loadtest-runserver/secret-id-accessor/destroy secret_id_accessor=<accessor>
  ```
  그 secret id로 받은 토큰은 지우지 않아도 최대 1시간 안에 끝난다.
- 반납(12/28) 때는 secret id를 모두 지우고 `vault delete auth/approle/role/loadtest-runserver`로 역할을 지운다. 역할을 지운 뒤 `playbooks/vault.yml`을 다시 실행하면 역할이 다시 생기므로, 같은 때 `group_vars/all/hashicorp-vault.yml`의 `hvault_loadtest_*`와 `roles/vault/tasks/configure.yml`의 `loadtest_role`, fw의 io → Vault 규칙도 지운다. io의 `/etc/orbit-loadtest/vault-secret-id`도 지운다.

### ESO 자기 토큰 권한

`eso` 역할은 `token_no_default_policy: true`이므로 기본 정책의 자기 토큰 권한도 받지 않는다. `eso-orbit`에는 비밀값 읽기 외에 `auth/token/lookup-self`의 `read`와 `auth/token/revoke-self`의 `update`를 명시한다. ESO의 로그인 후 토큰 확인과 사용한 토큰 정리에 필요하다. 다른 토큰 조회·폐기나 비밀값 읽기 범위를 추가하지 않는다.

정책은 `roles/vault/templates/kv-read-policy.hcl.j2`가 원본이다. 운영에 정책만 반영할 때는 관리자 권한으로 `vault policy read eso-orbit`를 먼저 확인하고, 템플릿을 렌더링한 HCL 파일을 `vault policy write eso-orbit <렌더링한-HCL-파일>`로 적용한다. 이 명령은 정책 전체를 교체하므로 기존 k3s 읽기 블록을 포함해야 한다. Jinja 템플릿 자체를 Vault에 넘기지 않는다. `vault.yml` 전체 실행은 스냅샷 등 다른 설정도 적용하므로 정책만 갱신하는 작업과 구분한다.

검증은 ESO 역할로 로그인한 시험 토큰으로 수행한다. `VAULT_TOKEN="$ESO_TOKEN" vault token lookup -field=ttl`이 성공하고 기존 k3s 읽기 허용·인프라 구역 읽기와 쓰기 거부가 유지되어야 한다. 시험이 끝나면 `VAULT_TOKEN="$ESO_TOKEN" vault token revoke -self`가 성공하는지 확인한다. 자기 조회 응답 전체에는 토큰 값이 포함되므로 출력하지 않는다. 실제 ESO의 Store Ready와 ExternalSecret 동기화도 확인해야 한다.

### 값 넣기·바꾸기

Vault CLI가 있는 macOS/Linux의 Bash에서 실행한다. 먼저 위의 접속 환경 변수(`VAULT_ADDR`, `VAULT_CACERT`)를 설정한다. 관리자 토큰을 쓰는 운영 검증 터미널과 별도 터미널을 사용한다.

```bash
set +x
set -o pipefail
unset VAULT_TOKEN
VAULT_TOKEN=$(vault login -token-only -method=github)
export VAULT_TOKEN
```

PAT는 프롬프트에 입력한다. 새 로그인 토큰에 `ssh-orbit`, `orbit-secrets-write`가 있는지 `vault token lookup -format=json | jq '.data.policies'`로 확인한다. 비밀값은 인자·history에 쓰지 말고 보호된 JSON 파일로 입력한다. 다음은 `orbit-server`를 처음 만들 때 비밀 키를 숨김 입력하는 예다 (Python 3 필요).

```bash
umask 077
ORBIT_SECRET_FILE=$(mktemp)
python3 - "$ORBIT_SECRET_FILE" <<'PY'
import getpass, json, sys
# orbit-gitops ota/base/external-secret.yaml이 orbit/k3s/orbit-server에서 읽는 키 (docs/aws.md 참조)
plain_keys = ('DB_URL', 'DB_USERNAME', 'ORIGIN_ENDPOINT')
secret_keys = ('DB_PASSWORD', 'ORIGIN_ACCESS_KEY', 'ORIGIN_SECRET_KEY', 'ENROLLMENT_KEY', 'ADMIN_TOKEN')
values = {k: input(k + ': ').strip() for k in plain_keys}
values.update({k: getpass.getpass(k + ': ') for k in secret_keys})
with open(sys.argv[1], 'w') as output:
    json.dump(values, output)
PY
# Python 입력이 성공한 경우에만 실행한다.
vault kv put -mount=secret orbit/k3s/orbit-server @"$ORBIT_SECRET_FILE"
rm -f "$ORBIT_SECRET_FILE"
unset ORBIT_SECRET_FILE
```

실패·중단 시에도 임시 파일은 삭제한다. 실제 앱이 요구하는 키 목록에 맞춰 입력한다. CDN URL 서명 키(`orbit/k3s/cdn-url-signing`)와 Edge 토큰(`orbit/k3s/cdn-edge`)은 CDN Edge도 읽으므로 경로가 따로 있다. **`kv put`은 전체 교체이므로 변경하지 않는 키도 모두 다시 넣어야 한다.** 생략한 키는 새 버전에서 사라진다. 기존 값의 일부만 바꿀 때는 아래처럼 `kv patch`를 사용한다. 입력한 키만 갱신하고 다른 키는 유지한다. 존재하지 않는 경로에는 먼저 `put`으로 초기 값을 생성해야 한다.

```bash
read -rsp '새 ADMIN_TOKEN: ' ORBIT_ADMIN_TOKEN; printf '\n'
printf '%s' "$ORBIT_ADMIN_TOKEN" | vault kv patch -method=patch -mount=secret orbit/k3s/orbit-server ADMIN_TOKEN=-
unset ORBIT_ADMIN_TOKEN
```

기존 값 확인이 필요하면 `vault kv get -mount=secret orbit/k3s/orbit-server`를 사용한다. 실제 비밀값이 화면에 나오므로 화면 공유·터미널 녹화·출력 저장을 피한다. 여러 사람이 동시에 같은 키를 수정하지 않도록 조율한다.

바꾼 값은 ESO가 동기화 주기 또는 강제 동기화로 반영하며, `envFrom` 환경 변수는 파드 재시작 후 새 값을 읽는다. 기존 Secret이 있는 상태에서 Vault가 멈추면 동기화는 실패하지만 앱은 기존 값을 사용한다. Secret이 없거나 클러스터를 재구축했다면 Vault 복구·unseal 전에는 재생성할 수 없다.

입력 작업이 끝나면 `vault token revoke -self && unset VAULT_TOKEN`으로 해당 GitHub 토큰을 폐기한다. [KV put 공식 문서](https://developer.hashicorp.com/vault/docs/commands/kv/put).

## KV·Kubernetes 인증 운영 적용과 검증

이 절차는 astra의 Bash에서, 저장소 `ansible/` 디렉터리를 기준으로 실행한다. Vault CLI·kubectl·jq, 클러스터마다 `-1` VM의 SSH·sudo 권한, 클러스터별 kubeconfig `~/.kube/orbit-<클러스터 이름>.yaml`이 필요하다. kubeconfig는 k3s 플레이북이 astra 실행 사용자에게 `0600`으로 저장한 관리자 자격 증명이며 Git에 넣지 않는다. 클러스터를 새로 만들었을 때처럼 Argo CD·ESO가 아직 없으면 임시 SA로 검증한다.

### 설정 출처와 적용

- 대상 클러스터는 `hvault_k8s_clusters`(`ota_main`, `ota_sub`, `cdn_main`, `cdn_sub`)이고, 클러스터마다 `auth/kubernetes-<클러스터 이름>`을 쓴다. API 주소는 그 클러스터의 `k3s_api_url`(VIP `https://10.10.<구역>.100:6443`)이다.
- k3s CA는 클러스터마다 `-1` VM의 `/var/lib/rancher/k3s/server/tls/server-ca.crt`에서 읽는다. Git에 복사하지 않는다. 클러스터 재생성 후 CA가 바뀌면 플레이북 재실행으로 갱신한다.
- `hvault_eso_audience`는 `https://kubernetes.default.svc.cluster.local`이다. ESO TokenRequest에도 같은 값을 사용해야 하며 실제 k3s API가 허용하는지 아래 로그인으로 검증한다.
- Vault는 `disable_local_ca_jwt=true`이고 별도 reviewer JWT를 저장하지 않는다. 따라서 로그인하는 SA에 `system:auth-delegator` 권한이 필요하다. [Vault Kubernetes 인증 API](https://developer.hashicorp.com/vault/api-docs/auth/kubernetes).

먼저 `set +x`와 `set -o pipefail`을 실행한다. 파이프 앞의 토큰 발급 실패도 성공으로 처리하지 않게 한다.

1. [관리자 권한](#관리자-권한) 절차로 관리자(`vault-admin`) 토큰을 `VAULT_TOKEN`에 준비한다. 쓸 수 없을 때만 임시 root를 만든다. `set +x`로 셸 추적을 끄고 토큰은 화면에 출력하지 않는다.
2. 변경 전 GitHub 팀 매핑을 `vault read -field=value auth/github/map/teams/orbit`로 기록한다. 실패 시 이 매핑으로 되돌릴 수 있게 한다.
3. 다음 미리보기 → 적용 → 재실행을 수행한다. 클러스터 4개의 CA 조회가 성공하고 예상한 항목만 변경되는지 본다. 재실행은 바뀔 설정 목록 `[]`와 `설정 쓰기` 생략을 확인한다. 전체 플레이북의 다른 작업이 아니라 Vault 내부 설정의 무변경을 확인한다.

```bash
export VAULT_ADDR=https://vault.orbit-labs.space:8200
export VAULT_CACERT=/opt/vault/tls/vault-ca.crt
ansible-playbook playbooks/vault.yml -K --ask-vault-pass --check --diff
ansible-playbook playbooks/vault.yml -K --ask-vault-pass
ansible-playbook playbooks/vault.yml -K --ask-vault-pass
```

위 명령은 관리자 토큰으로 실행하고 `hvault_allow_generate_root=false`인 평소 기준이다. 이때 `-e hvault_allow_generate_root=true`를 추가하지 않는다. 꺼진 설정을 켜면 Vault가 재시작되어 sealed가 된다. 관리자 토큰을 쓸 수 없어 [관리자 권한](#관리자-권한)의 generate-root 절차로 임시 root를 만든 경우에만, 허용 설정을 켜고 unseal을 마친 뒤 세 명령 모두에 `-e hvault_allow_generate_root=true`를 붙여 설정을 유지한다.

검증 실패 시 관리자 토큰은 유지하고 원인을 해결한 뒤 재검증한다. SSH 발급이 막히면 `vault write auth/github/map/teams/orbit value=<변경 전 매핑>`으로 복구하고 코드도 맞춘다.

### 실제 k3s 로그인·권한 검증

아래 리소스가 모두 없는지 먼저 확인한다. 이미 있으면 생성·삭제를 진행하지 말고 소유자와 정리 범위를 확인한다. 특히 ESO 설치 후에는 기존 `external-secrets` namespace나 SA를 삭제하면 안 된다.

```bash
CLUSTER=ota-main   # 검증할 클러스터 이름 (ota-main, ota-sub, cdn-main, cdn-sub). 클러스터마다 이 절을 반복
export KUBECONFIG="$HOME/.kube/orbit-$CLUSTER.yaml"
kubectl get namespace external-secrets vault-auth-check
kubectl get clusterrolebinding orbit-vault-auth-check
# 모두 NotFound일 때만 아래 생성 진행
kubectl create namespace external-secrets
kubectl create namespace vault-auth-check
kubectl -n external-secrets create serviceaccount external-secrets
kubectl -n external-secrets create serviceaccount vault-auth-denied
kubectl -n vault-auth-check create serviceaccount external-secrets
kubectl create clusterrolebinding orbit-vault-auth-check \
  --clusterrole=system:auth-delegator \
  --serviceaccount=external-secrets:external-secrets \
  --serviceaccount=external-secrets:vault-auth-denied \
  --serviceaccount=vault-auth-check:external-secrets
```

거부 시험용 SA에도 TokenReview 권한을 줘야 단순한 API 권한 부족이 아닌 Vault 역할의 이름·namespace 제한을 검증할 수 있다. 다음은 관리자 토큰이 `VAULT_TOKEN`에 남아 있는 같은 터미널에서 실행한다. 시험 경로는 충돌하지 않는 이름을 만들고 가짜 값만 쓴다.

```bash
ORBIT_TEST_PATH="orbit/k3s/vault-auth-check-$(date +%s)-$$"
vault kv put -mount=secret "$ORBIT_TEST_PATH" CHECK=dev-only-fake-value KEEP=unchanged
ESO_LOGIN=$(kubectl -n external-secrets create token external-secrets \
  --audience=https://kubernetes.default.svc.cluster.local --duration=10m | \
  vault write -format=json "auth/kubernetes-$CLUSTER/login" role=eso jwt=-)
# 로그인 명령이 성공한 경우에만 진행. 출력에는 토큰이 있으므로 echo하지 않음
ESO_TOKEN=$(printf '%s' "$ESO_LOGIN" | jq -er '.auth.client_token')
ESO_ACCESSOR=$(printf '%s' "$ESO_LOGIN" | jq -er '.auth.accessor')
unset ESO_LOGIN
VAULT_TOKEN="$ESO_TOKEN" vault kv get -mount=secret -field=CHECK "$ORBIT_TEST_PATH"
# 위는 dev-only-fake-value. 아래 셋은 반드시 403 permission denied (구역 밖, 인프라 구역, 쓰기)
VAULT_TOKEN="$ESO_TOKEN" vault kv get -mount=secret "outside-$ORBIT_TEST_PATH"
VAULT_TOKEN="$ESO_TOKEN" vault kv get -mount=secret "orbit/infra/${ORBIT_TEST_PATH#orbit/k3s/}"
VAULT_TOKEN="$ESO_TOKEN" vault kv put -mount=secret "$ORBIT_TEST_PATH" CHECK=denied
```

다음 두 로그인도 각각 실패해야 한다. 실패 원인은 SA 이름 또는 namespace 불일치여야 하며 TLS·네트워크·audience·TokenReview 권한 오류로 대신 통과 처리하지 않는다. 성공해 버리면 즉시 시험을 멈추고 역할 설정을 확인한다.

```bash
kubectl -n external-secrets create token vault-auth-denied \
  --audience=https://kubernetes.default.svc.cluster.local --duration=10m | \
  vault write "auth/kubernetes-$CLUSTER/login" role=eso jwt=- >/dev/null
kubectl -n vault-auth-check create token external-secrets \
  --audience=https://kubernetes.default.svc.cluster.local --duration=10m | \
  vault write "auth/kubernetes-$CLUSTER/login" role=eso jwt=- >/dev/null
```

### GitHub 재로그인·정리와 관리자 토큰 폐기

별도 터미널에서 위의 GitHub 새 로그인 방법으로 토큰을 받는다. 시험 경로 이름(`ORBIT_TEST_PATH`, 비밀값 아님)을 전달받아 아래를 실행한다. 모두 가짜 시험 값이며, 생성·전체 교체·읽기·부분 수정 권한과 다른 키 보존을 확인한다.

```bash
vault kv put -mount=secret "$ORBIT_TEST_PATH" CHECK=github-fake-value KEEP=unchanged
vault kv patch -method=patch -mount=secret "$ORBIT_TEST_PATH" CHECK=github-patched-value
vault kv get -mount=secret -field=CHECK "$ORBIT_TEST_PATH"  # github-patched-value
vault kv get -mount=secret -field=KEEP "$ORBIT_TEST_PATH"   # unchanged
```

같은 토큰으로 기존 [SSH 인증서 발급 절차](#macos-linux)도 성공해야 한다. 관리자 터미널에서도 ESO 토큰으로 `CHECK`, `KEEP`를 읽어 같은지 확인한다. GitHub 검증 토큰은 그 별도 터미널에서 폐기한다.

관리자 터미널에서는 성공 여부와 무관하게 이번에 만든 시험 리소스를 정리한다. 아래 namespace 삭제는 앞에서 새로 만든 빈 namespace에만 해당한다.

```bash
vault token revoke -accessor "$ESO_ACCESSOR"
vault kv metadata delete -mount=secret "$ORBIT_TEST_PATH"
kubectl delete clusterrolebinding orbit-vault-auth-check
kubectl -n external-secrets delete serviceaccount external-secrets vault-auth-denied
kubectl -n vault-auth-check delete serviceaccount external-secrets
kubectl delete namespace external-secrets vault-auth-check
unset ESO_TOKEN ESO_ACCESSOR ORBIT_TEST_PATH
```

`metadata delete`는 시험 경로의 모든 버전을 제거한다. 앱 경로에는 실행하지 않는다. SA 삭제로 시험용 Kubernetes 토큰을 무효화하며, Vault 토큰은 accessor로 따로 폐기한다. 중간 실패로 변수가 비어 있으면 해당 생성 단계와 리소스부터 확인한다. 예상과 달리 거부 시험 로그인이 성공했다면 관리자 토큰으로 `vault token revoke -mode=path auth/kubernetes-$CLUSTER/login`도 실행한다 (이 경로로 발급된 토큰 전체 폐기이므로 운영 ESO 설치 전 시험에만 사용).

검증·정리가 끝나면 [관리자 권한](#관리자-권한) 절차대로 관리자 토큰을 폐기하고, 임시 generate-root 허용 설정을 켰다면 다시 끄고 재시작 후 unseal까지 마친다. 운영 결과에는 성공·실패와 변경 항목만 남기고 토큰·비밀값은 남기지 않는다.

ESO Helm Application, TokenReview RBAC, Vault CA ConfigMap, ClusterSecretStore와 앱별 ExternalSecret은 orbit-gitops가 Argo CD로 배포한다(orbit-gitops `docs/external-secrets.md`). 생성 Secret 이름은 Deployment의 `envFrom`과 맞춘다.

## 팀원 접속 (자동 갱신)

Vault CLI 없이 쓸 수 있다. 한 번 설정하면 `ssh 10.10.0.201`처럼 접속하면 개인 계정으로 들어가고, 인증서가 없거나 만료 10분 전이면 ssh 직전에 자동으로 새로 받는다. macOS는 `scripts/orbit-ssh-setup.sh`, Windows는 `scripts/orbit-ssh-setup.ps1`을 쓰고 동작은 같다. 개인 계정과 접속 대상은 [개인 계정 문서](personal-accounts.md)를 따른다.

준비:

- GitHub `ORBIT-CLOUD-LABS` 조직 멤버이고, 개인 계정 명단(`personal_accounts`)에 있어야 한다. 관리자가 명단을 반영한 Vault 플레이북을 적용해야 개인 서명 권한(`ssh-personal-<계정명>`)이 생긴다.
- GitHub PAT (classic): scope는 `read:org` 하나만, 만료는 짧게.
- Tailscale 연결.
- macOS: `jq` (macOS 15부터 기본 포함. 없으면 `brew install jq`).
- Windows: Windows 10/11 기본 OpenSSH 클라이언트와 Windows PowerShell 5.1(또는 PowerShell 7). 다른 설치는 필요 없다. OpenSSH 클라이언트가 없으면 설정 → 시스템 → 선택적 기능에서 추가한다.

macOS:

```bash
scripts/orbit-ssh-setup.sh             # 처음 한 번. 다시 실행해도 됨
scripts/orbit-ssh-setup.sh --reset-pat # PAT 만료 등으로 바꿀 때
```

Windows (저장소 최상위의 PowerShell):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\orbit-ssh-setup.ps1            # 처음 한 번. 다시 실행해도 됨
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\orbit-ssh-setup.ps1 -ResetPat  # PAT 만료 등으로 바꿀 때
```

설정 스크립트가 하는 일 (Windows의 `~`는 `%USERPROFILE%`):

| 항목 | macOS | Windows |
| --- | --- | --- |
| 갱신 스크립트 (`scripts/orbit-ssh-refresh.sh`, `.ps1` 복사본) | `~/.orbit/refresh-cert.sh` | `~\.orbit\refresh-cert.ps1` |
| Vault CA 인증서. 없으면 저장소의 `scripts/vault-ca.crt`, 그것도 없으면 `orbit@astra`에서 scp(공용 접속 회수 전까지만 됨). 둘 다 안 되면 다른 팀원에게 받아 이 위치에 둔다 | `~/.orbit/vault-ca.crt` | `~\.orbit\vault-ca.crt` |
| SSH 키. 없을 때만 만듦 | `~/.ssh/id_ed25519` | `~\.ssh\id_ed25519` |
| GitHub PAT | macOS 키체인 `orbit-github-pat` | `~\.orbit\github-pat.dpapi` (DPAPI 암호화. 이 PC의 이 계정만 풀 수 있음) |
| Vault 토큰 (기본 8시간) | `~/.orbit/vault-token` (`0600`) | `~\.orbit\vault-token` (`.orbit` 폴더를 본인만 접근하게 권한을 줄임) |
| 개인 계정명. Vault 로그인 토큰의 `ssh-personal-<계정명>` 정책에서 알아냄. 찾지 못하면 여기서 멈추고 갱신 스크립트와 `~/.ssh/config`를 바꾸지 않음. 그래서 예전 설정은 계속 동작함 | `~/.orbit/user` | `~\.orbit\user` |
| `Match host ... exec ...` 블록. `User`는 개인 계정명. 맨 뒤에 붙이고, 이전 파일은 `config.orbit-bak`. 노드 주소가 바뀌면 스크립트의 `MATCH_HOSTS`(`$MatchHosts`)를 고치고 다시 실행 | `~/.ssh/config` (내부망, 와이파이, 노드 Tailscale 주소, `*.orbit-labs.space`) | `~\.ssh\config` (내부망, 와이파이, `*.orbit-labs.space`. 노드 Tailscale 주소는 넣지 않음) |

- 갱신 순서: 인증서가 충분히 남았고 principal이 내 계정명뿐이면 아무것도 안 함 → 저장된 Vault 토큰이 살아 있으면 그걸로 개인 역할(`personal-<계정명>`) 서명 → 거부되거나 토큰이 없으면 저장한 PAT로 GitHub 로그인 후 서명.
- 기존 사용자 전환: 예전 설정(`User orbit`)을 쓰던 사람도 설정 스크립트를 다시 실행하면 된다. 남아 있던 `orbit` 인증서는 principal이 달라서 다음 접속 때 개인 인증서로 바뀐다. 개인 권한이 아직 없으면 setup이 멈추고, 설치된 갱신 스크립트와 `~/.ssh/config`가 예전 그대로 남아 `orbit` 인증서 갱신도 계속된다.
- 개인 계정이 아직 만들어지지 않은 호스트는 개인 인증서로 거부된다. 그때나 비상시에는 `ssh orbit@<호스트>`로 기존 키(`authorized_keys`)를 쓴다(공용 접속 회수 전까지).
- 갱신에 실패해도(Vault sealed, Tailscale 꺼짐, PAT 만료) 경고만 내고 ssh는 남은 인증서로 접속을 시도한다. Vault에 연결되지 않으면 1분 동안은 다시 시도하지 않는다. 개인 계정은 인증서로만 로그인되므로(`authorized_keys` 없음) 유효한 인증서가 없으면 거부된다. 그때는 위의 `ssh orbit@<호스트>`를 쓰고, 공용 접속 회수 후에는 [비상 접근](#비상-접근)을 따른다.
- Windows는 ssh할 때마다 `Match exec`로 PowerShell이 한 번 실행된다. 인증서가 충분히 남아 있으면 Vault에 접속하지 않는다.
- 인증서로 들어갔는지 확인: macOS `ssh -v 10.10.0.201 true 2>&1 | grep 'Server accepts key'`, Windows `ssh -v 10.10.0.201 exit 2>&1 | Select-String 'Server accepts key'` → `ED25519-CERT`면 인증서.
- 자동 갱신을 끄려면 `~/.ssh/config`에서 `orbit-vault-ssh` 표시 사이의 블록을 지운다.

## 수동으로 인증서 받기 (Vault CLI)

자동 갱신을 쓰지 않으면 이 방법을 쓴다. GitHub `ORBIT-CLOUD-LABS` 조직 멤버이고 개인 계정 명단에 있어야 하며, Tailscale에 연결되어 있어야 한다. 아래 `<계정명>`은 명단의 Linux 계정명이다. `vault token lookup -format=json | jq '.data.policies'`의 `ssh-personal-<계정명>`으로도 확인할 수 있다. 다른 사람의 역할은 서명이 거부된다. Windows는 [자동 갱신](#팀원-접속-자동-갱신)을 쓰고, Vault CLI가 필요하면 [아래](#windows-powershell)를 따른다.

### macOS, Linux

1. Vault CLI 설치 (HashiCorp 공식 배포본).
2. CA 인증서 받기: `mkdir -p ~/.orbit && scp orbit@10.10.0.200:/opt/vault/tls/vault-ca.crt ~/.orbit/vault-ca.crt` (공용 접속 회수 전까지. 안 되면 다른 팀원에게 받는다)
   SSH 키가 없으면 먼저 만든다: `test -f ~/.ssh/id_ed25519 || ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519`
3. 환경 변수
   ```bash
   export VAULT_ADDR=https://vault.orbit-labs.space:8200
   export VAULT_CACERT=~/.orbit/vault-ca.crt
   ```
4. GitHub PAT (classic) 만들기: scope는 `read:org` 하나만, 만료는 짧게. 비밀번호 관리자에 보관한다.

```bash
vault login -method=github          # PAT 입력. 토큰은 ~/.vault-token에 저장됨
vault write -field=signed_key ssh-client-signer/sign/personal-<계정명> \
  public_key=@$HOME/.ssh/id_ed25519.pub > ~/.ssh/id_ed25519-cert.pub
ssh <계정명>@10.10.0.201
```

### Windows (PowerShell)

Windows의 SSH 인증서는 [자동 갱신](#팀원-접속-자동-갱신)으로 받는다. 아래는 KV 비밀값 조회처럼 Windows에서 Vault CLI가 필요할 때만 쓴다. Windows에서 직접 실행해 확인하지 않았다. 처음 따라 하는 사람이 결과를 확인해 고친다.

1. Vault CLI 설치: `winget install Hashicorp.Vault` (ID가 다르면 `winget search hashicorp`로 확인). winget이 없으면 [releases.hashicorp.com/vault](https://releases.hashicorp.com/vault/)에서 `windows_amd64` zip을 받아 `vault.exe`를 PATH에 있는 폴더에 둔다. 새 PowerShell 창에서 `vault version`으로 확인.
2. Vault CA 인증서: 자동 갱신을 설정했으면 `$HOME\.orbit\vault-ca.crt`가 이미 있다. 없으면 다른 팀원에게 받아 그 위치에 둔다.
3. 환경 변수 (사용자 환경 변수로 저장. 새 PowerShell 창부터 적용)
   ```powershell
   [Environment]::SetEnvironmentVariable("VAULT_ADDR", "https://vault.orbit-labs.space:8200", "User")
   [Environment]::SetEnvironmentVariable("VAULT_CACERT", "$HOME\.orbit\vault-ca.crt", "User")
   ```
4. 로그인: `vault login -method=github` (PAT 입력. 토큰은 `$HOME\.vault-token`에 저장됨). PAT는 자동 갱신에 쓰는 것과 같은 `read:org` PAT를 쓴다.

### 공통

- 개인키 옆에 `-cert.pub`로 저장하면 ssh가 알아서 함께 쓴다.
- 인증서의 principal은 본인 계정명 하나다. `ssh-keygen -L -f ~/.ssh/id_ed25519-cert.pub`의 `Principals`로 확인한다.
- 인증서는 8시간 뒤 만료된다. 새 접속에는 다시 발급받는다. 이미 연결된 세션은 끊기지 않는다.
- 노드 sshd 로그에 `ID github-<아이디>`로 남는다. 보기: `journalctl -u ssh | grep "ID "` (`adm` 그룹이 아니면 sudo. terra의 `orbit`은 `adm`이 아님).

## 비상 접근

| 상황 | 방법 |
| --- | --- |
| GitHub에 닿지 않음 (강의실 와이파이 장애 등) | 비상 계정으로 로그인: `BG=$(vault login -token-only -method=userpass username=breakglass1)` 후 `VAULT_TOKEN=$BG vault write ...`. 비상 계정은 공용 `orbit` 역할(`ssh-client-signer/sign/orbit`)만 서명하므로 `ssh orbit@<호스트>`로 접속한다 |
| Vault가 sealed이거나 꺼짐 | 기존 키(`orbit_ansible`, 각자 `authorized_keys`에 넣은 키)로 접속 |

- `vault login`은 토큰을 화면에 출력한다. 다른 사람이 볼 수 있는 곳에서는 `-token-only`로 변수에 받는다.
- 셸에 `VAULT_TOKEN`이 있으면 그 값이 `~/.vault-token`보다 우선한다. `vault token revoke -self`를 실행하기 전에 지금 토큰이 무엇인지 `vault token lookup`으로 확인한다.

## unseal (재부팅·재시작 후)

```bash
export VAULT_ADDR=https://127.0.0.1:8200 VAULT_CACERT=/opt/vault/tls/vault-ca.crt
vault operator unseal               # 키를 인자로 쓰지 않음 (history에 남음)
```

- 보관자 2명이 서로 다른 키로 한 번씩 실행한다. 각자 Tailscale로 해도 된다.
- 진행 상황은 메모리에만 있다. 처음부터 다시: `vault operator unseal -reset`
- 끝나면 `ansible-playbook playbooks/vault.yml -K --ask-vault-pass`에서 `unsealed. 정상`을 확인한다.

### 웹 UI로 unseal

Tailscale에 연결하고, 브라우저에 [내부 CA를 등록](#브라우저에-내부-ca-등록)한 뒤 한다.

1. 브라우저에서 `https://vault.orbit-labs.space:8200/ui`를 연다. sealed면 Unseal 화면이 나온다.
2. 보관자 2명이 각자 자기 키를 넣는다. 다른 PC에서 해도 진행 상황이 이어진다.
3. 로그인 화면이 나오면 unsealed다. 위의 플레이북으로 `unsealed. 정상`을 확인한다.

### 브라우저에 내부 CA 등록

CA 인증서는 [수동으로 인증서 받기](#macos-linux) 2번과 같은 방법으로 `~/.orbit/vault-ca.crt`(Windows `$HOME\.orbit\vault-ca.crt`)에 둔다. 한 번만 하면 된다.

- macOS (Safari, Chrome): `security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db ~/.orbit/vault-ca.crt` (로그인 암호를 물음). 브라우저를 다시 연다.
- Windows (Edge, Chrome): `Import-Certificate -FilePath "$HOME\.orbit\vault-ca.crt" -CertStoreLocation Cert:\CurrentUser\Root` (확인 창에서 예). 브라우저를 다시 연다.
- 확인: 주소창 자물쇠의 인증서 정보에 발급자가 내부 CA로 나오고 경고가 없다.
- 이 CA는 등록한 PC에서 모든 사이트 인증서를 서명할 수 있게 된다. CA 개인키는 vault VM 밖으로 꺼내지 않는다.

## 권한 회수

- GitHub `orbit` 팀에서 빼면 팀 정책(`ssh-orbit`, `orbit-secrets-write`)이 새 로그인 토큰에서 빠진다. 하지만 GitHub 로그인은 조직 멤버이면 되고 개인 SSH 정책은 사용자 매핑으로 붙으므로, 팀 탈퇴만으로 개인 인증서 발급이 막히지는 않는다. 개인 명단에서 지우고 Vault·개인 계정 플레이북을 모두 적용한다. 전체 순서는 [탈퇴·접근 회수](personal-accounts.md#온보딩권한-변경탈퇴)를 따른다. 이미 받은 Vault 토큰은 최대 24시간, 이미 받은 인증서는 최대 8시간 동안 쓸 수 있다.
- 바로 막아야 하면 관리자 권한으로 GitHub 로그인 토큰을 모두 폐기한다 (전원 다시 로그인): `vault token revoke -mode=path auth/github/login`
- 열려 있는 SSH 세션은 자동으로 끊기지 않는다. 노드 로그에서 `ID github-<아이디>`의 sshd PID를 찾아 종료한다.
- 비상 계정 비밀번호 변경: 관리자 권한으로 `vault delete auth/userpass/users/<이름>` 후 `vault.yml` 값을 바꾸고 `vault.yml` 플레이북을 다시 실행한다.
- unseal 키 보관자가 바뀌면 `vault operator rekey`로 키를 새로 만들어 나눈다 (기존 키 2개 필요).

## 관리자 권한

설정 변경은 `vault-admin` 정책이 붙은 사람(`personal_accounts`의 `vault_admin: true`, 지금 hyn128)이 본인 GitHub 로그인 토큰으로 한다. 토큰은 다른 GitHub 로그인처럼 8시간(최대 24시간)이고, 쓰고 나면 `vault token revoke -self`로 폐기한다. 이 토큰은 root와 같은 범위이므로 PAT는 `read:org`만 주고 만료를 짧게 둔다.

```bash
cd ~/orbit-infrastructure/ansible
../scripts/orbit-ssh-cert.sh                      # GitHub 로그인 토큰 (~/.orbit/vault-token)
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
ansible-playbook playbooks/vault.yml -K --ask-vault-pass --check --diff   # 미리보기
ansible-playbook playbooks/vault.yml -K --ask-vault-pass                  # 적용
unset VAULT_TOKEN
```

관리자 GitHub 계정을 쓸 수 없을 때(GitHub 장애, 관리자 정책을 잘못 바꿈, unseal 키 재발급)만 보관자 2명이 아래 절차로 임시 root token을 만들고, 쓴 뒤 폐기한다.

Vault 2.x부터 `generate-root`는 기본으로 인증을 요구한다. 토큰 없이 unseal 키 정족수만으로 root를 생성하려면 `vault.hcl`의 `enable_unauthenticated_access = ["generate-root"]`를 임시로 켜야 한다.

이 설정은 API에 닿는 누구나 절차를 시작·취소할 수 있게 하므로 평소에는 꺼 둔다 (`hvault_allow_generate_root: false`). 필요할 때만 켠다.

1. astra에서 `VAULT_TOKEN`을 unset하고, `ansible-playbook playbooks/vault.yml -K --ask-vault-pass -e hvault_allow_generate_root=true` → 재시작되어 sealed → unseal
2. 아래 절차로 임시 root를 만든다. 보관자는 시작한 사람이 따로 알려 준 nonce를 `-nonce`로 지정한다 (다른 사람이 시작한 절차에 키를 넣지 않게)
3. 허용 설정을 유지한 채 관리 작업을 수행한다. 플레이북으로 설정할 때도 `-e hvault_allow_generate_root=true`를 전달한다.
4. unsealed 상태에서 임시 root token 폐기 성공을 확인하고 `VAULT_TOKEN`을 unset한다.
5. 토큰 없이 기본값으로 플레이북을 다시 실행해 허용 설정을 끈다 → 재시작 → unseal

```bash
unset VAULT_TOKEN; rm -f ~/.vault-token                     # 폐기된 토큰이 남아 있으면 invalid token으로 실패
vault operator generate-root -init                          # OTP와 nonce 출력. OTP는 시작한 사람만 보관
vault operator generate-root -nonce=<nonce>                 # 보관자 2명이 각자 실행, 키는 프롬프트에 입력
read -rs OTP; read -rs ENC                                  # OTP와 마지막에 나온 Encoded Token을 숨김 입력 (history에 남기지 않음)
VAULT_TOKEN=$(vault operator generate-root -decode="$ENC" -otp="$OTP"); export VAULT_TOKEN; unset OTP ENC
```

- 키를 잘못 넣었거나 중단하려면 `vault operator generate-root -cancel`
- unseal 키를 다시 만들 때(`vault operator rekey`)도 Vault 2.x에서는 인증이 필요하다. 임시 root를 만든 뒤 그 토큰으로 한다.

설정 적용과 폐기 (위에서 생성·export한 `VAULT_TOKEN` 사용):

```bash
ansible-playbook playbooks/vault.yml -K --ask-vault-pass -e hvault_allow_generate_root=true
# 성공과 unsealed 상태를 확인한 뒤 실행. 폐기에 실패하면 토큰을 유지하고 원인을 확인한다.
vault token revoke -self && unset VAULT_TOKEN
# 폐기 성공 후에만 실행. 허용 설정을 제거하면서 재시작되어 sealed가 된다.
ansible-playbook playbooks/vault.yml -K --ask-vault-pass
# 보관자 2명이 각각 vault operator unseal 실행
```

관리 작업 중 버전·설정 변경으로 재시작되어 sealed가 되면 먼저 unseal한다. 실패한 설정 작업이 있다면 허용 설정을 유지한 채 다시 실행하고, 완료 후 토큰을 폐기한다.

## 백업과 복구

### 자동 백업 (systemd timer, #11)

`roles/vault`가 vault VM에 아래 파일과 타이머를 구성한다.

| 대상 | 경로 | 권한 |
|---|---|---|
| 백업 스크립트 | `/usr/local/bin/vault-snapshot.sh` | `root:root 0750` |
| 복원 스크립트 | `/usr/local/bin/vault-snapshot-restore.sh` | `root:root 0750` |
| AWS 자격증명 | `/etc/vault.d/snapshot-aws.env` | `root:root 0600` |
| AppRole 자격증명 | `/etc/vault.d/snapshot-approle.env` | `root:root 0600` |
| 작업 폴더 | `/var/lib/vault-snapshot` | `root:root 0700` |
| 유닛 | `/etc/systemd/system/vault-snapshot.{service,timer}` | `0644` |

하루 1회 `18:30 UTC`(KST 03:30)에 실행되며, `s3://orbit-vault-snapshot-prod/vault/vault-<ts>.snap` 경로로 업로드한다.

#### 권한과 접근 제한

- 백업 타이머는 root token을 쓰지 않고 AppRole `vault-snapshot`으로 로그인하며, 작업이 끝나면 발급받은 단기 토큰을 폐기한다.
- 정책 `vault-snapshot`에는 `sys/storage/raft/snapshot`의 `read` 권한만 부여한다. 복원(`write`) 권한은 포함하지 않으며 복원은 관리자가 수동으로 수행한다.
- AppRole에는 `127.0.0.1/32` CIDR 제한 두 가지를 함께 적용한다:
  - `secret_id_bound_cidrs`: 해당 `secret_id`로 로그인할 수 있는 출발지 제한
  - `token_bound_cidrs`: 발급된 토큰을 사용할 수 있는 출발지 제한
- `secret_id_ttl`은 `0`(무기한)으로 두어 만료로 인해 주기 백업이 중단되지 않도록 하고, 외부 유출 위험은 로컬 루프백 CIDR 제한과 파일 권한(`0600`)으로 통제한다.

#### 버킷 보안 및 수명 주기

스냅샷에는 저장 시점의 Vault 데이터와 활성 토큰이 포함되므로 S3 버킷(`hvault_snapshot_bucket`, `orbit-vault-snapshot-prod`)에 다음 보호 설정을 적용한다(세부 설정은 `docs/aws.md` 참고).

- 퍼블릭 액세스 4개 항목 전체 차단, 기본 암호화 `SSE-S3`, 버전 관리 `Enabled`, Object Lock Governance 30일, 평문 HTTP 요청 거부(`DenyInsecureTransport`)
- 전용 IAM 사용자 `svc-vault-backup`에 접두사 `vault/*` 최소 권한만 부여하고 `s3:DeleteObject`는 부여하지 않음
- 보존 기간 관리는 수명 주기 규칙(`vault-snapshot-lifecycle`: 현재 버전 및 이전 버전 30일 후 만료, 미완료 멀티파트 7일 후 중단)으로 처리

#### 업로드 전후 무결성 검증

백업 스크립트는 빈 파일이나 손상된 스냅샷이 업로드되지 않도록 업로드 전 세 가지를 확인하고, 하나라도 실패하면 업로드하지 않고 종료(`exit 1`)한다.

1. 파일 크기가 `hvault_snapshot_min_bytes`(기본 `4096` 바이트) 이상인지 확인
2. `gzip -t` 압축 무결성 확인
3. `tar -tzf` 아카이브 목록 조회 확인

업로드 후에는 `s3api head-object`의 `ContentLength`를 로컬 파일 크기와 비교하며, 검증이 통과한 뒤에만 로컬 임시 파일을 삭제한다.

#### 적용

```bash
# astra에서 실행 (대상은 vault VM)
cd ~/orbit-infrastructure/ansible
ansible-playbook playbooks/vault.yml -K --ask-vault-pass --check --diff

# AppRole 구성과 타이머 활성화에는 관리자 토큰(VAULT_TOKEN)이 필요하다
read -rs VAULT_TOKEN && export VAULT_TOKEN
ansible-playbook playbooks/vault.yml -K --ask-vault-pass
unset VAULT_TOKEN
```

AWS 자격증명은 `inventory/group_vars/all/vault.yml`(`ansible-vault`)에 아래 변수로 저장한다. 값이 비어 있으면 플레이북 실행이 중단된다.

```yaml
vault_snapshot_aws_access_key_id: "AKIA..."
vault_snapshot_aws_secret_access_key: "..."
```

#### 확인

```bash
systemctl list-timers vault-snapshot.timer --no-pager
sudo systemctl start vault-snapshot.service
sudo journalctl -u vault-snapshot.service -n 30 --no-pager
sudo -E bash -c '. /etc/vault.d/snapshot-aws.env; export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION; aws s3api list-objects-v2 --bucket orbit-vault-snapshot-prod --prefix vault/ --query "sort_by(Contents,&LastModified)[-3:].[LastModified,Size,Key]" --output text'
```

주요 오류 원인과 확인 순서:

| 증상 | 확인 사항 |
|---|---|
| `VAULT_SNAPSHOT_ROLE_ID 없음` | `/etc/vault.d/snapshot-approle.env` 미생성. `VAULT_TOKEN`을 설정하고 플레이북 재실행 |
| `AppRole 로그인 실패` | `secret_id` 불일치 또는 CIDR 제한. 아래 자격증명 교체 절차 수행 |
| `Vault가 sealed` | Vault unseal 후 재실행 |
| `스냅샷이 너무 작다` / `올바른 gzip이 아니다` | 업로드 중단됨. `/var/lib/vault-snapshot`의 로컬 파일 확인 |
| `S3 업로드 실패` | `/etc/vault.d/snapshot-aws.env` 자격증명 및 `vault/` 접두사 권한 확인 |

#### 자격증명 교체

`secret_id`는 최초 발급 시에만 반환되므로 플레이북은 `/etc/vault.d/snapshot-approle.env` 파일이 없을 때만 새로 발급한다. 교체할 때는 기존 파일을 삭제한 뒤 플레이북을 다시 실행한다.

```bash
sudo rm /etc/vault.d/snapshot-approle.env
read -rs VAULT_TOKEN && export VAULT_TOKEN
ansible-playbook playbooks/vault.yml -K --ask-vault-pass
unset VAULT_TOKEN
```

#### 모니터링 지표

스냅숏 서비스는 node-exporter의 textfile 디렉터리(`/var/lib/prometheus/node-exporter`)에 실행 결과를 기록한다. Ansible의 `hvault_snapshot_metric_dir` 값은 exporter가 실제로 읽는 경로와 같아야 한다.

| 파일 | 지표 | 의미 |
| --- | --- | --- |
| `vault_snapshot.prom` | `vault_snapshot_success` | 마지막 실행의 성공 여부(성공 1, 실패 0) |
| `vault_snapshot.prom` | `vault_snapshot_last_run_timestamp_seconds` | 마지막 실행 결과를 기록한 Unix 시각 |
| `vault_snapshot.prom` | `vault_snapshot_size_bytes` | 해당 실행이 기록한 스냅숏 크기 |
| `vault_snapshot_last_success.prom` | `vault_snapshot_last_success_timestamp_seconds` | S3 업로드와 원격 객체 크기 검증이 끝난 마지막 성공 시각 |

마지막 성공 시각은 실패한 백업 이후에도 이전 값을 유지한다. 이 지표는 새 스크립트의 첫 성공 검증이 끝난 뒤부터 수집된다. 서비스 알림 규칙은 마지막 성공 시각에서 26시간이 지나면 경고한다.

### 수동 스냅샷

- 스냅샷 저장 (관리자 권한): `umask 077; vault operator raft snapshot save vault-$(date +%Y%m%d).snap`
- 스냅샷은 Vault가 암호화한 상태라 unseal 키 없이 열 수 없다. 그래도 Git·공유 드라이브에는 두지 않고, unseal 키와 같은 곳에 보관하지 않는다.
- 최초 스냅샷: jyvnee의 Mac `~/Documents/orbit` (`0600`). 그 뒤의 스냅샷은 위 자동 백업이 S3에 올린다.
- 스냅샷에는 받은 시점의 토큰도 들어 있다. 최초 스냅샷에는 최초 root token이 들어 있으므로, 이 스냅샷으로 복구하면 나중에 폐기한 root token이 다시 살아난다.

### 복원

스냅샷 복원(`vault operator raft snapshot restore`)은 기존 데이터를 스냅샷 시점 데이터로 덮어쓰며, 스냅샷 이후에 추가·변경된 시크릿과 정책은 사라진다. 또한 스냅샷은 Vault 내부 데이터만 담고 있으므로 unseal 키나 `/opt/vault/tls`의 TLS 파일은 변경되지 않는다.

`/usr/local/bin/vault-snapshot-restore.sh`는 복원 전에 현재 상태의 백업 스냅샷(`/var/lib/vault-snapshot/pre-restore-<ts>.snap`)을 먼저 저장하고, `restore` 확인 입력을 받은 뒤 복원을 실행한다.

```bash
read -rs VAULT_TOKEN && export VAULT_TOKEN

sudo -E /usr/local/bin/vault-snapshot-restore.sh --list
sudo -E /usr/local/bin/vault-snapshot-restore.sh --from-s3 vault-<ts>.snap
sudo -E /usr/local/bin/vault-snapshot-restore.sh /path/to/vault.snap

unset VAULT_TOKEN
```

복원 후 확인:

```bash
vault status
vault read -field=public_key ssh-client-signer/config/ca
vault kv get -mount=secret orbit/k3s/<앱 이름>
```

- 복구 (vault VM을 새로 만든 경우):
  1. `playbooks/vault.yml`로 설치. Raft `node_id`가 원래와 같은 `astra`여야 한다 (`hvault_node_id`. 다르면 복구 뒤 스스로 sealed가 됨). `/opt/vault/tls`의 CA를 살렸다면 먼저 옮겨 둔다 ([이전](#astra에서-vault-vm으로-이전) 2단계)
  2. 새로 `vault operator init -key-shares=5 -key-threshold=2` (원래와 같은 개수로. 다르면 원래 키를 받지 못함) → 새 키로 unseal
  3. 새 root token으로 `vault operator raft snapshot restore -force <파일>`
  4. 몇 초 뒤 sealed가 된다. **원래** unseal 키 2개로 unseal. 새로 받은 키와 root token은 버린다
  5. 스냅샷에 들어 있던 root token이 다시 살아나므로 바로 폐기한다. 관리자 권한이 필요하면 원래 키로 `generate-root`
  6. SSH CA 키도 돌아오므로 노드 설정은 바꾸지 않는다. `/opt/vault/tls`도 잃었다면 `-e hvault_ca_create=true`로 새 TLS CA를 만들고, 팀원, astra(`/opt/vault/tls/vault-ca.crt`), ESO(`orbit-gitops`의 `vault-ca` ConfigMap)에 `vault-ca.crt`를 다시 나눠 준다.

## astra에서 vault VM으로 이전

2026-11 재설계에서 astra 호스트의 Vault를 `vault` VM으로 옮긴 절차. 같은 CA와 스냅샷을 쓰므로 unseal 키, SSH CA, 비밀값, 팀원의 `vault-ca.crt`는 그대로다. unseal 키 보관자 2명이 필요하다.

1. vault VM에 `playbooks/vault.yml` 실행: 설치까지 하고 CA 개인키가 없어 멈춘다 (새 CA를 만들지 않게 하는 확인).
2. astra의 `/opt/vault/tls/vault-ca.key`, `vault-ca.crt`를 vault VM의 같은 경로에 옮긴다 (`root:root 0600`, `root:vault 0644`). astra의 `vault-ca.crt`는 지우지 않는다.
3. 다시 `playbooks/vault.yml`: 같은 CA로 서버 인증서를 발급하고 Vault를 띄운다 (초기화 전).
4. astra에서 관리자 권한으로 스냅샷을 받은 직후 astra의 `vault`, `vault-snapshot.timer`를 멈추고 비활성화한다 (`systemctl disable --now`). 데이터(`/opt/vault/data`)는 이전 확인 후 지운다.
5. vault VM에서 [복원](#복원)의 복구 절차대로: 새로 init(키 5개, 정족수 2), 새 키로 unseal, 새 root token으로 `raft snapshot restore -force`, **원래** 키 2개로 unseal. 새 키와 새 root token은 버린다. role의 복원 스크립트(`vault-snapshot-restore.sh`)는 `-force` 없이 실행하므로 이 단계에는 쓰지 않는다.
6. 스냅샷에 들어 있던 관리자 토큰으로 `VAULT_TOKEN`을 넣고 `playbooks/vault.yml`을 다시 실행해 스냅샷 AppRole 자격증명(VM에는 없음)과 타이머를 만든다. `sudo systemctl start vault-snapshot.service`로 S3 업로드를 확인한다. 끝나면 관리자 토큰을 폐기한다.
7. 팀원은 `scripts/orbit-ssh-setup.sh`(Windows는 `.ps1`)를 다시 실행한다. 갱신 스크립트(`~/.orbit/refresh-cert.sh`)와 `~/.ssh/config`의 접속 패턴이 새 주소로 바뀐다.

## 주의

- 서버 인증서는 만료돼도 플레이북이 자동으로 다시 만들지 않는다. 만료 전에 `/opt/vault/tls/vault.crt`를 지우고 `vault.yml`을 실행한다 (reload만 하므로 sealed되지 않음).
- `/opt/vault/tls/tls.crt`, `tls.key`(패키지가 만든 파일)를 지우지 않는다. 지운 채 패키지를 다시 설치하면 `/opt/vault` 전체 소유자가 `vault`로 바뀐다.
- `disable_mlock = true`라서 Vault 메모리가 swap에 쓰일 수 있다. Vault만 `MemorySwapMax=0`(`vault.service.d/10-orbit-noswap.conf`)으로 swap을 쓰지 않게 하고, 확인 단계에서 `memory.swap.max`가 0인지 본다.
- astra에도 `/opt/vault/tls/vault-ca.crt`를 남겨 둔다. astra에서 `scripts/orbit-ssh-cert.sh`와 Vault를 읽는 role이 이 파일로 서버 인증서를 확인한다.
- 감사 로그를 쓰지 못하면 Vault가 요청을 거부한다. logrotate는 하루 한 번 돌 때만 크기를 본다.

## 적용 기록

| 날짜 | 작업 | 결과 |
| --- | --- | --- |
| 2026-11-02 | KV와 Kubernetes 인증 ([#13](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/13)) | astra에 적용, 적용 후 미리보기 `changed=0`. 실제 k3s 로그인과 권한 거부, GitHub 조회·쓰기·부분 수정, SSH 서명을 검증 |
| 2026-11-05 | KV 구역 분리 ([#21](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/21)) | `jyvnee`가 astra 개인 계정으로 적용(`eso-orbit` 읽기 경로 `orbit/*` → `orbit/k3s/*`, `orbit-secrets-write` 설명 주석). 적용 후 미리보기 `changed=0`. `eso-orbit` 정책만 가진 10분 시험 토큰으로 k3s 구역 읽기 허용, 인프라 구역·구역 밖 읽기와 k3s 구역 쓰기 거부(403)를 확인하고 시험 토큰과 값을 정리 |
| 2026-11-20 | VM 이전 ([#58](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/58)) | 재설계 적용에서 astra 호스트의 Vault를 같은 CA와 스냅샷으로 `vault` VM에 옮김. 절차는 [위](#astra에서-vault-vm으로-이전) |
| 2026-11-30 | 관리자 정책 `vault-admin` ([#105](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/105)) | hyn128의 GitHub 로그인에만 붙임. 재실행 시 바뀔 설정 없음. 적용에 쓴 임시 root는 폐기하고 `generate-root` 허용 설정을 끔 |
| 2026-12-03 | 스냅샷 업로드 복구 ([#11](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/11)의 타이머) | S3 인터페이스 엔드포인트 주소가 바뀐 뒤 12/1~12/3 업로드가 실패해, 새 주소로 바꾼 뒤 정상. 주소가 바뀌면 `vault.yml`의 `vault_aws_s3_vpce_endpoint_url`과 KV `orbit/k3s/orbit-server`의 `ORIGIN_ENDPOINT`를 함께 바꿈 |
