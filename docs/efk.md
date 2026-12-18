# efk 로그 저장소 (Elasticsearch, Kibana, 호스트 Fluent Bit)

구현: [#21](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/21). k3s 쪽 수집은 [orbit-gitops#79](https://github.com/ORBIT-CLOUD-LABS/orbit-gitops/issues/79)(재설계 전 #46을 대체), 설정은 orbit-gitops `docs/fluent-bit.md`.
2026-11-05~06 `jyvnee`가 astra 개인 계정으로 efk·astra·lgtm·wazuh에 적용했다. 플레이북마다 재실행 `changed=0`을 확인했다. 2026-11-09 efk VM 재부팅 뒤 자동 시작과 방화벽 유지를 확인했다. 재설계에서 `efk` VM을 없애고 `log` VM에 새로 설치했다(orbit-infrastructure#60, 기존 데이터는 옮기지 않음). 팀원 Mac의 Kibana 접속(Tailscale ACL 5601 허용 대기), astra 재부팅 뒤 `ORBIT-TS-EFK` 유지, 첫 주 저장 증가량은 아직 확인하지 않았다([적용 기록](#적용-기록)).
이 문서에는 이름과 절차만 기록한다. 비밀번호, 토큰, Kibana 암호화 키 값은 Git·Issue·PR·문서·채팅 어디에도 남기지 않는다. 값은 Vault에만 있다.

## 구성

| 항목 | 값 |
| --- | --- |
| 위치 | `log` VM `10.10.30.1` (관측 구역, luna 안, 4 vCPU, 14GB, 디스크 90GB). 클러스터 장애를 조사할 수 있도록 k3s 밖에 둠. role 이름은 `efk` 그대로 |
| 버전 | Elasticsearch·Kibana 9.5.6, 호스트 Fluent Bit 5.1.5. 모두 apt hold로 고정 |
| Elasticsearch | 단일 노드 `orbit-efk`, 힙 4g. HTTPS `9200`은 `127.0.0.1`과 `10.10.30.1`, 노드 간 `9300`은 `127.0.0.1`만 |
| Kibana | `https://kibana.orbit-labs.space` (rp-core nginx `vip-rp-int` 경유, 내부 전용). 직접 주소 `https://10.10.30.1:5601`는 사용하지 않음(관리자만). Elasticsearch에는 `127.0.0.1`로 `kibana_system` 계정으로 접속 |
| 데이터·로그 | `/var/lib/elasticsearch`, `/var/log/elasticsearch` (서버 로그 `orbit-efk_server.json`), `/var/log/kibana/kibana.log` |
| TLS | 자체 CA `ORBIT EFK CA` (`/etc/elasticsearch/tls/efk-ca.crt`, 10년). Elasticsearch·Kibana 서버 인증서는 825일, SAN `log`, `localhost`, `127.0.0.1`, `10.10.30.1`. SAN이 바뀌면 다시 발급 |
| 비밀값 | Vault KV. 인프라 구역 `secret/orbit/infra/efk`, k3s 구역 `secret/orbit/k3s/fluent-bit` ([Vault 문서](vault.md#비밀값-경로와-권한)) |
| 송신기 | 물리 호스트 6대와 클러스터 밖 VM(호스트 Fluent Bit, 이 저장소). 클러스터 VM은 DaemonSet(orbit-gitops#79) |

## 플레이북

astra 개인 계정으로 실행한다([개인 계정 문서](personal-accounts.md#ansible-실행)). 비밀번호를 Vault에서 읽으므로 토큰이 필요하다.

```bash
cd ~/orbit-infrastructure/ansible
../scripts/orbit-ssh-cert.sh                       # SSH 인증서와 Vault 토큰 (8시간)
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)

ansible-playbook playbooks/efk.yml -K --check --diff         # 미리보기
ansible-playbook playbooks/efk.yml -K --diff                 # 적용. 다시 실행하면 changed=0
ansible-playbook playbooks/fluent-bit.yml -K --check --diff  # 호스트 Fluent Bit (efk 다음)
ansible-playbook playbooks/fluent-bit.yml -K --diff
unset VAULT_TOKEN
```

| 플레이북 | 대상 | 하는 일 |
| --- | --- | --- |
| `efk.yml` | log, astra | log 방화벽, Vault 비밀값, Elasticsearch·Kibana 설치·TLS·설정, 기본 계정, 수집·조회 역할과 계정, ILM·인덱스 템플릿, Kibana 데이터 뷰·대시보드. astra의 tailnet → log 통과 제한. 마지막에 상태·권한·템플릿·방화벽 확인 |
| `fluent-bit.yml` | 물리 호스트 6대, 클러스터 밖 VM (`vm_hosts:vms:!k3s`) | 호스트 Fluent Bit 설치·설정. 마지막에 상태와 호스트별 수신 확인 |

- 처음 실행할 때 Vault에 없는 비밀번호·키는 무작위 값(영문·숫자 40자)으로 만들어 Vault에 먼저 저장한 뒤 쓴다. 있는 값은 바꾸지 않는다. 미리보기에서는 저장하지 않으므로 계정 단계를 건너뛴다.
- 설정·버전·인증서가 바뀌면 Elasticsearch와 Kibana가 재시작된다. 그동안 로그는 송신기 버퍼에 쌓였다가 다시 보내진다.
- 역할·ILM·템플릿·데이터 뷰·대시보드는 서버의 실제 값과 비교해 다를 때만 다시 쓴다. Kibana나 API로 직접 바꾼 값은 다음 실행에서 되돌아간다. 바꾸려면 `roles/efk/defaults/main.yml`을 고친다.

## 계정

모든 비밀번호는 Vault에 있다. 사람은 Kibana `admin` 계정으로 조회와 대시보드 편집을 같이 한다(Grafana·Wazuh와 같은 이름). `elastic`은 Ansible과 장애 대응에만 쓴다. 팀원별 계정은 아직 없다.

| 계정 | 역할 | 권한 | Vault (경로 / 키) |
| --- | --- | --- | --- |
| `elastic` | 기본 관리자 | 전체. Ansible과 장애 대응에만 | `orbit/infra/efk` / `elastic_password` |
| `kibana_system` | Kibana 내부 | Kibana가 Elasticsearch에 접속 | `orbit/infra/efk` / `kibana_system_password` |
| `fluentbit_k8s` | `orbit_k8s_writer` | `orbit-k8s-*`, `orbit-host-*` 문서 생성만 (Pod 로그, 노드 journald) | `orbit/k3s/fluent-bit` / `password` |
| `fluentbit_host` | `orbit_host_writer` | `orbit-host-*` 문서 생성만 | `orbit/infra/efk` / `fluentbit_host_password` |
| `admin` | `orbit_log_admin` | 두 인덱스 읽기, Kibana default 공간 전체(대시보드·시각화·저장된 검색 만들기·고치기). 인덱스 삭제·템플릿·ILM·계정 관리는 못 함 | `orbit/infra/efk` / `kibana_admin_password` |
| `grafana_viewer` | `orbit_grafana_viewer` | 두 인덱스 읽기, 클러스터 상태(`monitor`) | `orbit/infra/efk` / `grafana_viewer_password` |
| `orbit_query` | `orbit_query_reader` | 두 인덱스 읽기만. io 분석 조회 래퍼가 검색 ([분석 조회 접근](query-access.md)) | `orbit/infra/efk` / `query_reader_password` |

- 2026-12-04 `kibana_viewer`(`orbit_log_viewer`, 읽기 전용)를 `admin`으로 바꿨다. `efk.yml`이 옛 계정과 역할을 지운다. 비밀번호는 새 키 `kibana_admin_password`로 새로 만들어지므로 옛 키 `kibana_viewer_password`는 쓰지 않는다(Vault에서 지워도 됨).
- 데이터 뷰 `orbit-k8s`·`orbit-host`의 이름·패턴·시간 필드는 `admin`으로 바꿔도 다음 `efk.yml` 실행에서 되돌아간다. 대시보드·시각화는 Ansible이 관리하지 않으므로 그대로 남는다.
- 쓰기 계정은 문서 생성(`create_doc`)만 할 수 있다. 덮어쓰기·삭제·템플릿·ILM 관리 권한은 없다. 템플릿과 ILM은 Ansible이 `elastic`으로 관리한다.
- Kibana 암호화 키 3개(`kibana_security_key`, `kibana_saved_objects_key`, `kibana_reporting_key`)도 `orbit/infra/efk`에 있다. 바꾸면 Kibana 로그인 세션과 암호화된 저장 객체를 다시 만들어야 하므로 바꾸지 않는다.
- 비밀번호를 바꾸려면 Vault 값을 바꾼 뒤 `efk.yml`을 실행한다. 로그인이 안 되는 계정은 Vault 값으로 다시 맞춘다. `fluentbit_host`를 바꾸면 `fluent-bit.yml`도 실행한다. `fluentbit_k8s`는 ESO가 k3s Secret을 갱신한 뒤 DaemonSet을 재시작해야 한다. `elastic`은 자동으로 맞추지 않는다(플레이북이 멈추고 방법을 알려 줌).

### Vault 준비

이 문서의 Vault 조회 예제는 모두 astra 개인 계정에서, 아래를 먼저 실행한 셸에서 한다. 인증서 스크립트는 토큰을 `~/.orbit/vault-token` 파일에만 저장하므로 셸마다 `VAULT_TOKEN`으로 내보내야 Vault CLI가 쓴다. 플레이북 예제 끝의 `unset VAULT_TOKEN` 뒤나 새 셸에서도 다시 한다.

```bash
~/orbit-infrastructure/scripts/orbit-ssh-cert.sh          # 토큰이 10분 넘게 남았으면 그대로 씀. 만료됐으면 GitHub PAT를 물음
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
export VAULT_ADDR=https://vault.orbit-labs.space:8200 VAULT_CACERT=/opt/vault/tls/vault-ca.crt
vault token lookup -format=json | jq '.data.ttl'          # 남은 초. 숫자가 나오면 준비됨
```

끝나면 `unset VAULT_TOKEN`.

### 값 확인

[Vault 준비](#vault-준비) 후. 화면에 남기지 않도록 변수로만 받는다:

```bash
P=$(vault kv get -mount=secret -field=kibana_admin_password orbit/infra/efk) && [ -n "$P" ] && echo ok
# 이 셸에서 $P를 사용한 뒤
unset P
```

## Kibana 접속

Kibana는 공개하지 않는다. 팀원은 Tailscale에 연결한 뒤 `https://kibana.orbit-labs.space`로 접속하고, rp-core nginx(`vip-rp-int` `10.10.20.101`)가 log 5601로 넘긴다 ([내부 리버스 프록시](reverse-proxy.md)). Kibana `server.publicBaseUrl`은 `efk_kibana_public_url`(이 이름)을 쓴다. `efk_kibana_url`은 Ansible이 Kibana API에 접속할 때 쓰므로 내부망 주소 그대로 둔다.

```
팀원 Mac ─Tailscale─▶ rp-core nginx 10.10.20.101:443 ─▶ log 10.10.30.1:5601
```

1. Tailscale을 켠다.
2. 브라우저에서 `https://kibana.orbit-labs.space`에 접속한다.
3. `admin`과 Vault의 `kibana_admin_password`로 로그인한다.
4. Discover에서 데이터 뷰 `orbit-k8s (k3s Pod)` 또는 `orbit-host (호스트 journald·파일)`를 고르거나, Analytics → Dashboards에서 [대시보드](#대시보드)를 연다.

세 곳을 모두 통과해야 열린다.

| 관문 | 설정 | 관리 |
| --- | --- | --- |
| Tailscale ACL | 팀원 기기 → `10.10.20.101:443` 허용 (rp-core `vip-rp-int`). VM 직통 5601은 막힘 | Tailscale 관리 콘솔 (tailnet 관리자) |
| astra mangle `ORBIT-TS-EFK` | tailnet → log는 TCP 22·5601과 ping만 통과 | `efk.yml` |
| log `ORBIT-EFK` | 5601은 astra와 rp-core 두 대에서만 | `efk.yml` |

인증서 경고: 브라우저가 보는 인증서는 rp-core nginx의 자체 서명 인증서라 처음에는 경고한다 ([내부 리버스 프록시](reverse-proxy.md)). 아래 efk CA는 관리자가 `https://10.10.30.1:5601`로 직접 접속할 때만 쓴다. CA는 공개 인증서라 어느 호스트에서 복사해도 된다. 신뢰는 시스템 전체가 아닌 로그인 키체인에만 넣는다.

```bash
# Mac에서
scp <계정>@10.10.0.200:/etc/fluent-bit/efk-ca.crt ~/Downloads/efk-ca.crt
security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db ~/Downloads/efk-ca.crt
```

CA를 신뢰하면 이 CA로 서명된 인증서는 모두 믿게 된다. CA 개인키는 log의 `/etc/elasticsearch/tls`에만 있고 root만 읽는다. 신뢰를 지우려면 키체인 접근에서 `ORBIT EFK CA`를 삭제한다.

## 대시보드

`efk.yml`이 `roles/efk/files/kibana/<ID>.ndjson`을 Kibana 저장 객체 API로 넣는다(#146). 서버 값과 파일을 비교해 다른 파일만 덮어쓴다. 데이터 뷰는 파일에 넣지 않고 ID(`orbit-host`, `orbit-k8s`)로만 참조한다.

| 대시보드 (ID) | 데이터 뷰 | 패널 |
| --- | --- | --- |
| `[Infra] 호스트 로그` (`orbit-host-logs`) | `orbit-host` | 호스트별 로그량, SSH 로그인 실패(숫자·추이), warning 이상(추이·출처 상위), SSH 로그인 성공, sudo 사용(실행 명령), k3s·keepalived 경고, etcd 지연 경고, API VIP를 가져간 노드(keepalived MASTER), API 확인 실패(keepalived FAULT), 네트워크 변경, 인프라 서비스 경고, 최근 warning 이상 로그. 필터: 클러스터, 호스트, 유닛 |
| `[Service] k3s 로그·이벤트` (`orbit-k8s-logs`) | `orbit-k8s` | Pod 로그: 클러스터·네임스페이스별 로그량, 에러 로그 추이, 에러가 많은 Pod, 컨테이너별 경고·에러, 로그가 많은 Pod, 최근 에러 로그. 이벤트: BackOff·FailedScheduling·Unhealthy·Evicted·FailedMount 기록 수, Warning 이벤트 추이·이유별(최대 반복 횟수)·대상별, 최근 Warning 이벤트. 업데이트 실패: 실패 사유별 추이, 실패 상세 상위(실패 사유·건수·차량 수). 필터: 클러스터, 네임스페이스, 컨테이너, 캠페인 |
| `[Service] CDN Edge 접근 로그` (`orbit-cdn-edge-logs`) | `orbit-k8s` | 요청 수, 5xx 비율, 4xx 비율(410 제외), 캐시 HIT 비율, 거부 요청, 전송량, 상태 코드별·Edge별 요청, 캐시 결과, Edge별 현황(HIT·5xx 비율, 전송량), 거부·실패 이유(클라이언트 끊김 499 포함), Origin 응답(Origin까지 간 요청), Origin 5xx(502·504·그 밖), 요청 처리 시간 p50·p95·p99, 요청 많은 경로(전송량·p95·p50), 4xx·5xx가 많은 경로, 최근 4xx·5xx 요청. 필터: 클러스터, Edge, 캐시, 메서드 |

- 기본 시간 범위는 최근 24시간이다(보관 30일).
- Pod 로그와 이벤트는 같은 인덱스에 있어 패널마다 `NOT kubernetes.event.reason : *`(Pod 로그)와 `kubernetes.event.reason : *`(이벤트)로 나눈다.
- 레벨이 들어간 패널은 `level` 필드를 먼저 본다(#187).
  - 호스트 로그는 호스트 Fluent Bit이 모든 문서에 `level`을 채운다([로그 레벨](#로그-레벨-level)). warning 이상은 `level : ("warn" or "error")`다. journald PRIORITY는 서비스가 오류도 6(info)으로 남기는 경우가 많아 쓰지 않는다.
  - Pod 로그는 orbit-server와 CDN Edge만 `level`을 채운다. 나머지는 본문의 레벨 표기로 찾는다. 에러는 `level=error`·`level=fatal`·`level=panic`·CoreDNS `ERROR plugin/errors`, 경고는 `level=warn`·`level=warning`을 더한다. 검색은 문장부호·대소문자를 무시해서 `level=error` 한 문구로 logfmt `level=ERROR`와 JSON `"level":"error"`가 같이 잡힌다.
  - 단어 `ERROR`·`Exception`은 쓰지 않는다. Prometheus WARN 줄의 `Error on ingesting ...`과 orbit-server WARN 줄의 예외 이름이 에러로 잡혀, 에러 패널의 9할 이상이 경고였다. `level`이 있는 문서는 본문을 보지 않는다.
  - `[WARN]`처럼 대괄호로만 레벨을 쓰는 로그(traefik 등)는 단어 warn과 구별할 수 없어 빠진다.
- stderr는 Go 앱(Argo CD, Prometheus 등)이 일반 로그도 남겨 오류를 뜻하지 않는다. 그래서 stderr 패널 대신 컨테이너별 경고·에러를 둔다.
- Kubernetes 이벤트 문서는 이벤트가 갱신될 때마다 그때까지의 누적 횟수(`kubernetes.event.count`)를 담아 새로 생긴다. 그래서 숫자 패널은 기록(문서) 수를 세고, 이유별 표는 횟수 합이 아니라 최대 반복 횟수를 보인다. 합하면 같은 반복이 여러 번 더해진다.
- 호스트 대시보드 조건:
  - k3s·keepalived 경고는 etcd의 느린 요청 경고(`apply request took too long`, `request stats`, `waiting for ReadIndex response took too long`, `ignored out-of-date read index response`)를 빼고, 이것만 etcd 지연 경고 패널에서 센다. 7일 15만 건 대부분이 cdn-main이라 같이 두면 다른 경고가 묻힌다.
  - SSH 로그인 실패는 `sshd`의 `Certificate invalid`·`Failed password`·`Invalid user` 줄이다. 인증서 실패 한 번에 남는 `Connection closed ... [preauth]` 줄은 세지 않는다.
  - sudo 사용은 실행 명령 줄(`COMMAND`)만 센다. PAM 세션 열기·닫기 줄은 빠진다.
  - keepalived는 `Entering MASTER STATE`(VIP를 가져감)와 `Entering FAULT STATE`(API 확인 실패)를 나눠 센다.
  - 인프라 서비스 경고에는 Elasticsearch 서버 로그 파일(`orbit-efk_server.json`)도 들어간다. 파일 로그는 `systemd.unit`이 없어 유닛 칸이 `(null)`로 나온다.
  - 레벨 패널은 `fluent-bit.yml`을 적용한 뒤 들어온 로그부터 채워진다. 그 전 로그는 `level`이 없어 빠진다.
- `message`는 검색만 되고 집계는 안 된다. SSH·keepalived 패널은 문구로 걸러 건수만 센다.
- 업데이트 실패 패널은 orbit-server 업데이트 결과 로그 중 `parsed.server.failure_reason`이 있는 문서(실패)만 센다(#175). 차량 수는 `parsed.server.vehicle_id` 고유 수(근삿값)다. 실패 상세는 문자열 그대로 묶어서, 같은 원인이라도 URL의 Edge·차종·버전이 다르면 다른 줄로 나온다. 캠페인 필터로 좁혀 본다.
- 캠페인 필터를 고르면 `campaign_id`가 없는 Pod 로그·이벤트 패널은 비어 보인다.
- `cluster`, `kubernetes.event.*`는 템플릿 변경 뒤 인덱스(`*-2026.12.05`)부터 있다. 그 전 기간은 빈 칸으로 나온다. `parsed.server.failure_reason`·`failure_detail`도 템플릿을 적용한 다음 날 인덱스부터 집계된다.
- CDN Edge 대시보드는 패널마다 `parsed.nginx.status : *`로 접근 로그만 센다. 같은 컨테이너의 Nginx 오류 로그는 `parsed.nginx`가 없어 빠진다(#174).
- 4xx 비율은 410(`expired`·`revoked`)을 뺀다. 폐기·만료된 펌웨어를 정상적으로 거부한 것이라 거부 요청·거부·실패 이유에서 본다. 분모는 전체 접근 로그다.
- 거부·실패 이유는 `reason` 값을 목록(`signature`, `expired`, `revoked`, `unknown_kid`, `method`, `origin_not_found`)으로 나눈다. orbit-cdn-edge에 새 값이 생기면 "그 밖의 이유"로 묶여 나오므로 생성기의 목록(`REASONS`)에 더한다. 499(응답 전에 클라이언트가 끊음)는 `reason`이 없어 "클라이언트 끊김 (499)"로 따로 센다. MISS 요청이 캐시 잠금을 오래 기다리다 끊긴 경우 등이다.
- 캐시 HIT 비율의 분모는 `parsed.nginx.cache`가 있는 요청이다. 서명·만료·차단 등으로 거부된 요청은 캐시를 거치지 않아 빠진다.
- 요청 처리 시간(`request_time`)은 응답을 다 보낼 때까지라 큰 펌웨어 파일은 전송 시간이 포함된다. 느린 순으로 뽑으면 큰 파일만 올라오므로 느린 경로 순위는 두지 않고, 요청 많은 경로의 p95·p50을 같은 경로끼리 비교한다.
- Origin 5xx는 `upstream_status` 기준이다(Edge가 돌려준 `status`가 아님). 재시도하면 `502, 200`처럼 한 문자열로 와서 `*502*`처럼 와일드카드로 센다. 재시도해 성공한 요청도 502·504에 들어간다.
- `remote_addr`, `kid`, `user_agent`는 템플릿에 없어 집계할 수 없다(`_source`에만 남음). 필요하면 템플릿에 필드를 더한다.

### 고치기

대시보드와 저장된 검색은 `managed: true`라 화면에서 바로 고칠 수 없고, 복제해서 고친다. 고친 것은 저장소 파일에 넣어야 남는다. 서버에서 API로 직접 바꾼 값은 다음 `efk.yml` 실행에서 되돌아간다.

1. 대시보드 오른쪽 위 메뉴에서 Duplicate로 복제하고, 복제본을 고쳐 저장한다.
2. Stack Management → Saved objects에서 복제본만 골라 Export한다(Include related objects 끔).
3. 내보낸 줄을 원래 ID·제목·`managed`로 바꿔 저장소 파일의 대시보드 줄과 바꾼다. 수정 시각 등 바뀌는 값은 뺀다.

   ```bash
   jq -c --arg id orbit-k8s-logs --arg title '[Service] k3s 로그·이벤트' \
     '{type, id: $id, managed: true, coreMigrationVersion, typeMigrationVersion, attributes: (.attributes | .title = $title), references}' \
     export.ndjson
   ```

4. 저장된 검색을 고쳤으면 Discover에서 같은 방법(Save as new → Export → 원래 ID)으로 바꾼다.
5. PR 머지 뒤 `efk.yml`을 실행하고, 복제본은 Saved objects에서 지운다.

- 패널을 새로 만들 때 데이터 뷰는 `orbit-host`, `orbit-k8s`를 고른다(화면 이름 `orbit-host (호스트 journald·파일)` 등). 임시 데이터 뷰(ad hoc)로 만들면 파일에 데이터 뷰가 따로 들어간다.
- 새 대시보드를 추가하면 `roles/efk/defaults/main.yml`의 `efk_kibana_dashboards`에 파일 이름(= 대시보드 ID)을 더한다.
- Kibana 버전을 올리면 마이그레이션으로 서버 값이 파일과 달라져 매번 `changed`가 난다. 새 버전에서 두 ID를 다시 Export해 위 3번처럼 파일을 바꾼다.
- `admin`이 화면에서 새로 만든 대시보드는 Ansible이 관리하지 않으므로 그대로 남는다(log VM을 다시 만들면 사라짐).

## 인덱스와 보관

| 항목 | 값 |
| --- | --- |
| 인덱스 | 날짜별 `orbit-k8s-YYYY.MM.DD`(k3s Pod 로그와 Kubernetes 이벤트), `orbit-host-YYYY.MM.DD`(노드·astra·VM journald와 파일). 날짜는 UTC |
| 템플릿 | `orbit-logs` (두 패턴, 우선순위 200). primary 1, replica 0, `index.mapping.ignore_malformed: true` |
| ILM | `orbit-logs-7d`. 만든 지 30일 뒤 삭제(이름의 7d는 처음 값. 이미 있는 인덱스가 이 이름을 가리켜 이름은 그대로 둠). rollover·쓰기 alias 없음 |
| Kibana 데이터 뷰 | `orbit-k8s`, `orbit-host` (시간 필드 `@timestamp`, 인덱스가 없어도 있음) |

- 템플릿을 바꾸면 그 뒤에 새로 만들어지는 인덱스(보통 다음 날)부터 적용된다. 이미 있는 인덱스는 그대로다.
- 보관 기간은 `roles/efk/defaults/main.yml`의 `efk_retention`이다. 12/28 반납 전 백업까지 12/14 부하 시험 로그를 남기려고 7d에서 30d로 올렸다. 정책을 바꾸면 이미 있는 인덱스도 새 삭제 시점을 따른다.
- 보관 기간이 지나 Elasticsearch에서 지워진 로그도 각 호스트 journald(용량 기준, 기본 디스크의 최대 10%)에 남아 있으면 `journalctl`로 볼 수 있다.

## 필드

정의한 필드만 검색·집계할 수 있다(`dynamic: false`). 나머지는 `_source`에만 남는다. 송신 측은 아래 이름을 지켜야 한다. 같은 이름을 문자열과 객체로 섞어 보내면(예: `host`를 문자열로) 문서가 거부된다.

| 필드 | 타입 | 용도 |
| --- | --- | --- |
| `@timestamp` | date | 시간 |
| `message` | match_only_text | 원문. k3s 컨테이너 원문 `log`도 `message`로 바꿔 보냄 |
| `level` | keyword | 정규화한 로그 레벨 (`debug`, `info`, `warn`, `error` 등) |
| `stream` | keyword | `stdout`, `stderr` |
| `host.name` | keyword | 보낸 호스트 (노드·VM 이름) |
| `cluster` | keyword | k3s 클러스터 이름 (`ota-main`, `ota-sub`, `cdn-main`, `cdn-sub`). 클러스터 Fluent Bit이 Pod 로그·노드 journald·이벤트에 붙인다. 호스트 Fluent Bit은 붙이지 않는다 |
| `kubernetes.namespace_name`, `pod_name`, `container_name`, `host` | keyword | Pod 메타데이터 |
| `kubernetes.labels` | flattened | 라벨. `kubernetes.labels.app`으로 검색. 키에 점·슬래시가 있어도 됨 |
| `kubernetes.event.reason`, `type` | keyword | Kubernetes 이벤트 이유(`BackOff`, `FailedScheduling` 등), 종류(`Normal`, `Warning`) |
| `kubernetes.event.count` | long | 같은 이벤트가 반복된 횟수 |
| `kubernetes.event.involved_object.kind`, `name` | keyword | 이벤트 대상 (`Pod`, `Deployment` 등과 이름) |
| `kubernetes.event.reporting_component` | keyword | 이벤트를 남긴 곳 (`kubelet`, `default-scheduler` 등) |
| `systemd.unit` | keyword | journald `_SYSTEMD_UNIT` |
| `syslog.identifier` | keyword | journald `SYSLOG_IDENTIFIER` (`sudo`, `sshd`, `kernel` 등) |
| `syslog.priority` | byte | journald `PRIORITY` (0 emerg ~ 7 debug, 4 이하가 warning 이상) |
| `file.path` | keyword | 파일 입력의 원본 경로 |
| `parsed.nginx.status`, `parsed.nginx.bytes` | long | CDN Nginx 상태 코드, 응답 본문 크기(`$body_bytes_sent`) |
| `parsed.nginx.cache` | keyword | CDN Nginx 캐시 결과(`$upstream_cache_status`, `HIT`·`MISS` 등) |
| `parsed.nginx.reason` | keyword | CDN Edge 거부·실패 이유(`$edge_reason`: `signature`, `expired`, `revoked`(차단 목록), `unknown_kid`, `method`, `origin_not_found`). 정상 요청은 필드 없음 |
| `parsed.nginx.edge_id`, `parsed.nginx.method`, `parsed.nginx.path` | keyword | Edge ID(`$edge_id`), 요청 방식, 차량이 요청한 경로(`/<edge>/firmware/...`, 쿼리 없음). orbit-cdn-edge 1.1.0까지는 검증을 통과한 요청(200)과 404가 `/__origin`으로 남았다(orbit-cdn-edge#8, 1.1.1부터 고침) |
| `parsed.nginx.request_time` | float | 요청 처리 시간(`$request_time`, 초) |
| `parsed.nginx.upstream_status` | keyword | Origin 응답 코드(`$upstream_status`). 재시도 때 `502, 200`처럼 여러 값이 한 문자열로 와서 숫자로 두지 않는다. 캐시 HIT는 필드 없음 |
| `parsed.server.request_id`, `http_method`, `route` | keyword | orbit-server 요청 ID(`X-Request-Id`), 요청 방식, 라우트 패턴(원본 경로 아님). 요청 밖 로그(스케줄러 등)는 필드 없음 |
| `parsed.server.logger`, `parsed.server.thread` | keyword | 로거 이름, 스레드 이름 |
| `parsed.server.vehicle_id`, `campaign_id`, `artifact_id`, `edge_id` | keyword | 서비스 로그가 key-value로 남긴 값. 남긴 로그에만 있음 |
| `parsed.server.failure_reason` | keyword | 업데이트 실패 사유(`DOWNLOAD_FAILED`, `HASH_MISMATCH`, `SIGNATURE_INVALID`, `DOWNGRADE_REJECTED`). 업데이트 결과 로그 중 실패에만 있음(orbit-server#247) |
| `parsed.server.failure_detail` | keyword | 차량이 보낸 실패 상세(최대 500자). URL 쿼리(서명)는 서버가 `?****`로 가린다. 상세가 없으면 필드 없음 |
| `parsed.server.error_type` | keyword | 예외 클래스 |
| `parsed.server.error_message` | match_only_text | 예외 메시지. 스택 트레이스는 `message` 뒤에 붙는다 |

- 숫자 필드에 `-` 같은 값이 오면 문서는 저장되고 그 필드만 버려진다(`ignore_malformed`).
- `host.name`처럼 점이 들어간 이름으로 보내면 Elasticsearch가 객체로 색인한다. `_source`에는 보낸 모양(`"host.name"`) 그대로 남는다.

### Grafana 경보 검색 기준

Kibana Discover에서 `orbit-k8s`(`orbit-k8s-*`) 또는 `orbit-host`(`orbit-host-*`) 데이터 뷰를 선택한다. 시간 필드는 `@timestamp`다. 아래 검색식은 Discover의 KQL 기준이며, 수치 조건은 Grafana가 매분 평가한다. 알림을 조사할 때는 Grafana의 평가 시각에 맞춰 Discover의 시간 범위를 조정한다.

| 규칙 | Discover 데이터 뷰 및 KQL | Grafana 조건 | 등급 |
| --- | --- | --- | --- |
| Edge 차단 급증 | `orbit-k8s` · `parsed.nginx.reason: ("revoked" OR "signature" OR "expired")` | 최근 5분 합계 > 100 | warning |
| Edge 5xx 급증 | `orbit-k8s` · `parsed.nginx.status >= 500 AND parsed.nginx.status <= 599` | 최근 5분 합계 > 20 | warning |
| 커널 메모리 부족 종료 | `orbit-host` · `syslog.identifier: "kernel" AND message: "Out of memory"` | 최근 5분 합계 > 0 | warning |
| 연결 추적 테이블 포화 | `orbit-host` · `syslog.identifier: "kernel" AND message: "nf_conntrack: table full"` | 최근 5분 합계 > 0 | critical |
| 디스크 I/O 오류 | `orbit-host` · `syslog.identifier: "kernel" AND message: "I/O error"` | 최근 5분 합계 > 0 | critical |
| keepalived MASTER 진입 | `orbit-host` · `systemd.unit: "keepalived.service" AND message: "Entering MASTER STATE"` | 최근 5분 합계 > 0 | warning |
| k3s etcd 리더 변경 | `orbit-host` · `systemd.unit: "k3s.service" AND message: "raft.node" AND message: "elected leader"` | 최근 5분 합계 > 0 | warning |
| 호스트 로그 미수집 | `orbit-host` · `host.name: "<호스트 이름>"` | 최근 10분 합계 < 1 또는 No Data | warning |

미수집 감시 대상은 `astra`, `metric`, `vault`와 `cdn-main-1~3`, `cdn-sub-1~3`, `ota-main-1~3`, `ota-sub-1~3`의 총 15대다. 새 호스트를 추가하기 전에 정상 운영 중 10분 구간마다 수집되는지 확인한다. 경보가 오면 해당 호스트의 최신 로그 시각과 다른 호스트의 같은 시간대 수집 상태를 비교한다. Grafana에 `Error`가 표시되면 Elasticsearch 데이터 소스와 조회 오류를 확인한다.

Fluent Bit 전송 실패 경보는 Grafana **Explore → Prometheus**에서 `job="fluent-bit"`인 `fluentbit_output_errors_total` 또는 `fluentbit_output_retries_failed_total`의 최근 5분 증가분이 0을 초과하면 warning으로 평가한다. 이 카운터의 중앙 조회 범위는 k3s 4개 클러스터다. Discord의 [Fluent Bit 조사 링크](https://kibana.orbit-labs.space/app/r/s/lzgye)는 `orbit-host`에서 `systemd.unit: "elasticsearch.service" AND level: ("warn" OR "error")`로 수신 측 Elasticsearch를 확인하는 데 쓴다.

새 조사 링크가 필요하면 Discover에서 데이터 뷰와 KQL을 적용한 뒤 **Save → 제목 입력 → Save and add to library**로 세션을 저장한다. 상단 메뉴에서 **Share → Copy link**로 링크를 복사해 규칙의 `annotations.kibana_url`에 넣는다. 링크를 새 탭에서 열어 데이터 뷰, 쿼리, 시간 범위가 의도대로 복원되는지 확인한다. 기존 링크는 [이벤트 규칙 YAML](../ansible/roles/lgtm/files/grafana-alerting/orbit-log-rules.yml)과 [호스트 규칙 YAML](../ansible/roles/lgtm/files/grafana-alerting/orbit-host-log-silence.yml)에서 확인할 수 있다. [Elastic Discover 세션 저장](https://www.elastic.co/docs/explore-analyze/discover/save-open-search)

## 호스트 Fluent Bit (물리 호스트, 클러스터 밖 VM)

| 호스트 | journald | 파일 |
| --- | --- | --- |
| 공통 | `ssh.service`, `prometheus-node-exporter`, 식별자 `sshd`·`sudo`, 커널 warning(PRIORITY 4) 이상 | |
| 물리 호스트 6대 | `libvirtd`, `virtlogd`, `systemd-networkd`, `orbit-net-revert`, 식별자 `wpa_supplicant`·`orbit-net` | astra만 `/var/log/libvirt/qemu/*.log` |
| astra | `tailscaled`, `smartmontools` | |
| VM | cloud-init 유닛 4개 | |
| vault | `vault` | |
| log | `elasticsearch`, `kibana` | `/var/log/elasticsearch/orbit-efk_server.json` (JSON을 풀어서) |
| metric | `prometheus`, `prometheus-alertmanager`, `grafana-server` | |

- 처음 제외: Vault 감사 로그(Wazuh 연동 계획), astra의 PostgreSQL·Samba·Docker, `systemd-resolved`, 백업 작업. wazuh 스택 로그는 스택을 설치할 때 `roles/fluent_bit/defaults/main.yml`에 추가한다(lgtm은 #43에서 추가). astra에는 `orbit-gw-watch`가 없다(워커 노드에만 있어 k3s 쪽에서 수집).
- journald 조건은 OR로 묶인다. 커널은 `_TRANSPORT=kernel`로 받고, PRIORITY 5~7은 버린다.
- 보내는 필드는 `message`, `level`, `host.name`, `systemd.unit`, `syslog.identifier`, `syslog.priority`, `file.path`뿐이다. 나머지 journald 필드는 버린다.

### 로그 레벨 (`level`)

Lua 필터 `/etc/fluent-bit/log_level.lua`(`roles/fluent_bit/files/log_level.lua`)가 모든 호스트 로그에 `level`을 채운다(#187). 많은 서비스가 오류도 journald PRIORITY 6(info)으로 남겨 레벨이 본문에만 있기 때문이다. 아래 순서로 처음 알아본 값을 쓴다.

| 순서 | 출처 | 예 |
| --- | --- | --- |
| 1 | Elasticsearch 서버 로그 JSON의 `log.level` | `"log.level":"WARN"` |
| 2 | klog 접두사 (k3s, kubelet 등) | `E1209 02:08:11.123 ...` |
| 3 | Vault | `2026-12-09T02:08:11Z [ERROR] ...` |
| 4 | Kibana | `[2026-12-09T02:08:11][WARN ][plugins] ...` |
| 5 | 맨 앞 대문자 단어와 콜론 | `ERROR: ...` |
| 6 | 본문의 logfmt `level=` 또는 JSON `"level":` 중 앞에 나온 것 | `level=warn msg=...`, `{"level":"error",...}` |
| 7 | journald PRIORITY | 0~3 error, 4 warn, 5~6 info, 7 debug |

- 값은 `debug`, `info`, `warn`, `error` 네 가지로 맞춘다. `warning`→`warn`, `err`·`fatal`·`panic`·`crit`·`alert`·`emerg`→`error`, `notice`→`info`, `trace`→`debug`. 알 수 없는 값은 다음 순서로 넘어간다.
- 클러스터 VM의 노드 journald(`node.journal`)에도 같은 규칙을 넣는다(orbit-gitops#125).
- 버퍼: `/var/lib/fluent-bit` (읽기 위치 DB와 파일 버퍼). 상한 512M, log만 64M. 재시도는 제한 없음. 상한에 닿으면 오래된 청크부터 버린다. 처음 시작할 때 이전 journal은 읽지 않는다.
- 비밀번호는 `/etc/default/fluent-bit`(root `0600`) 환경 변수로만 넣는다. 설정 파일 `/etc/fluent-bit/fluent-bit.conf`에는 값이 없다.
- 상태: 각 호스트 안에서 `curl -s http://127.0.0.1:2020/api/v1/health` → `ok`. 오류는 `sudo journalctl -u fluent-bit -n 50 --no-pager`.

## orbit-gitops#46 (k3s Fluent Bit)에 필요한 값

| 항목 | 값 |
| --- | --- |
| 주소 | `https://10.10.30.1:9200` |
| CA | efk-ca.crt (공개 인증서. astra `/etc/fluent-bit/efk-ca.crt`에서 복사해 ConfigMap 등으로 넣어도 됨) |
| 계정 | `fluentbit_k8s`. 비밀번호는 Vault `secret/orbit/k3s/fluent-bit`의 `password` (ESO `remoteRef.key: orbit/k3s/fluent-bit`, `property: password`) |
| 인덱스 | Pod 로그·Kubernetes 이벤트 `Logstash_Prefix orbit-k8s`, 노드 journald `Logstash_Prefix orbit-host`. `Logstash_Format On`, `Logstash_DateFormat %Y.%m.%d` |
| 출발지 | log 방화벽은 9200을 인벤토리 호스트 주소에서만 받는다(클러스터 VM 포함). Pod에서 나가는 패킷이 노드 IP로 SNAT돼야 한다 |

Elasticsearch 출력에 아래 설정이 필요하다. 호스트 Fluent Bit(`roles/fluent_bit/templates/fluent-bit.conf.j2`)과 같다. classic 설정은 줄 맨 앞의 `#`만 주석으로 보므로, 값 뒤에 설명을 붙이지 않는다.

```
tls                  On
tls.verify           On
# 인증서 IP SAN 10.10.30.1로 주소까지 확인 (5.1.5에서 확인)
tls.verify_hostname  On
tls.ca_file          <efk-ca.crt 경로>
Suppress_Type_Name   On
# 쓰기 계정은 create_doc만 가능
Write_Operation      create
# 재전송해도 같은 ID → 409를 성공으로 처리, 중복 저장 없음
Generate_ID          On
Retry_Limit          no_limits
```

- 필드는 위 [필드](#필드) 표를 따른다. 컨테이너 원문 `log`는 `message`로 바꾸고, journald는 `systemd.unit`, `syslog.identifier`, `syslog.priority`, `host.name`으로 바꿔 보낸다.
- 모든 문서에 `cluster`(클러스터 이름)를 붙인다.
- Kubernetes 이벤트는 `orbit-k8s`에 함께 보내고 `kubernetes.event.*`로 바꿔 보낸다. 내용은 `message`, 이벤트의 namespace는 `kubernetes.namespace_name`, 대상은 `kubernetes.event.involved_object.kind`·`name`, 남긴 곳은 `kubernetes.event.reporting_component`로 넣는다. `reportingComponent`가 비어 있는 이벤트가 있으면 `source.component`를 쓴다.
  Fluent Bit 이벤트 입력이 보내는 원래 이름(`reason`, `involvedObject`, `reportingComponent` 등)은 템플릿에 없어 검색되지 않는다. 이벤트는 클러스터에 하나뿐이므로 클러스터마다 한 곳에서만 수집한다.
- Pod 로그만 보려면 이벤트를 뺀다(KQL `NOT kubernetes.event.reason:*`).
- `Replace_Dots`는 끈 채로 둔다(기본값). `kubernetes.labels`는 flattened라 키에 점이 있어도 된다.
- `parsed.nginx.bytes`는 응답 본문 크기(`$body_bytes_sent`)로 고정한다. Grafana 담당자와 공유한다.
- orbit-server 로그(Spring Boot ECS JSON)는 `log.level`을 소문자로 `level`에, 로그 문장을 `message`에 넣고, 요청·key-value 값은 `parsed.server.*`(snake_case)로 옮겨 보낸다. 템플릿에 없는 key-value도 `parsed.server.*`로 옮기지만 `_source`에만 남는다. JSON이 아닌 줄(JVM 시작 메시지 등)은 원문 그대로 보낸다.
- CDN Edge 접근 로그(orbit-cdn-edge `log_format edge`, JSON)는 모든 필드를 `parsed.nginx.*` 아래로 옮겨 보낸다. 빈 값과 `-`는 필드를 넣지 않는다(빈 문자열도 집계에 값으로 잡히기 때문). 템플릿에 없는 필드(`remote_addr`, `kid`, `user_agent` 등)는 `_source`에만 남는다.

## Grafana (metric)에 필요한 값

| 항목 | 값 |
| --- | --- |
| 데이터 소스 | Elasticsearch, URL `https://10.10.30.1:9200` (log 방화벽이 metric `10.10.30.2`에서 허용) |
| 계정 | `grafana_viewer`. 비밀번호는 Vault `secret/orbit/infra/efk`의 `grafana_viewer_password` |
| TLS | CA efk-ca.crt로 검증 (`tlsAuthWithCACert`) |
| 인덱스 | `orbit-k8s-*`, `orbit-host-*`, 시간 필드 `@timestamp` |

## 방화벽

| 위치 | 규칙 | 이유 |
| --- | --- | --- |
| log `ORBIT-EFK` (filter INPUT 맨 앞) | 9200: 물리 호스트 6대와 VM 전체(fw 쌍은 관측 구역 주소 `.252`·`.253`), 인벤토리 밖 io `10.10.10.207`(`efk_fw_allow`의 `ips`, [분석 조회](query-access.md)). 5601: astra, rp-core 두 대. 둘 다 `lo` 허용. 나머지 DROP. 22 등 다른 포트는 건드리지 않음 | 송신기·Grafana만 9200, 사람은 rp-core 경유(이전 중에는 astra)로만 5601 |
| astra `ORBIT-TS-EFK` (mangle FORWARD 맨 앞) | `tailscale0` → `10.10.30.1`는 TCP 22·5601과 ICMP만, 나머지 DROP | 서브넷 라우터 SNAT 때문에 log에서는 tailnet 접속과 astra가 같은 IP로 보여 구분할 수 없음 |

- astra 규칙을 filter가 아닌 mangle에 둔 이유: Tailscale은 재시작할 때 filter FORWARD 맨 앞에 tailnet 통과를 허용하는 `ts-forward`를 다시 넣는다. mangle은 filter보다 먼저 보고, mangle에서 버린 패킷은 뒤의 허용과 관계없이 버려진다.
- 두 규칙 모두 `iptables-restore`로 한 번에 바꾸고 `netfilter-persistent`로 저장한다(재부팅 뒤 유지). efk는 이때 쓰지 않던 `ufw`가 지워졌다(`iptables-persistent`와 함께 설치 불가).
- 허용 출발지는 인벤토리에서 가져온다(호스트마다 `obs_src_ip`. fw 쌍만 관측 구역 주소). 호스트를 추가하면 `efk.yml`을 다시 실행한다.

확인:

```bash
# log에서
sudo iptables -S INPUT | head -3; sudo iptables -S ORBIT-EFK
# astra에서
sudo iptables -t mangle -S FORWARD | head -3; sudo iptables -t mangle -S ORBIT-TS-EFK
# 팀원 Mac에서 (Tailscale 켠 상태)
nc -vz -G 5 10.10.30.1 5601   # 성공 (ACL 허용 후)
nc -vz -G 5 10.10.30.1 9200   # 실패
```

## 디스크와 용량

watermark는 기본값(85/90/95%)이다. 아래 인덱스 크기 조회는 [Vault 준비](#vault-준비) 후에 한다. watermark는 오래된 로그를 지우지 않고 쓰기를 막으므로 그 전에 대응한다.

| 사용률 | 할 일 |
| --- | --- |
| 70% | 경고. 어느 인덱스·호스트가 큰지 확인하고 팀에 알린다 |
| 80% | 대응. 보관 기간(`efk_retention`)을 줄여 `efk.yml`을 실행하거나, 많이 보내는 출처의 필터를 줄인다. 급하면 가장 오래된 날짜 인덱스를 `elastic`으로 지운다 |
| 85% 이상 | Elasticsearch가 새 샤드 배치를 멈춘다. 90%부터 샤드를 옮기려 하고(단일 노드라 옮길 곳 없음), 95%에서 인덱스가 읽기 전용이 된다 |

```bash
# log에서: 디스크
df -h /var/lib/elasticsearch
# astra에서: 인덱스별 크기 (관리자 계정. 화면에 비밀번호를 남기지 않음). 먼저 Vault 준비
P=$(vault kv get -mount=secret -field=elastic_password orbit/infra/efk) && [ -n "$P" ] && echo ok
printf 'user = "elastic:%s"\n' "$P" | curl -s -K - --cacert /etc/fluent-bit/efk-ca.crt \
  'https://10.10.30.1:9200/_cat/indices/orbit-*?v&s=index&h=index,docs.count,store.size'
printf 'user = "elastic:%s"\n' "$P" | curl -s -K - --cacert /etc/fluent-bit/efk-ca.crt \
  'https://10.10.30.1:9200/_cat/allocation?v'
unset P
```

- 첫 주에는 매일 같은 시각에 인덱스별 크기를 기록해 하루 증가량을 잰다. 7일 보관이 디스크 70% 안에 들어오는지 보고 보관 기간을 정한다. 부하 시험 전에 여유 공간을 다시 확인한다.

## 장애 때

| 증상 | 확인 |
| --- | --- |
| Kibana에 새 로그가 안 보임 | 송신 호스트에서 `curl -s http://127.0.0.1:2020/api/v1/health`, `sudo journalctl -u fluent-bit -n 50 --no-pager`. 401이면 비밀번호(Vault 값과 다름), 403이면 권한, TLS 오류면 CA·인증서 SAN |
| Elasticsearch가 멈춤 | log에서 `sudo systemctl status elasticsearch`, `sudo journalctl -u elasticsearch -n 100 --no-pager`, `sudo tail -n 100 /var/log/elasticsearch/orbit-efk_server.json`. 이때 log 자신의 로그는 Elasticsearch에 들어가지 못하므로 log journal을 직접 본다. 다른 송신기는 버퍼(512M)까지 쌓았다가 복구되면 다시 보낸다 |
| Kibana가 안 열림 | log에서 `sudo systemctl status kibana`, `sudo tail -n 50 /var/log/kibana/kibana.log`. 팀원만 안 되면 Tailscale ACL과 astra `ORBIT-TS-EFK` |
| 디스크가 참 | [디스크와 용량](#디스크와-용량) |

## 사람 식별

astra 서브넷 라우터가 SNAT하므로 tailnet에서 온 SSH 접속은 노드·VM의 sshd 로그에 출발지가 모두 astra 주소(관리 구역은 `10.10.0.200`, 다른 구역은 바깥 다리 `10.10.10.200`)로 남는다. IP로는 사람을 구분할 수 없다. 사람은 로그인 계정명과 SSH 인증서 ID로 식별한다.

```
Accepted publickey for jyvnee from 10.10.0.200 port 43456 ssh2: ED25519-CERT SHA256:... ID github-jyvnee (serial ...) CA ...
```

Kibana에서 `syslog.identifier: sshd and message: "Accepted publickey"`로 찾고 `ID github-<아이디>`를 본다. 공용 `orbit` 계정으로 들어와도 인증서 ID는 남는다. sudo 기록은 `syslog.identifier: sudo`다.

## 적용 기록

날짜는 KST. 실행은 모두 astra 개인 계정(`jyvnee`)에서 했고 Vault 토큰은 본인 GitHub 로그인 토큰을 썼다.

| 날짜 | 작업 | 대상 | 결과 | 비고 |
| --- | --- | --- | --- | --- |
| 2026-11-05 | 설치, TLS, 기본 계정(`elastic`, `kibana_system`) | efk | 미리보기 → 적용 `changed=26` → 재실행 `changed=0`. 9200은 `127.0.0.1`·`10.0.0.205`, 9300은 `127.0.0.1`, 5601은 `10.0.0.205`에서만 받음. astra에서 9200 인증 없이 401, 5601 200 | 첫 미리보기에서 TLS 폴더가 없어 실패해 고침(`acdade6`). Kibana 상태 확인은 재시도 2회 뒤 available |
| 2026-11-06 | 수집·조회 역할과 계정 | efk | 적용(역할 4개, 계정 4개) → 재실행 `changed=0`. 계정 4개 × 쓰기·읽기 × 인덱스 2종 16개 조합이 기대와 같음(`_has_privileges`) | 첫 적용에서 Vault에 새 비밀번호 4개를 저장한 뒤 역할 읽기가 400(GET에 빈 JSON 본문)으로 실패해 고침(`d7ad815`) |
| 2026-11-06 | ILM, 인덱스 템플릿, Kibana 데이터 뷰 | efk | 적용 `changed=3` → 재실행 `changed=0`. 템플릿 시뮬레이션에서 매핑 전체·primary 1·replica 0·ILM 연결 일치, ILM hot·delete(7d), `kibana_viewer`로 데이터 뷰 2개 조회 | 첫 인덱스 `orbit-host-2026.11.06`에 ILM이 붙은 것을 Elasticsearch 로그로 확인 |
| 2026-11-06 | efk 방화벽 `ORBIT-EFK` | efk | 적용 `changed=4`(`iptables-persistent` 설치·`ufw` 제거, 규칙 교체·저장) → 재실행 `changed=0`. astra에서 9200·5601 열림, lgtm에서 5601 시간 초과 | |
| 2026-11-06 | astra tailnet → efk 제한 `ORBIT-TS-EFK` | astra | 미리보기에서 바뀔 규칙만 있고 기존 mangle FORWARD 규칙 없음 → 적용 `changed=2` → 재실행 `changed=0`. 다시 읽은 규칙이 원하는 모양과 같음 | tailnet에서 실제로 막히는지는 아직 확인 안 함 |
| 2026-11-06 | 호스트 Fluent Bit 5.1.5 | astra, efk, lgtm, wazuh | 미리보기(저장소만) → 적용 각 `changed=10` → 재실행 `changed=0`. 4대 상태 `ok`, 호스트별 최근 10분 문서 51~59건. `tls.verify_hostname On`으로 연결 | 아래 수집 내용 확인 참고 |
| 2026-11-09 | efk VM 재부팅 | efk | `systemctl reboot` 뒤 Elasticsearch는 25초 만에 `active`(재시작 0회), Kibana·Fluent Bit `active`. `ORBIT-EFK`가 INPUT에 연결된 채 유지. 두 플레이북 적용 실행 `changed=0`, 확인 단계 통과(계정 16개 조합, 템플릿·ILM, 데이터 뷰, astra 9200·5601 열림, lgtm 5601 막힘), 호스트별 최근 10분 문서 87~1073건 | astra는 재부팅하지 않음(VM·Vault가 같이 내려감). 미리보기(`--check`)에서는 Fluent Bit 저장소 키가 `changed`로 나오는데, `get_url`이 미리보기에서 HEAD만 보내 내용을 비교하지 못해서다. 적용 실행에서는 `ok` |

수집 내용 확인(2026-11-06, astra에서 `kibana_viewer`로 조회):

- 유닛·식별자 조건이 OR로 동작한다. 식별자(`sudo`, `sshd`)와 유닛(astra `tailscaled.service`, `vault.service`)이 함께 들어오고, 설정하지 않은 유닛은 없다.
- 커널: astra `/dev/kmsg`에 시험 메시지 warning(4)·info(6)를 한 줄씩 남겼다. warning 1건만 들어오고 info는 버려졌다. 시험 문서는 ILM으로 7일 뒤 지워진다.
- SSH: lgtm에 새로 접속한 기록이 `ssh.service`/`sshd`로 `Accepted publickey for jyvnee from 10.0.0.201 ... ID github-jyvnee`로 들어왔다.
- efk Elasticsearch 서버 로그: JSON이 풀려 `message`에 로그 문장만 들어왔다(`file.path`는 `orbit-efk_server.json`).
- `host.name` 같은 점이 들어간 필드는 `_source`에 키 그대로 남고 검색·집계는 객체 경로로 된다.

아직 확인할 것:

| 항목 | 조건 |
| --- | --- |
| 팀원 Mac에서 `https://10.10.30.1:5601` 접속, `admin` 로그인, 데이터 뷰 조회 | tailnet 관리자가 ACL에 `10.10.30.1:5601` 추가 |
| 팀원 Mac에서 `nc -vz -G 5 10.10.30.1 9200` 실패 | 지금도 가능 |
| astra 재부팅 뒤 Fluent Bit 자동 시작, `ORBIT-TS-EFK`가 Tailscale 규칙 뒤에도 유지 | astra를 재부팅할 일이 생길 때 |
| 첫 주 인덱스별 크기와 하루 증가량, 7일 보관이 디스크 70% 안에 드는지 | 2026-11-13까지 매일 기록 |

