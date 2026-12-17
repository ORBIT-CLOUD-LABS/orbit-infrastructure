# 분석 조회 접근

[분석 계정 읽기 전용 자격증명과 astra 조회 계정 #260](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/260)

io의 분석 계정(Claude Code, orbit-loadtest #107·#108)은 지표·로그·클러스터 상태를 조회 래퍼 `orbit-query`로만 읽는다. 래퍼는 세 곳에 읽기 전용 자격증명으로 붙는다. 바꾸는 권한은 하나도 주지 않는다.
이 문서는 그 자격증명과 경로 중 이 저장소가 맡는 것을 다룬다. 래퍼 자체와 io 설치는 orbit-loadtest `docs/io-setup.md` "분석 계정과 조회 래퍼"를 따른다. 이름·경로는 그 문서와 같다.

## 구성

| 래퍼 명령 | 붙는 곳 | 자격증명 | 맡는 곳 |
| --- | --- | --- | --- |
| `prom query` | Grafana `https://grafana.orbit-labs.space` (Prometheus 데이터 소스를 거침) | Grafana 보기 전용(Viewer) 서비스 계정 토큰 | 사람이 발급 ([Grafana 토큰](#grafana-토큰)). io → Grafana 경로는 [#266](reverse-proxy.md#이름) |
| `search` | Elasticsearch `https://10.10.30.1:9200` (log) | 계정 `orbit_query`, 역할 `orbit_query_reader` (`orbit-k8s-*`·`orbit-host-*`의 `read`·`view_index_metadata`만, 클러스터 권한 없음) | efk role. 비밀번호는 Vault `secret/orbit/infra/efk`의 `query_reader_password` |
| `kubectl get`·`logs`, `journalctl` | astra `orbit-query` 계정 (강제 명령 키) | 읽기 전용 kubeconfig (ServiceAccount `monitoring/orbit-query`), `systemd-journal` 그룹 | query_access role. kubeconfig는 사람이 발급 ([kubeconfig](#kubeconfig)) |

astra의 파일:

| 경로 | 소유·권한 | 내용 |
| --- | --- | --- |
| `/usr/local/sbin/orbit-query-astra.sh` | `root:root 0755` | orbit-loadtest 고정 커밋에서 받음 (`query_access_script_commit`, sha256 검증) |
| `/etc/orbit-query/` | `root:orbit-query 0750` | |
| `/etc/orbit-query/kubeconfig` | `root:orbit-query 0640` | context `ota-main`·`ota-sub`·`cdn-main`·`cdn-sub`. 손으로 발급해 둠. role은 권한만 맞춤 |
| `/var/lib/orbit-query/.ssh/authorized_keys` | `orbit-query 0600` | io 키 (`restrict,from="10.10.10.207",command="/usr/local/sbin/orbit-query-astra.sh io"`). `inventory/host_vars/astra.yml`의 `query_access_callers`로 파일 전체를 씀 |
| `/var/log/orbit-query/query.log` | `orbit-query` | 부를 때마다 한 줄 (journal `-t orbit-query`에도) |

### 경로 (io → Elasticsearch)

io는 astra 바깥 다리(`br-outer`)에 있어 log에 직접 닿지 않는다. metric과 같이 양쪽 모두 fw를 거치게 한다. 한쪽만 두면 가는 길과 오는 길이 달라 fw 연결 추적에 막힌다(#257).

| 위치 | 허용·경로 | 두는 곳 |
| --- | --- | --- |
| fw | io → log `10.10.30.1:9200` | fw role (`nftables.conf.j2`) |
| log `ORBIT-EFK` | io `10.10.10.207` → 9200 | efk role (`efk_fw_allow`의 `ips`) |
| io | `10.10.30.1/32 via 10.10.10.254` | io `/etc/netplan/60-io-internal-route.yaml` (손으로) |
| log | `10.10.10.207/32 via 10.10.30.254` | 새로 만드는 관측 VM은 cloud-init. 지금 log는 손으로 둔 `/etc/netplan/60-orbit-io-route.yaml` |

## 적용

astra의 저장소 `ansible/`에서 실행한다. fw는 `vault.yml`의 VPN 값이 필요해 `orbit` 계정으로, 나머지는 개인 계정으로 한다.

```bash
# orbit 계정: io → log 9200 통과
ansible-playbook playbooks/fw.yml --private-key ~/.ssh/orbit_ansible --ask-vault-pass -K --check --diff
ansible-playbook playbooks/fw.yml --private-key ~/.ssh/orbit_ansible --ask-vault-pass -K

# 개인 계정: Elasticsearch 계정·역할(비밀번호는 Vault에 없으면 만듦), log 방화벽
../scripts/orbit-ssh-cert.sh
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
ansible-playbook playbooks/efk.yml -K --check --diff
ansible-playbook playbooks/efk.yml -K
unset VAULT_TOKEN

# 개인 계정: astra orbit-query 계정·스크립트
ansible-playbook playbooks/query-access.yml -K --check --diff
ansible-playbook playbooks/query-access.yml -K
```

`query-access.yml`의 마지막에 astra에서 `orbit-query`로 조회 스크립트를 불러 본다(기록에 `caller=ansible-verify`). 허용하지 않는 명령(`kubectl delete`, secret 조회)은 거부돼야 하고, kubeconfig가 있으면 클러스터마다 `kubectl get namespaces`, `journalctl -u ssh`가 돼야 한다.

경로는 io와 log에 손으로 둔다.

```bash
# io: 60-io-internal-route.yaml의 routes에 더함
        - to: 10.10.30.1/32
          via: 10.10.10.254
# log: /etc/netplan/60-orbit-io-route.yaml (0600). 이름은 cloud-init 파일(50-cloud-init.yaml)과 같은 lan
network:
  version: 2
  ethernets:
    lan:
      routes:
        - to: 10.10.10.207/32
          via: 10.10.30.254
```

log 파일의 이름은 반드시 `lan`이다. cloud-init이 이 NIC를 `lan`(MAC으로 찾아 `enp1s0`으로 이름을 바꿈)으로 정의하므로, 같은 이름이어야 netplan이 두 파일을 합친다. `enp1s0`처럼 다른 이름으로 쓰면 같은 NIC에 주소 없는 정의가 하나 더 생겨 log가 주소를 잃는다(2026-12-17 실제로 끊겨 콘솔로 복구함). 그래서 적용 전에 `sudo netplan get ethernets`로 `lan` 하나에 `addresses`와 `routes`가 함께 있는지 보고, 콘솔(`ssh luna` → `sudo virsh console log`, `orbit` 계정)을 열어 둔 채로 적용한다.

```bash
sudo netplan generate && sudo netplan get ethernets   # log: lan 하나에 addresses·routes가 함께 있어야 함
sudo netplan apply
ip route get 10.10.30.1      # io: via 10.10.10.254
ip route get 10.10.10.207    # log: via 10.10.30.254
```

### io 설치와 키 등록

io 쪽은 orbit-loadtest 설치 스크립트가 한다. Elasticsearch 비밀번호와 Grafana 토큰은 숨긴 입력으로 받는다.

```bash
# Mac의 orbit-loadtest에서
./deploy/io/install.sh <io> --analysis --es-url https://10.10.30.1:9200 --es-user orbit_query --query-host 10.10.10.200
```

- Elasticsearch 비밀번호는 Vault `secret/orbit/infra/efk`의 `query_reader_password`다. 팀원 GitHub 로그인으로 읽을 수 있다. 붙여 넣는 순서는 [Vault 문서](vault.md#부하-시험-실행-서버-approle)처럼, 설치 스크립트가 물을 때까지 띄워 둔 뒤 다른 창에서 `vault kv get -field=query_reader_password secret/orbit/infra/efk | pbcopy`로 클립보드에 넣는다.
- 설치 스크립트가 래퍼의 astra 키를 만들고 `authorized_keys` 줄을 보인다. 공개키를 `inventory/host_vars/astra.yml`에 넣고 `query-access.yml`을 다시 적용한다.

  ```yaml
  query_access_callers:
    - { name: io, key: "ssh-ed25519 AAAA... orbit-query@io" }   # io /etc/orbit-query/astra_ed25519.pub
  ```

- Elasticsearch 인증서는 내부 CA(efk role)로 발급돼 있다. 래퍼 설정의 `elasticsearch.caCert`가 비면 시스템 CA로 확인해 실패하므로, 공개 CA를 io에 두고 설정에 경로를 넣는다. 공개 CA는 astra에도 있다(`/etc/fluent-bit/efk-ca.crt`, fluent_bit role).

  ```bash
  # io에서 (CA는 공개용이라 astra에서 복사해 와도 됨)
  sudo install -m 0600 -o orbit-query -g orbit-query efk-ca.crt /etc/orbit-query/es-ca.crt
  sudo editor /etc/orbit-query/config.json     # "elasticsearch": { ..., "caCert": "/etc/orbit-query/es-ca.crt" }
  ```

### kubeconfig

토큰이 들어 있어 Git에 두지 않고 손으로 발급한다. 권한(ServiceAccount `monitoring/orbit-query`, `get`·`list`·`watch`와 `pods/log`, secret 없음)과 발급 명령은 orbit-gitops [docs/query-access.md](https://github.com/ORBIT-CLOUD-LABS/orbit-gitops/blob/develop/docs/query-access.md)를 따른다. 클러스터 4개를 context 하나씩으로 묶은 파일 하나를 astra에 둔다.

```bash
sudo install -m 0640 -o root -g orbit-query orbit-query-kubeconfig.yaml /etc/orbit-query/kubeconfig
rm orbit-query-kubeconfig.yaml
for c in ota-main ota-sub cdn-main cdn-sub; do
  sudo -u orbit-query kubectl --kubeconfig /etc/orbit-query/kubeconfig --context $c auth can-i get secrets -A   # no
done
```

토큰 기한(기본 30일)이 끝나기 전에 다시 발급해 바꾼다.

### Grafana 토큰

Grafana 관리자(`admin`, 비밀번호는 Vault `secret/orbit/infra/lgtm`의 `grafana_admin_password`)로 Administration → Service accounts에서 계정 `orbit-query`를 역할 Viewer로 만들고 토큰을 발급한다. 토큰은 설치 스크립트의 숨긴 입력에 넣는다. Viewer는 대시보드·데이터 소스 조회만 되고 바꾸지 못한다.

## 확인 (io에서)

orbit-loadtest `docs/io-setup.md` "확인"을 따른다. 분석 계정(`sudo -iu orbit-analysis`)으로:

```bash
sudo -u orbit-query /usr/local/bin/orbit-query prom query up
sudo -u orbit-query /usr/local/bin/orbit-query kubectl get pods -A --context ota-main
sudo -u orbit-query /usr/local/bin/orbit-query search 'orbit-k8s-*' 'level:ERROR'
sudo -u orbit-query /usr/local/bin/orbit-query kubectl get secrets -A    # 거부
```

같은 자격증명으로 바꾸는 일은 거부된다: 파드 삭제·secret 조회(RBAC와 스크립트), Elasticsearch 쓰기(역할에 `read`·`view_index_metadata`만), Grafana 수정(Viewer).
astra에서 `sudo tail /var/log/orbit-query/query.log`에 호출이 남는다.

## 스크립트 올리기

orbit-loadtest의 `infra-query/orbit-query-astra.sh`가 바뀌면 `roles/query_access/defaults/main.yml`의 커밋과 sha256을 함께 고치고 `query-access.yml`을 다시 적용한다.

```bash
c=<orbit-loadtest 커밋>
curl -fsSL https://raw.githubusercontent.com/ORBIT-CLOUD-LABS/orbit-loadtest/$c/infra-query/orbit-query-astra.sh | shasum -a 256
```

## 다시 발급과 반납

- Elasticsearch 비밀번호: Vault 값을 바꾸고 `efk.yml`을 실행한 뒤 io 래퍼 설정을 바꾼다.
- Grafana 토큰: 새 토큰을 만들어 io 설정을 바꾼 뒤 옛 토큰을 지운다.
- kubeconfig: 위 [kubeconfig](#kubeconfig) 발급을 다시 한다.

반납(12/28) 때는 권한을 거둔다. role은 계정을 지우지 않으므로 손으로 한다.

1. Grafana: 서비스 계정 `orbit-query`를 지운다.
2. Elasticsearch: `roles/efk/defaults/main.yml`의 `orbit_query`·`orbit_query_reader`를 `efk_removed_users`·`efk_removed_roles`로 옮기고 `efk.yml`을 실행한다. `efk_fw_allow`의 io 줄도 지운다.
3. astra: `query_access_callers`를 비우고 `query-access.yml`을 실행한 뒤, 계정과 `/etc/orbit-query`·`/var/log/orbit-query`·`/usr/local/sbin/orbit-query-astra.sh`를 지운다 (`sudo userdel -r orbit-query`).
4. fw: io → log 9200 규칙을 지우고 `fw.yml`을 실행한다. io·log의 손으로 둔 경로도 지운다.
5. 클러스터: orbit-gitops 문서대로 ServiceAccount 토큰을 폐기한다.
