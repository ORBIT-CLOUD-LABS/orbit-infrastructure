# lgtm 메트릭 스택 (Prometheus, Alertmanager, Grafana)

구현: [#43](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/43). k3s 노드와 클러스터 지표는 [#44](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/44)에서 붙인다.
`metric` VM(role 이름 `lgtm`)은 Prometheus, Alertmanager, Grafana만 운영한다. 로그는 `log`(efk role)를 쓴다. 재설계에서 `lgtm` VM을 없애고 `metric`에 새로 설치했다(orbit-infrastructure#60, 기존 지표는 옮기지 않음).
이 문서에는 이름과 절차만 기록한다. 비밀번호 값은 Git·Issue·PR·문서·채팅 어디에도 남기지 않는다. 값은 Vault에만 있다.

## 구성

| 항목 | 값 |
| --- | --- |
| 위치 | `metric` VM (`10.10.30.2`, 관측 구역, luna 안, 4 vCPU, 10GB, 디스크 60GB). 측정 대상의 자원을 쓰지 않도록 k3s 밖에 둠 |
| Prometheus | Ubuntu 패키지 `prometheus`. 9090. 설정 `/etc/prometheus/prometheus.yml`, 실행 인자 `/etc/default/prometheus` |
| Alertmanager | Ubuntu 패키지 `prometheus-alertmanager`. 9093. Prometheus와 연결만 함. 알림 채널과 룰은 아직 없음 |
| Grafana | Grafana apt 저장소 `grafana` (버전은 `roles/lgtm/defaults/main.yml`의 `lgtm_grafana_version`). 3000 |
| node-exporter | Ubuntu 패키지 `prometheus-node-exporter`. 물리 호스트 6대와 클러스터 밖 VM의 `lan_ip` 9100. astra는 `prometheus-node-exporter-collectors`도 둠 (아래 수집 대상) |
| 버전 고정 | 네 패키지 모두 `apt-mark hold`. Ubuntu 패키지는 설치된 버전에서 멈춤 |
| 보관 | 60일 또는 30GB 중 먼저 닿는 쪽 (`lgtm_metrics_retention`, `lgtm_metrics_retention_size`). 로그(7일)와 따로 둠 |
| 수집 간격 | 30초 |

## 접속

- Grafana: `https://grafana.orbit-labs.space` (Tailscale을 켠 팀원. astra 내부 리버스 프록시 경유, [docs/reverse-proxy.md](reverse-proxy.md))
- 로그인: `admin`. 비밀번호는 Vault `secret/orbit/infra/lgtm`의 `grafana_admin_password`. 로그인 없이는 볼 수 없다. 팀원별 계정은 아직 없다.
- Prometheus(9090)와 Alertmanager(9093) 화면은 서비스 이름으로 열지 않는다. 관리자는 Tailscale에서 `http://10.10.30.2:9090`으로 볼 수 있다.

## 수집 대상

| job | 대상 | 내용 |
| --- | --- | --- |
| `node` | 물리 호스트 6대와 VM 전부(클러스터 VM 12대 포함)의 `:9100` | 호스트 CPU, 메모리, 디스크, 네트워크. astra는 추가로 `smartmon_*`(SMART), `nvme_*`(NVMe 수명·오류), `apt_*`(대기 업데이트, 재부팅 필요) |
| `prometheus`, `alertmanager`, `grafana` | metric 자신 | 스택 자체 상태 |
| `argocd` | 클러스터 4개 VIP의 `:31082` (라벨 `cluster`) | Argo CD Application Sync·Health, Sync 결과 ([Argo CD 문서](argocd.md#지표)). 클러스터 그룹은 `lgtm_argocd_cluster_groups` |

astra의 추가 지표는 `prometheus-node-exporter-collectors` 패키지의 타이머(`prometheus-node-exporter-{apt,nvme,smartmon}.timer`, 15분마다)가 `/var/lib/prometheus/node-exporter/*.prom`에 쓰고, node-exporter가 읽어 함께 내놓는다. 이 패키지가 함께 설치하는 `smartmontools`는 호스트 Fluent Bit이 로그를 수집하므로 지우지 않는다(`apt autoremove` 주의).

대상을 추가할 때는 `roles/lgtm/templates/prometheus.yml.j2`에 job을 더한다. node-exporter를 둘 호스트는 `lgtm_node_exporter_hosts`로 정한다.

## 데이터 소스와 대시보드

화면에서 고치지 않고 `roles/lgtm`에서 고친다 (provisioning).

| 이름 | 종류 | 내용 |
| --- | --- | --- |
| Prometheus | prometheus | 기본 데이터 소스 |
| efk-host | elasticsearch | 호스트 로그 `orbit-host-*`. 조회 계정 `grafana_viewer`, efk CA로 검증 ([docs/efk.md](efk.md#grafana-lgtm에-필요한-값)) |
| efk-k8s | elasticsearch | k3s Pod 로그 `orbit-k8s-*` |

Node Exporter Full(grafana.com 1860)은 `lgtm_dashboards`에 지정한 URL과 checksum으로 배포한다.

ORBIT 네트워크 부하테스트 대시보드는 OTA·CDN 부하테스트에서 astra 브리지, 방화벽, 리버스 프록시, k3s 노드의 네트워크 처리량을 구간별로 확인하는 데 사용한다. 대시보드는 Prometheus 데이터 소스를 사용하며 처리량과 방화벽 NIC 오류·드롭을 포함한 11개 패널로 구성된다.

대시보드 정의는 `ansible/roles/lgtm/files/network-loadtest.json`에서 관리한다. `lgtm` 역할은 이 파일을 `metric` VM의 `/var/lib/grafana/dashboards/network-loadtest.json`에 복사하고, Grafana의 기존 `orbit` provider가 해당 디렉터리에서 JSON을 읽는다. 최종 배포는 기존 대시보드 UID `adwc4tx`를 유지한다. [ORBIT 네트워크 부하테스트 대시보드](https://grafana.orbit-labs.space/d/adwc4tx/74dbfda)

ORBIT 인프라 현황 대시보드는 물리 호스트와 네트워크·서비스 VM의 상태 및 자원 사용량을 확인하는 데 사용한다. 14개 패널로 구성되며, 데이터 소스 변수 `ds`의 기본값은 Prometheus다. 기본 조회 범위는 최근 3시간이고 새로고침 간격은 30초다.

대시보드 정의는 `ansible/roles/lgtm/files/orbit-overview.json`에서 관리한다. `lgtm` 역할이 이 파일을 `metric` VM의 `/var/lib/grafana/dashboards/orbit-overview.json`에 배치하고, Grafana의 `orbit` provider가 해당 디렉터리에서 읽는다. 기존 UID `orbit-overview`를 유지한다. [ORBIT 인프라 현황](https://grafana.orbit-labs.space/d/orbit-overview/orbit-ed959c-eb8888-ec9790)

ORBIT Argo CD 배포 상태 대시보드는 클러스터 4개의 Argo CD Application을 한 화면에서 본다. 클러스터별 수집 상태, Synced·Healthy가 아닌 Application 수, Application별 Sync·Health 표, 선택한 기간의 Sync 결과(5개 패널)로 구성된다. 기본 조회 범위는 최근 24시간, 새로고침 30초다. 정의는 `ansible/roles/lgtm/files/argocd-overview.json`, UID `orbit-argocd`. [ORBIT Argo CD 배포 상태](https://grafana.orbit-labs.space/d/orbit-argocd)

## 방화벽

체인 `ORBIT-METRICS`가 아래 포트를 허용한 출발지에서만 받고 나머지는 버린다. 다른 포트는 건드리지 않는다. 연결은 INPUT 맨 뒤에 붙인다(vault의 `ORBIT-VAULT`, log의 `ORBIT-EFK`는 맨 앞). fw 쌍에는 이 체인을 두지 않고 fw role의 nftables가 metric의 9100만 받는다.

| 호스트 | 포트 | 허용 |
| --- | --- | --- |
| metric | 3000 | astra, rp-core 두 대, 자기 자신 |
| metric | 9090, 9093 | astra, 자기 자신 |
| 물리 호스트, fw를 뺀 클러스터 밖 VM | 9100 | metric, 자기 자신 |

- 팀원은 Tailscale 정책에서 443이 astra 하나만 열려 있어 이 포트들에 직접 닿지 않는다.
- astra는 Tailscale이 넣는 `ts-input` 규칙이 이 체인보다 앞에 있어, Tailscale 관리자 기기에서 오는 접속은 astra의 9100에 닿는다.

## 플레이북

astra 개인 계정으로 실행한다 ([개인 계정 문서](personal-accounts.md#ansible-실행)).

```bash
cd ~/orbit-infrastructure/ansible
../scripts/orbit-ssh-cert.sh                      # SSH 인증서와 Vault 토큰 (8시간)
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
ansible-playbook playbooks/lgtm.yml -K --check --diff   # 미리보기
ansible-playbook playbooks/lgtm.yml -K --diff           # 적용. 다시 실행하면 changed=0
unset VAULT_TOKEN
```

- 먼저 `efk.yml`과 `fluent-bit.yml`이 적용돼 있어야 한다 (조회 계정, metric의 `/etc/fluent-bit/efk-ca.crt`).
- node-exporter와 방화벽은 물리 호스트 6대와 VM 전부(`vm_hosts:vms`, 클러스터 VM 12대 포함)에 적용된다. fw 쌍은 방화벽 단계를 건너뛴다.
- 마지막에 수집 대상이 모두 up인지, 관리자 로그인, 데이터 소스 연결, 방화벽을 확인한다.

## 관리자 비밀번호 바꾸기

Grafana는 설정의 관리자 비밀번호를 처음 시작할 때 한 번만 읽는다. Vault 값을 바꾼 뒤에는 metric에서 직접 맞춘다. 값이 화면과 history에 남지 않게 한다.

```bash
sudo grafana cli --homepath /usr/share/grafana --config /etc/grafana/grafana.ini admin reset-admin-password "$(sudo cat /etc/grafana/orbit/admin-password)"
```

## 확인

```bash
systemctl is-active prometheus prometheus-alertmanager grafana-server prometheus-node-exporter   # metric
curl -s 'http://127.0.0.1:9090/api/v1/targets?state=active' | grep -o '"health":"[a-z]*"' | sort | uniq -c   # 전부 up이어야 함
sudo iptables -S ORBIT-METRICS
df -h /var/lib/prometheus          # 지표 디스크 사용량
```

### 네트워크 부하테스트 대시보드 배포 확인

astra의 `ansible/`에서 이 문서의 플레이북 실행 절차에 따라 SSH 인증서와 Vault 환경을 준비한 뒤 `ansible-playbook playbooks/lgtm.yml -K --limit metric`을 실행한다.

`metric` VM의 SSH 세션에서 아래 명령으로 최종 파일의 UID와 패널 수를 확인한다. 두 조건이 맞으면 `true`가 출력된다.

```sh
jq -e '.metadata.name == "adwc4tx" and (.spec.elements | length == 11)' \
  /var/lib/grafana/dashboards/network-loadtest.json
```

Grafana에서 기존 대시보드를 열어 11개 패널이 표시되고, 수집 중인 대상의 평상시 데이터가 조회되는지 확인한다.

#### 이슈 #90 검증 결과

- 별도 UID `orbit-network-loadtest`로 배포한 검증용 대시보드가 기존 대시보드와 함께 Grafana 목록에 표시됐다.
- 최종 적용 후 `metric` VM에 배치된 JSON에서 기존 UID `adwc4tx`와 패널 정의 11개를 확인했다. 최종 적용 후 기존 대시보드 화면의 패널 표시 확인은 남아 있다.
- `sol`이 꺼져 있던 동안 Prometheus 수집 대상 4개(`10.10.0.201:9100`, `10.10.41.1~3:9100`)에 연결할 수 없어 플레이북의 `수집 대상이 모두 up인지` 단계가 실패했다.
- 이번 작업은 부하테스트를 위한 사전 준비이며, 실제 OTA·CDN 부하테스트는 아직 실행하지 않았다.

### 인프라 현황 대시보드 배포 확인

astra의 `ansible/`에서 이 문서의 플레이북 실행 절차에 따라 SSH 인증서와 Vault 환경을 준비한 뒤 `ansible-playbook playbooks/lgtm.yml -K --limit metric`을 실행한다.

`metric` VM의 SSH 세션에서 최종 배포 파일의 UID, 제목, 패널 정의 수를 확인한다. 세 조건이 모두 맞으면 `true`가 출력된다.

```sh
jq -e '.metadata.name == "orbit-overview" and
  .spec.title == "ORBIT 인프라 현황" and
  (.spec.elements | length == 14)' \
  /var/lib/grafana/dashboards/orbit-overview.json
```

Grafana에서 기존 대시보드를 열어 14개 패널이 표시되고, 수집 중인 대상의 Prometheus 데이터가 조회되는지 확인한다.

#### 이슈 #92 검증 결과

- Ansible 문법 검사와 `--check --diff` 미리보기를 통과했다. 미리보기에서는 대시보드 JSON 배치 1건이 변경 예정으로 표시됐다.
- 검증용 UID `orbit-overview-verify`로 배포한 대시보드가 기존 대시보드와 함께 Grafana 목록에 표시됐다. 검증용 배포 실행의 `수집 대상이 모두 up인지` 단계는 실패했다.
- 최종 적용 후 `metric` VM에서 UID `orbit-overview`, 제목 `ORBIT 인프라 현황`, 패널 정의 14개를 확인했다. 기존 Grafana 링크에서 패널 표시와 Prometheus 데이터 조회를 확인했다.

## 기록

| 날짜 | 작업 | 결과 |
| --- | --- | --- |
| 2026-11-12 | 적용 | 첫 미리보기가 `copy` 내용의 `ansible_managed`로 실패해 고침(`fca42a9`, VM에 추가 수집기가 따라 깔리지 않게 `install_recommends: false`도 함께). 미리보기, 적용, 재실행 4대 `changed=0`. target 7개 up. 설치 버전: prometheus 2.45.3+ds-2ubuntu0.3, prometheus-alertmanager 0.26.0+ds-1ubuntu0.3, prometheus-node-exporter 1.7.0-1ubuntu0.3, grafana 13.2.6 (모두 hold). 9100은 4대 모두 내부망 주소에만 붙음 |
| 2026-11-13 | 호스트 Fluent Bit | `playbooks/fluent-bit.yml` 적용, 재실행 4대 `changed=0`. Kibana `orbit-host`에서 lgtm `grafana-server.service` 로그 확인 |
| 2026-11-13 | 재부팅 확인 | lgtm 재부팅 뒤 Prometheus, Alertmanager, Grafana, node-exporter, Fluent Bit 자동 시작. 9100 `10.0.0.206`, `ORBIT-METRICS` 유지. 재실행 `changed=0` |
| 2026-11-29 | [#90 네트워크 부하테스트 대시보드 배포](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/90) | 검증용 대시보드 등록을 확인했다. 최종 배포 파일에서 기존 UID `adwc4tx`와 패널 정의 11개를 확인했다. |
| 2026-11-29 | [#92 인프라 현황 대시보드 배포](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/92) | 검증용 대시보드 등록을 확인하고 기존 UID `orbit-overview`로 최종 적용했다. 기존 Grafana 링크에서 14개 패널과 Prometheus 데이터 조회를 확인했다. |
