# lgtm 메트릭 스택 (Prometheus, Alertmanager, Grafana)

구현: [#43](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/43). 클러스터 4개의 파드·앱 지표는 클러스터마다 Prometheus agent가 remote write로 보낸다([클러스터에서 받는 지표](#클러스터에서-받는-지표)).
`metric` VM(role 이름 `lgtm`)은 Prometheus, Alertmanager, Grafana만 운영한다. 로그는 `log`(efk role)를 쓴다. 재설계에서 `lgtm` VM을 없애고 `metric`에 새로 설치했다(orbit-infrastructure#60, 기존 지표는 옮기지 않음).
이 문서에는 이름과 절차만 기록한다. 비밀번호 값은 Git·Issue·PR·문서·채팅 어디에도 남기지 않는다. 값은 Vault에만 있다.

## 구성

| 항목 | 값 |
| --- | --- |
| 위치 | `metric` VM (`10.10.30.2`, 관측 구역, luna 안, 4 vCPU, 10GB, 디스크 60GB). 측정 대상의 자원을 쓰지 않도록 k3s 밖에 둠 |
| Prometheus | Ubuntu 패키지 `prometheus`. 9090. 설정 `/etc/prometheus/prometheus.yml`, 실행 인자 `/etc/default/prometheus`. remote write 수신(`--web.enable-remote-write-receiver`, `/api/v1/write`) |
| Alertmanager | Ubuntu 패키지 `prometheus-alertmanager`. 9093. 기존·장애·경고 Discord 채널로 알림을 보내고, 외부 감시용 Watchdog을 API로 제공함. 아래 [알림](#알림) 참조 |
| Grafana | Grafana apt 저장소 `grafana` (버전은 `roles/lgtm/defaults/main.yml`의 `lgtm_grafana_version`). 3000 |
| 이미지 렌더러 | `grafana-image-renderer` 단독 실행 파일(`lgtm_renderer_version`) + Google Chrome. systemd 서비스, `127.0.0.1:8081`. 아래 [이미지 렌더러](#이미지-렌더러) |
| node-exporter | Ubuntu 패키지 `prometheus-node-exporter`. 물리 호스트 6대와 클러스터 밖 VM의 `lan_ip` 9100. astra는 `prometheus-node-exporter-collectors`도 둠 (아래 수집 대상) |
| 버전 고정 | 네 패키지 모두 `apt-mark hold`. Ubuntu 패키지는 설치된 버전에서 멈춤 |
| 보관 | 60일 또는 45GB 중 먼저 닿는 쪽(5초 수집이라 실제로는 45GB, 약 22일) (`lgtm_metrics_retention`, `lgtm_metrics_retention_size`). 12/28 반납 전 백업까지 12/7 시험 지표를 남기려고 30GB에서 올림. 로그(30일)와 따로 둠 |
| 수집 간격 | 5초 (클러스터 안 agent도 5초) |

## 접속

- Grafana: `https://grafana.orbit-labs.space` (Tailscale을 켠 팀원. rp-core의 `vip-rp-int` 경유, [docs/reverse-proxy.md](reverse-proxy.md))
- 로그인: `admin`. 비밀번호는 Vault `secret/orbit/infra/lgtm`의 `grafana_admin_password`. 로그인 없이는 볼 수 없다. 팀원별 계정은 아직 없다.
- Prometheus(9090)와 Alertmanager(9093) 화면은 서비스 이름으로 열지 않는다. 관리자는 Tailscale에서 `http://10.10.30.2:9090`으로 볼 수 있다.

## 수집 대상

| job | 대상 | 내용 |
| --- | --- | --- |
| `node` | 물리 호스트 6대와 VM 전부(클러스터 VM 12대 포함)의 `:9100` | 호스트 CPU, 메모리, 디스크, 네트워크. astra는 추가로 `smartmon_*`(SMART), `nvme_*`(NVMe 수명·오류), `apt_*`(대기 업데이트, 재부팅 필요) |
| `node` 추가 textfile | vault, fw 두 대, rp 세 쌍, log의 기존 `:9100` | Vault HTTPS 응답·봉인, AWS VPN CHILD SA, rp TLS 인증서 만료·nginx 연결, Elasticsearch 상태·디스크 |
| `prometheus`, `alertmanager`, `grafana` | metric 자신 | 스택 자체 상태 |
| `argocd` | 클러스터 4개 VIP의 `:31082` (라벨 `cluster`) | Argo CD Application Sync·Health, Sync 결과, 진행 중 작업 ([Argo CD 문서](argocd.md#지표)). 클러스터 그룹은 `lgtm_argocd_cluster_groups` |
| `argocd-repo-server` | 클러스터 4개 VIP의 `:31084` (라벨 `cluster`) | Argo CD repo-server의 Git 요청(새 커밋 확인 `ls-remote`, 내려받기 `fetch`) 수와 걸린 시간 |

astra의 추가 지표는 `prometheus-node-exporter-collectors` 패키지의 타이머(`prometheus-node-exporter-{apt,nvme,smartmon}.timer`, 15분마다)가 `/var/lib/prometheus/node-exporter/*.prom`에 쓰고, node-exporter가 읽어 함께 내놓는다. 이 패키지가 함께 설치하는 `smartmontools`는 호스트 Fluent Bit이 로그를 수집하므로 지우지 않는다(`apt autoremove` 주의).

추가 상태 지표는 각 호스트에서 `/var/lib/prometheus/node-exporter/orbit_*.prom`으로 기록한다. Vault와 Elasticsearch는 로컬 HTTPS, nginx는 `127.0.0.1:18081/stub_status`를 사용한다. Elasticsearch 수집 계정은 Vault의 기존 EFK 인프라 KV 경로에서 관리하며 클러스터 상태 조회 권한만 갖는다.

| 대상 | 지표 |
| --- | --- |
| Vault | `orbit_vault_api_responding`, `orbit_vault_sealed` |
| AWS VPN | `orbit_vpn_owner`, `orbit_vpn_tunnel_up` |
| 프록시 | `orbit_nginx_connections`, `orbit_rproxy_cert_not_after_seconds`, `orbit_rproxy_cert_remaining_seconds` (일 단위 조회는 `/ 86400`) |
| Elasticsearch | `orbit_elasticsearch_cluster_health`, `orbit_elasticsearch_disk_total_bytes`, `orbit_elasticsearch_disk_available_bytes` |

VPN 장애 알림은 VIP를 가진 방화벽에서 주·예비 터널의 CHILD SA가 모두 없을 때 평가한다. TLS 인증서 지표는 TLS가 설정된 프록시에서 수집한다. 수집기 상태는 `node_textfile_scrape_error`와 textfile 수정 시각으로 확인할 수 있다.

대상을 추가할 때는 `roles/lgtm/templates/prometheus.yml.j2`에 job을 더한다. node-exporter를 둘 호스트는 `lgtm_node_exporter_hosts`로 정한다.

인벤토리 밖 대상은 `lgtm_extra_node_targets`(이름, 주소)로 `node` job에 더한다. 지금은 부하 발생기 io(`io_ip`, `10.10.10.207`) 하나다. 시험 결과가 나쁠 때 서버 쪽 한계인지 io가 부하를 다 만들지 못한 것인지 같은 화면에서 가리려고 둔다. io의 node-exporter는 Ansible이 설치하지 않으므로 io에서 손으로 설치하고, fw는 metric → io 9100을 연다(`nftables.conf.j2`). 확인 단계는 이 대상도 up이어야 통과하므로 lgtm을 적용하기 전에 io에 설치한다.

io는 astra 바깥 다리(`br-outer`)에 있어 metric이 직접 닿지 못한다. metric과 io 사이는 양쪽 모두 fw를 거치게 `/32` 경로를 둔다. 한쪽만 두면 가는 길과 오는 길이 달라 fw 연결 추적에 막힌다(#257).

| 호스트 | 경로 | 파일 |
| --- | --- | --- |
| metric | `10.10.10.207/32 via 10.10.30.254` | 새로 만드는 관측 VM은 cloud-init(`libvirt/templates/network-config.j2`). 지금 metric은 손으로 둔 `/etc/netplan/60-orbit-io-route.yaml` |
| io | `10.10.30.2/32 via 10.10.10.254` | io의 `/etc/netplan/60-io-internal-route.yaml` (나머지 `10.10.0.0/16`은 astra `10.10.10.200`) |

```bash
# io에서
sudo apt-get install -y prometheus-node-exporter
systemctl is-active prometheus-node-exporter        # active
ip route get 10.10.30.2                             # via 10.10.10.254 dev enp0s31f6
# metric에서
ip route get 10.10.10.207                           # via 10.10.30.254 dev enp1s0
curl -s http://10.10.10.207:9100/metrics | head -3
```

호스트별로 hwmon 수집기에서 장치를 뺄 수 있다(`lgtm_node_exporter_hwmon_chip_exclude_by_host`, chip 라벨 정규식, `--collector.hwmon.chip-exclude`). vesper는 팬 장치(`acpi_fan`, `0000:00:1f_0_pnp0c0b:00`)를 뺀다(#187). BIOS 버그로 팬 상태(ACPI `FAN0._FST`)를 읽을 때마다 실패해 커널이 오류 덤프를 남기는데, 긁는 간격(5초)마다 쌓여 하루 약 14만 줄이었다. 팬 속도(`node_hwmon_fan_rpm`)는 원래 읽히지 않아 빠지는 지표는 없고, 냉각 장치 지표(`node_cooling_device_*`)는 남는다.

### 클러스터에서 받는 지표

클러스터 안 지표(파드, orbit-server, Traefik)는 metric이 긁지 않고, 클러스터마다 orbit-gitops의 Prometheus agent(namespace `monitoring`)가 모아 `http://10.10.30.2:9090/api/v1/write`로 보낸다. 모든 지표에 라벨 `cluster`가 붙는다. 수집 대상과 간격은 orbit-gitops `docs/monitoring.md`에서 관리한다.

| agent job | 내용 |
| --- | --- |
| `kube-state-metrics` | 파드 상태·재시작·대기 이유, 노드 Ready·할당 가능 자원, 컨테이너 requests·limits, Deployment·StatefulSet·DaemonSet·HPA replica, HPA가 보는 CPU 사용률 |
| `kubelet-cadvisor` | 파드별 CPU, 메모리, CPU 제한(throttling), 네트워크 |
| `orbit-server` | API별 요청 수·응답 시간, JVM, DB 커넥션 풀·대기·타임아웃, 에러·경고 로그 수 (OTA 클러스터) |
| `traefik` | 클러스터 입구 요청 수·상태 코드 |

- 받는 쪽은 방화벽(아래)에서 클러스터 VM 12대의 9090만 연다. 파드가 클러스터 밖으로 나갈 때 출발지는 노드 주소다.
- 클러스터 VM에서 관측 구역으로는 fw 쌍을 거치지 않는다([네트워크 문서](network.md)).
- 이 지표는 수집 대상(`/targets`)에 나오지 않는다. 들어오는지는 `count by (cluster) (kube_pod_info)`로 본다.

### 수집 간격 5초

metric이 긁는 것(node-exporter, Argo CD 등)과 Grafana 데이터 소스 간격은 `lgtm_scrape_interval`(기본 5초) 하나가 정한다. 클러스터 안 지표의 간격은 orbit-gitops `addons/monitoring/base/prometheus.yml`의 `scrape_interval`(5초)이다.

- 30초일 때보다 쌓이는 양이 6배다. 60일 기준 약 117GB라 보관 상한 45GB에 약 22일 만에 닿고, 그보다 오래된 것부터 지워진다 (2026-12-01 실측: 30초 기준 60일 약 19.5GB).
- 쌓이는 양은 Grafana Explore에서 `45e9 / (rate(prometheus_tsdb_head_samples_appended_total[1h]) * 1.5 * 86400)`(45GB에 남는 일수, 샘플당 약 1.5바이트)로 본다.

## 데이터 소스와 대시보드

대시보드의 원본은 `roles/lgtm`의 JSON이다 (provisioning). 화면에서 고쳐 저장할 수 있지만(`allowUiUpdates: true`) 임시다. 저장한 내용은 Grafana DB에만 남고, 그 JSON 파일이 바뀌면(lgtm 적용으로 새 파일이 배치되면) 파일 내용으로 덮어쓴다. 남길 변경은 화면에서 JSON을 내보내 `roles/lgtm/files/`에 반영한다.

`allowUiUpdates`를 바꾼 뒤에는 Grafana를 재시작해도 이미 올라간 대시보드에는 반영되지 않는다. Grafana는 파일 내용(체크섬)이 바뀌어 대시보드를 다시 불러올 때 대시보드마다 화면 저장 허용 표시(`grafana.app/managerAllowsEdits`)를 붙이기 때문이다. 바로 반영하려면 metric에서 대시보드 파일 끝에 빈 줄을 붙여(`echo | sudo tee -a /var/lib/grafana/dashboards/<파일>.json`) 다시 불러오게 한 뒤, lgtm을 다시 적용해 파일을 원래대로 돌린다.

- 화면에서 만든 대시보드를 파일로 옮길 때는 내보낸 JSON의 UID를 그대로 쓴다. 그 경로가 다른 대시보드에 묶여 있지 않으면 Grafana가 같은 UID의 화면 대시보드를 파일 버전으로 가져간다.
- 검증용 UID로 따로 프로비전하지 않는다. 같은 파일 경로에 다른 UID를 올렸다가 바꾸면 그 경로가 앞의 대시보드에 묶인 채 남아, 새 UID 저장이 거부되고(`failed to save dashboard ... A dashboard with the same uid already exists`) 앞의 대시보드는 화면에서 지울 수 없다. 이렇게 됐으면 metric에서 그 파일을 지워 Grafana가 묶음을 풀게 한 뒤(약 10초) lgtm을 다시 적용하고, 남은 검증용 대시보드를 화면에서 지운다. 배포 확인은 `--check --diff`, metric의 파일, Grafana 로그로 한다.
- 적용 뒤에는 Grafana 로그에 대시보드 저장 오류가 없는지 확인한다 ([확인](#확인)).

| 이름 | 종류 | 내용 |
| --- | --- | --- |
| Prometheus | prometheus | 기본 데이터 소스 |
| efk-host | elasticsearch | 호스트 로그 `orbit-host-*`. 조회 계정 `grafana_viewer`, efk CA로 검증 ([docs/efk.md](efk.md#grafana-metric에-필요한-값)) |
| efk-k8s | elasticsearch | k3s Pod 로그 `orbit-k8s-*` |
| CloudWatch | cloudwatch | AWS 지표(ap-northeast-2). 읽기 전용 IAM 키 ([CloudWatch](#cloudwatch)) |
| CloudWatch (비용, us-east-1) | cloudwatch | AWS 비용 지표 `AWS/Billing`. us-east-1에만 있어 따로 둠. 같은 키 |

Node Exporter Full(grafana.com 1860)은 `lgtm_dashboards`에 지정한 URL과 checksum으로 배포한다.

대시보드는 폴더로 나누지 않고 모두 General에 둔다. 제목을 `번호. [분류] 이름`으로 짓고, 번호는 보는 순서다: `1. [CI/CD] Argo CD 배포 현황`, `2. [Cluster] 클러스터 파드`, `3. [Infra] 네트워크 현황`, `4. [Infra] 전체 인프라`, `5. [Infra] AWS 현황`, `6. [Service] OTA 서버 현황`, `7. [Service] OTA 업데이트 진행`, `8. [Cluster] 서비스별 파드`, `9. [Infra] 구성도 기반 배치`. 새 대시보드도 번호와 분류를 붙이고, 제목을 바꿔도 UID는 그대로 둔다(링크가 UID 기준).

부하 시험 구간: orbit-loadtest 관리 앱은 차량을 띄울 때 Grafana에 `loadtest`·`<묶음 이름>` 태그를 단 구간 annotation을 남기고(특정 대시보드에 붙이지 않음), 멈추거나 지우면 끝을 그 시각으로 바꾼다. Argo CD 배포 현황을 뺀 8개 대시보드에는 이 태그를 읽는 annotation 쿼리 `부하 시험`(데이터 소스 `-- Grafana --`, 태그 `loadtest`, 주황)이 있어 시험 구간이 띠로 보인다. 쿼리를 계속 바꿔 두려면 JSON을 고친다(화면 저장은 임시). 관리 앱이 시험 중 한 시점에 찍는 핀은 `loadtest-pin`과 분류 태그(`pin:point`·`pin:server`·`pin:cdn`·`pin:aws`·`pin:agent`·`pin:network`)를 달고, 글은 `[SERVER] 메모` 식이다. 같은 8개 대시보드에는 핀을 읽는 annotation 쿼리 `부하 시험 핀`(태그 `loadtest-pin`, 보라)도 있다. 맨 위에는 목록 패널 두 개가 있다. `부하 시험 구간`(태그 `loadtest`, 최근 20개, 앞뒤 여유 0분)은 누르면 시간 범위가 그 구간의 시작~끝으로 바뀌고, 진행 중인 시험은 끝이 없어 시작 시각 한 점으로 이동한다. `부하 시험 핀`(태그 `loadtest-pin`, 최근 50개)은 누르면 그 시점 앞뒤 5분으로 바뀌고, 분류 태그를 누르면 그 분류만 걸러 본다.

[Infra] 네트워크 현황 대시보드는 OTA·CDN 부하테스트에서 astra 브리지, 방화벽, 리버스 프록시, k3s 노드의 네트워크 처리량을 구간별로 확인하는 데 사용한다. 대시보드는 Prometheus 데이터 소스를 사용하며, 구간마다 지금 처리량(게이지·막대)과 시간별 처리량 그래프를 짝으로 두고 방화벽 NIC 오류·드롭과 클러스터 입구 상태, 클러스터별 받은 요청, 부하 발생기 io의 CPU(user·system·iowait·softirq, 전체 코어 대비 %)·유선 NIC 처리량·디스크 읽기·쓰기, 장애 시험 판정 패널 4개(아래 표)를 더해 31개 패널로 구성된다. fw와 rp-core는 1(Main)·2(Sub)를 따로, rp-ota·rp-cdn은 쌍을 한 패널에, 클러스터는 Main·Sub를 따로 둔다. 입구 상태는 클러스터 안 agent가 긁은 Traefik `up`으로 정하며, Main이 살아 있으면 Main `활성`·Sub `대기`, Main이 응답하지 않으면 Sub `활성`, Traefik이 응답하지 않거나 지표가 끊기면 `중단`이다(rp-ota·rp-cdn의 nginx가 Main을 먼저 쓰고 Sub는 backup). 입구 상태는 Traefik이 살아 있는지만 보므로, Main이 살아 있는데 rp가 요청을 Sub로 넘기는 경우는 `OTA 클러스터별 받은 요청`·`CDN 클러스터별 받은 요청` 패널(Traefik `web` 입구의 `traefik_entrypoint_requests_total`, 클러스터별 초당 요청)로 본다. 평소에는 Sub가 0이다. 범례는 `VM 이름 받기`·`VM 이름 보내기`이고 방화벽 오류·드롭은 NIC를 `바깥`(enp2s0)·`안쪽`(enp1s0)으로 적는다. 게이지·막대는 0~1000 Mbps 기준이고 60%에서 노랑, 80%에서 빨강이다.

장애 시험 판정 패널은 장애를 넣은 구간을 고르면 전환 시각, 비정상이던 시간, 그 구간의 응답 시간을 바로 읽게 둔다. 구간 리포트에서 같은 값을 뽑을 때는 아래 쿼리를 쓴다.

| 패널 | 쿼리 (요지) | 읽는 법 |
| --- | --- | --- |
| 체크인 · 매니페스트 응답 시간 p95 · p99 | `histogram_quantile(0.95, sum by (le, cluster) (rate(http_server_requests_seconds_bucket{job="orbit-server", uri="/api/v1/vehicles/check-in"}[1m])))`, 매니페스트는 `uri=~"/api/v1/campaigns/.+/manifest"`, p99는 0.99 | 클러스터별 1분 p95 · p99(초) |
| VIP 주인 | `max by (pair, nodename) (orbit_vip_owner * on(instance) group_left(nodename) max by (instance, nodename) (node_uname_info{job="node"}))` | 쌍 · 노드마다 초록(가짐) 줄. 초록이 다른 노드로 옮겨 간 시각이 전환 시각 |
| 서비스 비정상 구간 | 5xx 비율 `(5xx rate ÷ 전체 rate) > bool 0.01`(클러스터별, `/actuator` 제외), 파드 부족 `kube_deployment_status_replicas_available{namespace=~"ota\|cdn"} < bool kube_deployment_spec_replicas` | 빨강이 비정상 구간 |
| 비정상이던 시간 | 위 두 식의 `sum_over_time((식)[$__range:5s]) * 5` | 고른 범위 안의 비정상 길이 합(초) |

대시보드 정의는 `ansible/roles/lgtm/files/network-loadtest.json`에서 관리한다. `lgtm` 역할은 이 파일을 `metric` VM의 `/var/lib/grafana/dashboards/network-loadtest.json`에 복사하고, Grafana의 기존 `orbit` provider가 해당 디렉터리에서 JSON을 읽는다. 최종 배포는 기존 대시보드 UID `adwc4tx`를 유지한다. [[Infra] 네트워크 현황](https://grafana.orbit-labs.space/d/adwc4tx/74dbfda)

[Infra] 전체 인프라 대시보드는 물리 호스트와 네트워크·서비스 VM의 상태 및 자원 사용량을 확인하는 데 사용한다. 켜짐 여부는 ON·OFF로, 사용률 게이지·막대는 70% 주황, 85% 빨강(CPU 온도는 75°C 주황, 90°C 빨강)으로 표시한다. VM 이름은 쌍의 1을 메인, 2를 서브로 보고 fw(M)·fw(S), rp-core(M)·rp-core(S), rp-ota(M)·rp-ota(S), rp-cdn(M)·rp-cdn(S)로 적는다. 14개 패널로 구성되며, 데이터 소스 변수 `ds`의 기본값은 Prometheus다. 기본 조회 범위는 최근 3시간이고 새로고침 간격은 5초다.

대시보드 정의는 `ansible/roles/lgtm/files/orbit-overview.json`에서 관리한다. `lgtm` 역할이 이 파일을 `metric` VM의 `/var/lib/grafana/dashboards/orbit-overview.json`에 배치하고, Grafana의 `orbit` provider가 해당 디렉터리에서 읽는다. 기존 UID `orbit-overview`를 유지한다. [[Infra] 전체 인프라](https://grafana.orbit-labs.space/d/orbit-overview/orbit-ed959c-eb8888-ec9790)

[Cluster] 클러스터 파드 대시보드는 클러스터 4개(OTA(M), OTA(S), CDN(M), CDN(S) 순서. 각각 라벨 `cluster`의 ota-main, ota-sub, cdn-main, cdn-sub)를 본다. 맨 위 왼쪽 클러스터 상태 표는 항목(수집 끊김, 준비 안 된 노드·워크로드, Pending·Failed·Unknown 파드, 재시작(1시간), OOMKilled)마다 클러스터 4개의 개수를 보여 주고, 오른쪽 ORBIT 서비스 파드 수는 ota·cdn namespace의 Deployment만 칸마다 `클러스터 · 서비스` 이름(OTA 서버 = orbit-server, 캠페인 대시보드 = orbit-visualization)과 준비된 파드 수, 조회 기간의 작은 추이 그래프를 보여 준다. 시스템 namespace는 클러스터 상태 표에서 본다. 그 아래에 클러스터 CPU 사용률(원형 게이지), 메모리 사용률, 메모리 limit 대비 사용률, CPU·메모리 요청 비율이 있다. 그 밖에 문제 파드·시작 못 하는 컨테이너·준비 안 된 워크로드 목록, orbit-server 파드 수와 HPA CPU 사용률, 클러스터 CPU·메모리 사용률, 파드별 CPU·메모리·메모리 limit 대비·CPU 제한·네트워크·재시작 상위 10개, 서비스별 Main·Sub Running 파드 수 표, Running 파드 목록(클러스터·namespace·워크로드·파드·노드), 노드별 자원 할당(할당 가능 CPU·메모리와 그 대비 요청·제한·사용 비율)(19개 패널)을 본다. 제한 비율은 100%를 넘을 수 있다(오버커밋, 100% 주황, 150% 빨강). 두 표는 열 머리의 깔때기로 거를 수 있다. 상태 표의 개수 칸은 0이면 색 없음, 1 이상이면 빨강이고, 사용률 막대·게이지는 70% 주황, 90% 빨강, CPU 제한 비율은 25% 주황, 50% 빨강이다. 파드 범례는 `워크로드 · 클러스터 · 파드 끝 5자리`로 적고, 퍼센트 막대·게이지는 0~100% 기준이다. [Service] OTA 서버 현황 대시보드는 OTA 클러스터의 수집 상태, 현재 버전 500·503, API·상태 코드별 5xx(최근 5분), API별 요청 수·평균·최대 응답 시간(대시보드 스트림 제외), JVM 힙, GC, DB 커넥션 풀과 대기·타임아웃, 에러·경고 로그(최근 5분 건수), 입구(Traefik) 요청, CDN Edge 상태, orbit-server 파드 수(OTA 클러스터별 HPA가 원하는 수·준비된 파드·최대), ORBIT 서비스 파드 수(클러스터 4개의 ota·cdn namespace Deployment별 준비된 파드), DB 커넥션 풀 사용률(클러스터별 사용 중 ÷ 풀 최대), DB 커넥션 수와 RDS 한도, 카나리 판정 스케줄러 동작·멈춤, 카나리 자동 판정 결과(최근 5분), 카나리 판정 주기 소요 시간(21개 패널)을 본다. 범례는 클러스터를 OTA(M)·OTA(S)로, 파드를 이름 끝 5자리로, 로그 레벨을 에러·경고로 줄여 적는다. 현재 버전 500·503 칸은 지금 떠 있는 orbit-server 파드가 시작된 뒤 센 500과 503 건수를 따로 보여 주고(원인과 대응이 달라 합치지 않고, 비율은 두지 않는다), 칸 이름의 버전은 kube-state-metrics `kube_pod_container_info`의 이미지 태그다. 파드가 재시작되거나 HPA로 줄면 그 파드의 수는 빠진다. API·상태 코드별 5xx는 5xx로 끝난 요청을 `클러스터 메서드 경로 상태 코드`별 최근 5분 건수로 그려, 같은 시간대의 503(DB 커넥션 고갈 등)과 500을 나눠 본다. 경로 `UNKNOWN`은 핸들러에 닿기 전에 실패한 요청이다. 서버의 `GlobalExceptionHandler`가 예외를 응답으로 바꾸면 지표의 `exception` 라벨이 `none`으로 남아, 예외별 구분은 서버가 예외를 지표에 남기게 된 뒤에 더한다. 입구 요청 수는 최근 5분 건수다(요청이 적은 시험에서 초당 값은 0으로 보임). 입구 요청 수와 입구 응답 코드는 CDN Edge 헬스체크(서버가 10초마다 부르는 `/<edge>/healthz`)를 뺀 값이다. 헬스체크는 orbit-gitops `cdn/base`에서 Edge마다 따로 둔 `edge-<이름>-health` Service로 받으므로 Traefik 지표의 서비스 이름(`*-health-*`)으로 골라 뺀다. Edge가 5초마다 서버에서 받아 가는 차단 목록 요청(`/api/v1/internal/cdn`)도 orbit-gitops `ota/base`의 전용 Service `orbit-server-cdn-internal`로 받으므로 같은 방식(`*-cdn-internal-*`)으로 뺀다. 아직 배포하지 않은 Edge(대전, 부산)의 헬스체크는 Traefik에서 404로 끝나 빠지지 않는다. CDN Edge 상태는 서버의 헬스체크 판정(`orbit_cdn_edge_healthy`, 연속 3회 실패면 중단)을 Edge마다 정상·중단으로 보여 준다. DB 커넥션 수와 RDS 한도는 클러스터별 Hikari 풀 최대·사용 중·유휴(`hikaricp_connections_*`)와 모든 클러스터의 풀 최대 합(앱이 RDS에 열 수 있는 최대 연결 수, 파드 수 × `maximum-pool-size`)을 RDS 최대 연결 수(`max_connections` 150) 점선과 함께 그린다. 풀 최대 합이 한도선에 가까우면 파드를 늘릴 때 RDS 연결이 모자란다. 한도는 `aws/terraform/rds.tf` 파라미터 그룹에 고정하고, 바꾸면 AWS 현황의 RDS 연결 수와 이 패널의 150도 함께 고친다(CloudWatch에는 `max_connections` 지표가 없다). 카나리 패널은 서버의 자동 판정 지표를 읽는다. 판정 결과는 `orbit_campaign_rollout_judgements_total{outcome}`(승격·중단·유지·실패, 모든 파드 합)이고, 소요 시간과 스케줄러 동작은 판정 주기 1회를 잰 `orbit_campaign_rollout_judge_seconds`(1분마다, 모든 파드가 돈다)다. 스케줄러는 최근 3분 동안 주기가 한 번도 돌지 않으면 멈춤으로 표시한다. 서버가 캠페인 ID를 라벨로 두지 않으므로 어느 캠페인이 승격·중단됐는지는 캠페인 진행 현황과 서버 로그에서 본다. 둘 다 기본 조회 범위 최근 3시간, 새로고침 5초이고, 범례의 `cluster`로 클러스터를 나눈다. 정의는 `ansible/roles/lgtm/files/k8s-pods.json`(UID `orbit-k8s-pods`), `orbit-server.json`(UID `orbit-server`). [[Cluster] 클러스터 파드](https://grafana.orbit-labs.space/d/orbit-k8s-pods), [[Service] OTA 서버 현황](https://grafana.orbit-labs.space/d/orbit-server)

[Service] OTA 업데이트 진행 대시보드는 차량 업데이트가 끝까지 가는지(매니페스트 발급 → CDN 다운로드 → 결과 보고)를 한 화면에서 본다. 다운로드 흐름은 orbit-server가 200으로 내준 매니페스트 요청(`http_server_requests_seconds_count`, uri `.../manifest`)과 CDN Edge가 받은 요청(Traefik `traefik_service_requests_total`의 Edge 서비스 `cdn-edge-<이름>-http`, 응답 코드별, CDN 클러스터 2개 합)을 겹쳐 그려, 발급은 있는데 다운로드가 없는 구간(차량이 CDN에 닿기 전에 실패)이 바로 보이게 한다. Edge 헬스체크 서비스(`cdn-edge-<이름>-health-http`)는 뺀다. 업데이트 결과는 서버의 `orbit_update_results_total{result, failure_reason}`(모든 파드 합)을 성공과 실패 사유(다운로드 실패, 해시 불일치, 서명 오류, 다운그레이드 거부, 설치 실패)별로 그린다. 실패한 차량 수가 아니라 보고된 결과 수라 같은 차량이 다시 보고하면 그만큼 늘고, 캠페인·차량 ID는 라벨이 없어 캠페인별로는 캠페인 진행 현황과 서버 로그에서 본다. 단계별 건수 패널은 세 단계의 건수를 나란히 그려 어느 단계에서 줄어드는지 본다. 세 그래프 모두 최근 5분 건수다. 맨 위에는 다른 대시보드와 같은 부하 시험 구간·핀 목록이 있다(5개 패널). 기본 조회 범위 최근 3시간, 새로고침 5초다. 정의는 `ansible/roles/lgtm/files/ota-update.json`, UID `orbit-ota-update`. [[Service] OTA 업데이트 진행](https://grafana.orbit-labs.space/d/orbit-ota-update)

[Cluster] 서비스별 파드 대시보드는 위쪽 변수에서 서비스(CDN Edge, orbit-server, Traefik, 캠페인 대시보드, CoreDNS, 여럿 선택 가능, 기본 CDN Edge·orbit-server·Traefik)와 클러스터를 고르면, 그 서비스 파드들을 하나씩 그린다. 클러스터 파드 대시보드가 상위 10개 파드만 보여 주는 것과 달리, 부하 시험 중 한 서비스의 파드끼리 부하가 고르게 나뉘는지 본다. 패널은 파드 CPU 사용량(코어), CPU limit 대비 사용률, CPU 제한에 걸린 비율(쓰로틀링, `container_cpu_cfs_throttled_periods_total` ÷ `container_cpu_cfs_periods_total`), 메모리 사용량(working set), 메모리 limit 대비 사용률, 네트워크(받기 위, 보내기 아래)이고, 맨 위에 부하 시험 구간·핀 목록이 있다(8개 패널). 서비스는 파드 이름(`edge-*`, `orbit-server-*`, `traefik-*`, `orbit-visualization-*`, `coredns-*`)으로 고르므로 새 서비스를 보려면 변수 `service`에 이름을 더한다. limit 대비 사용률은 70% 주황, 90% 빨강, 쓰로틀링은 25% 주황, 50% 빨강 점선이다. 범례는 `워크로드 · 클러스터 · 파드 끝 5자리`다. 기본 조회 범위 최근 3시간, 새로고침 5초다. 정의는 `ansible/roles/lgtm/files/service-pods.json`, UID `orbit-service-pods`. [[Cluster] 서비스별 파드](https://grafana.orbit-labs.space/d/orbit-service-pods)

[Infra] 구성도 기반 배치 대시보드는 맨 위 `부하 시험 구간·핀` 줄 아래에 재설계 구성도 순서대로 네 줄(row)로 나눈다. `입구 · 이중화`에는 fw, rp-core, rp-ota, rp-cdn 쌍마다 어느 쪽이 일하는지(활성·대기·중단)와 각 VM의 CPU·메모리·받는 트래픽(Mbps, 최댓값 NIC 1000) 게이지가 있다. 활성은 keepalived VIP를 지금 가진 쪽이다. fw·rp·클러스터 server VM마다 타이머(`orbit-vip-state.timer`, 5초)가 VIP가 자기 인터페이스에 있는지 보고 node-exporter textfile에 `orbit_vip_owner{pair="fw"|"rp-core"|"rp-ota"|"rp-cdn"|"<클러스터>"}`를 1 또는 0으로 쓴다(lgtm role `tasks/vip-state.yml`, `lgtm.yml` node-exporter 단계에서 깔림). 둘 다 대기면 VIP 주인이 없는 상태다. `클러스터`에는 OTA(M), OTA(S), CDN(M), CDN(S)가 한 열씩 있고, 위에서부터 입구 상태(rp가 Main 우선으로 보내는 기준, 네트워크 현황의 클러스터 입구 상태와 같은 계산)와 클러스터 VIP를 가진 server 노드, 클러스터 사용률(노드 allocatable 대비)과 서비스 사용률(OTA는 orbit-server, CDN은 CDN Edge, 파드 limit 대비) 게이지, 클러스터 CPU·메모리 사용과 한도, 서비스 파드 수·사용과 한도·초당 요청 수·송신 처리량(bps), HPA 표(지금·원하는 수·최대), VM 3대마다 CPU·메모리 게이지와 그 VM의 서비스 파드 표(파드, CPU 코어, 메모리, 맨 아래 파드 수)가 있다. 파드 표는 지표의 `node` 라벨로 거르고, ota·cdn·monitoring namespace와 Traefik만 보인다(cilium·CoreDNS 등 시스템 파드와 Argo CD는 뺀다). `기반 서버`에는 물리 호스트 5대(CPU 온도 포함), astra, vault, secure, log, metric이 있고(vault·secure·log·metric은 / 디스크 사용률도), `추이`에는 클러스터별 받은 요청(Traefik 입구, Main·Sub 전환 확인), 서비스별 요청 수, 서비스별 송신 처리량 그래프가 있다. orbit-server 요청은 `/actuator`를 뺀 `http_server_requests_seconds_count`, CDN Edge 요청은 Traefik의 `traefik_service_requests_total`(Edge 서비스, 헬스체크 제외)이다. 화면에서 만든 대시보드(UID `orbit-overview1`)를 파일로 옮긴 것이다. 기본 조회 범위 최근 3시간, 새로고침 30초다. 정의는 `ansible/roles/lgtm/files/orbit-overview1.json`. [[Infra] 구성도 기반 배치](https://grafana.orbit-labs.space/d/orbit-overview1)

[CI/CD] Argo CD 배포 현황 대시보드는 클러스터 4개의 Argo CD를 한 화면에서 본다. 왼쪽 위 숫자 칸 6개(수집 상태, 최근 10분 Sync 수, 다음 Git 확인까지, Synced 아닌 Application 수, 마지막 Git 확인, Healthy 아닌 Application 수)는 칸마다 OTA(M), OTA(S), CDN(M), CDN(S) 순서로 클러스터 4개를 보여 주고, 오른쪽 위에 1분마다 Git 요청 수와 그 아래 선택한 기간의 Sync 결과, 맨 아래에 Application별 상태 표가 있다(9개 패널). 기본 조회 범위는 최근 24시간이고, Git 확인 초가 1초씩 움직이도록 새로고침은 1초다(Grafana `min_refresh_interval = 1s`, 지표 수집은 5초마다). 패널 제목 옆 ⓘ에 같은 설명이 있다. 정의는 `ansible/roles/lgtm/files/argocd-overview.json`, UID `orbit-argocd`. [[CI/CD] Argo CD 배포 현황](https://grafana.orbit-labs.space/d/orbit-argocd)

색은 "색이 없으면 정상, 색이 있으면 볼 곳"을 기준으로 한다.

| 칸 | 뜻 | 색 |
| --- | --- | --- |
| 수집 상태 | metric이 그 클러스터의 Argo CD 지표를 읽는지 | 초록 수집 중, 빨강 끊김(Argo CD나 VIP 확인) |
| Synced 아닌 Application 수 | Git 내용과 클러스터가 다른 Application 수 | 0 색 없음, 1 이상 주황. Application 표에서 OutOfSync를 찾음. push 직후 잠깐 1은 정상 |
| Healthy 아닌 Application 수 | 정상 동작하지 않는 Application 수 | 0 색 없음, 1 이상 빨강. Application 표의 Health를 봄 |
| 최근 10분 Sync 수 | 최근 10분 동안 Git 내용을 클러스터에 적용(Sync)한 횟수(성공·실패 모두, `argocd_app_sync_total` 증가분과 10분 안에 처음 생긴 지표의 값). Sync는 몇 초 만에 끝나 5초 수집으로는 진행 중인 순간이 거의 잡히지 않아 횟수로 봄 | 0 색 없는 '없음', 1 이상 파랑 |
| 마지막 Git 확인 | Git 저장소에 새 커밋이 있는지 마지막으로 물어본 뒤 지난 초(`N초 전`). 보통 120~180초마다 0으로 돌아감([Argo CD 문서](argocd.md#지표)). 15분 넘게 확인이 없으면 '15분 넘게 없음' | 초록, 240초 넘으면 주황, 400초 넘으면 빨강(확인이 늦어짐, repo-server 확인) |
| 다음 Git 확인까지 | 늦어도 이 초 안에 다음 확인을 함(`N초 뒤`, 기본 주기 120초 + 흔들림 최대 60초 = 180초 기준 예상값). push를 바로 반영하려면 Argo CD 화면에서 Refresh | 파랑, 0이면 '곧' |
| Application 표 Sync | Git과 클러스터가 같은지 | 초록 Synced, 주황 OutOfSync, 빨강 Unknown |
| Application 표 Health | 동작 상태 | 초록 Healthy, 파랑 Progressing(시작 중), 보라 Suspended, 주황 Missing, 빨강 Degraded·Unknown |
| Application 표 진행 중 작업 | 지금 하는 작업 | 파랑 배포 중, 주황 삭제 중, '-' 없음 |
| Sync 결과 | 기간 안에 끝난 Sync 결과별 횟수 | 초록 Succeeded, 빨강 Failed·Error, 주황 Terminating, 파랑 Running |
| Git 요청 | 선(ls-remote)은 새 커밋 확인, 막대(fetch)는 새 커밋을 실제로 내려받음(push 뒤에만) | 클러스터·종류별 색 |

[Infra] AWS 현황 대시보드는 CloudWatch 데이터 소스로 AWS 쪽을 보고, 값이 정상인지 기준선으로 판단할 수 있게 둔다. 맨 위 줄에 VPN 터널별 상태, Origin 오프로드율(조회 기간), 펌웨어 업로드 수, VPN 처리량이 있고, 그 아래에 Origin 요청 수·첫 바이트 지연, Origin 내보낸 양·S3 객체 수, 맨 아래에 RDS 연결 수·CPU 사용률·읽기·쓰기 지연이 있다(11개 패널). 실험 중에 거의 바뀌지 않는 패널(비용, S3 버킷 크기, RDS 남은 저장 공간·메모리)과 그래프와 겹치는 숫자 칸, VPC 엔드포인트 패널은 두지 않는다(CloudWatch 콘솔에서 본다). VPN 터널은 터널 2개를 칸 하나씩 따로 보여 주므로 하나만 끊겨도 빨강이 된다. 칸 이름은 터널 바깥 주소의 끝자리다. RDS 연결 수의 주황 점선 80은 orbit-server 풀 최대 합(OTA 클러스터 2 × HPA 최대 4파드 × 파드당 10), 빨간 점선 150은 RDS `max_connections`(`aws/terraform/rds.tf`)다. 주황을 넘으면 앱 밖 연결이 섞인 것이고, 빨강에 닿으면 새 연결이 거부된다. Origin 패널은 펌웨어 Origin 버킷의 S3 요청 지표(`aws/terraform/s3_metrics.tf`, 필터 `EntireBucket`, 1분 단위)를 읽는다. 업로드가 정상으로 올라갔는지는 업로드 수로, 첫 바이트 지연(`FirstByteLatency` 평균·최대)은 Edge MISS가 Origin에서 받기 시작하기까지의 시간으로 본다. Origin 오프로드율은 조회 기간 동안 CDN Edge가 내려준 다운로드(Prometheus, Traefik `traefik_service_requests_total`의 Edge 서비스 `cdn-edge-<이름>-http` 2xx, CDN 클러스터 2개 합) 가운데 Origin GET까지 가지 않은 비율(1 - Origin GET ÷ Edge 다운로드)로, Prometheus와 CloudWatch 값을 Grafana 식(reduce·math)으로 합친다. Range로 나눠 받으면 조각마다 요청 하나로 센다. VPN 처리량의 보내기는 AWS로 간 쪽(`TunnelDataIn`), 받기는 AWS에서 온 쪽(`TunnelDataOut`)이다. 리소스는 차원 `*`로 찾아서 VPN·DB·버킷이 바뀌어도 대시보드를 고치지 않는다. CloudWatch 지표는 RDS·S3 요청 1분, VPN 5분 단위로만 새 값이 생긴다. 기본 조회 범위는 최근 6시간, 새로고침은 5초다. VPN 쿼리는 5분 간격으로 묶는다(더 짧으면 값이 빈 칸이 생겨 끊김으로 보인다). S3 객체 수는 CloudWatch 대신 metric VM이 1분마다 직접 센 값(Prometheus `orbit_s3_objects`)을 쓴다([S3 객체 수](#s3-객체-수)). 정의는 `ansible/roles/lgtm/files/aws-overview.json`, UID `orbit-aws`. [5. [Infra] AWS 현황](https://grafana.orbit-labs.space/d/orbit-aws)

### CloudWatch

Grafana는 metric VM에서 CloudWatch 공개 API로 지표를 읽는다. fw가 구역 → 인터넷 443을 허용하므로 따로 열 것은 없다. 비용 지표는 us-east-1에만 있어 같은 키로 데이터 소스를 하나 더 둔다.

- 키: 읽기 전용 IAM 사용자(CloudWatch 지표 읽기 `cloudwatch:GetMetricData`·`cloudwatch:ListMetrics` 등) 키를 Vault `secret/orbit/infra/lgtm`의 `cloudwatch_access_key_id`·`cloudwatch_secret_access_key`에 손으로 넣는다. 없으면 lgtm 플레이북이 멈춘다. 기존 키는 그대로 두고 두 키만 더한다.

  astra 개인 계정에서 한 줄씩 실행한다. `orbit-ssh-cert.sh`는 Vault 주소를 자기 안에서만 쓰므로 셸에 따로 넣는다. 값은 화면과 history에 남지 않는다.

  ```bash
  export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
  export VAULT_ADDR=https://vault.orbit-labs.space:8200 VAULT_CACERT=/opt/vault/tls/vault-ca.crt
  read -rsp 'access key id: ' AK; echo
  printf %s "$AK" | vault kv patch -mount=secret orbit/infra/lgtm cloudwatch_access_key_id=- && unset AK
  read -rsp 'secret access key: ' SK; echo
  printf %s "$SK" | vault kv patch -mount=secret orbit/infra/lgtm cloudwatch_secret_access_key=- && unset SK
  vault kv get -format=json -mount=secret orbit/infra/lgtm | jq -r '.data.data | keys[]'   # 키 이름만 확인
  ```

- 요금: Grafana는 대시보드를 화면에 열어 둔 동안에만 조회한다. 조회한 지표 1,000개당 0.01달러(GetMetricData)라, 새로고침 5초로 열어 두면 지표 수 × 720번/시간만큼 나간다. 보지 않을 때는 대시보드를 닫는다. CloudWatch로 Grafana 알림 규칙을 만들면 화면과 상관없이 계속 조회한다.

### S3 객체 수

CloudWatch `NumberOfObjects`는 하루 한 번만 계산돼 업로드 직후 개수를 볼 수 없다. 그래서 metric VM의 타이머 `orbit-s3-objects.timer`가 1분마다 버킷 목록(ListObjectsV2)을 세어 node-exporter textfile(`/var/lib/prometheus/node-exporter/orbit_s3_objects.prom`)에 쓰고, Prometheus가 node job으로 긁어 간다.

- 지표: `orbit_s3_objects`(객체 수), `orbit_s3_bytes`(크기 합), `orbit_s3_list_success`(마지막 조회 성공 1), `orbit_s3_list_timestamp_seconds`. 라벨 `bucket`.
- 대상 버킷: `lgtm_s3_count_buckets`(기본 `orbit-firmware-origin-prod`).
- 키: 위 CloudWatch 키를 같이 쓴다. 그 IAM 사용자에 대상 버킷의 `s3:ListBucket`을 손으로 더한다. 공개 S3 엔드포인트로 가며, 펌웨어 버킷 정책에는 VPCE 밖을 막는 Deny가 없다.
- 요금: LIST 요청 1,000건당 0.005달러 안팎이라 버킷 하나를 1분마다 세면 한 달 약 0.2달러다.
- 확인: metric에서 `systemctl list-timers orbit-s3-objects.timer`, `journalctl -u orbit-s3-objects.service -n 20`, `curl -s http://$(hostname -I | cut -d' ' -f1):9100/metrics | grep orbit_s3_`(node-exporter는 내부망 주소에만 붙음).

### 알림

`metric`의 Prometheus가 `ansible/roles/lgtm/files/rules/`에서 배포된 규칙(`/etc/prometheus/rules/`)을 평가한다. Alertmanager는 `ansible/roles/lgtm/templates/alertmanager.yml.j2`에서 배포한 설정(`/etc/prometheus/alertmanager.yml`, root·prometheus만 읽기 가능)에 따라 Discord로 전송한다.

| 알림 | 수신처 | 반복 | Vault 키 |
| --- | --- | --- | --- |
| `severity=critical` | `discord-critical`(장애 채널) | 1시간 | `discord_critical_webhook_url` |
| `severity=warning` | `discord-warning`(경고 채널) | 4시간 | `discord_warning_webhook_url` |
| 등급 없음 또는 그 외 등급 | `discord`(기존 채널) | 4시간 | `discord_webhook_url` |
| `Watchdog` | `watchdog`(Alertmanager API에서 조회) | — | — |

알림은 `alertname`, `cluster`, `host`, `pair` 기준으로 묶는다. 첫 알림은 30초 동안 모은 뒤 보내고 이후 묶음 변경은 5분 간격으로 전송한다. 해소 알림은 같은 Discord 채널에 보낸다.

공통 라벨은 `severity`, `team`, `target_type`, `target`이다. 해당하는 알림에는 `host`와 `pair`를 붙인다. `OrbitHostDown` 장애가 발생한 호스트의 `alert_scope=resource` 또는 `alert_scope=service` 알림을 억제한다. `target_type`과 `target`이 모두 일치하면 장애 알림이 해당 경고를 억제한다.

#### Prometheus 룰

룰 파일은 카나리, 인프라, 관측, 파드, 자원, 서비스, Watchdog 7개이고, 전체 룰의 조건과 대응은 [알림 기준과 대응 절차](alerts.md)에 둔다. 아래 표는 카나리와 Watchdog만 적는다. 카나리 룰 세 개는 경고 채널로 보낸다. 임곗값은 부하 시험과 운영 기록을 보고 조정한다.

| 룰 | 울리는 조건 | 지표 |
| --- | --- | --- |
| `OrbitCanaryHalted` | 최근 2분에 카나리 캠페인이 자동 중단(PAUSED)됨 | `orbit_campaign_rollout_judgements_total{outcome="halted"}` |
| `OrbitCanaryJudgeFailing` | 판정 실패가 5분 넘게 이어짐 | `orbit_campaign_rollout_judgements_total{outcome="failed"}` |
| `OrbitCanaryJudgeStopped` | orbit-server가 떠 있는데 판정 주기가 5분 넘게 한 번도 안 돎 | `orbit_campaign_rollout_judge_seconds_count`, `up{job="orbit-server"}` |
| `Watchdog` | 항상 firing이며 Alertmanager API에서 외부 감시가 조회함 | `vector(1)` |

#### 웹훅 준비

세 채널의 웹훅을 Vault의 `secret/orbit/infra/lgtm`에 표의 키로 저장한다. 기존 채널은 `discord_webhook_url`을 유지한다. LGTM 플레이북은 세 값의 형식과 중복 여부를 검사한다. 키를 갱신한 뒤 LGTM 플레이북을 다시 적용한다.

웹훅을 교체할 때는 astra의 개인 계정 SSH 세션에서 Vault 인증을 준비한 뒤 실행한다. 예시는 경고 채널을 갱신한다. 다른 채널은 표의 해당 키로 `webhook_key`를 바꾼다. `vault kv patch`는 지정한 키만 갱신한다.

```bash
webhook_key=discord_warning_webhook_url
if read -rsp 'Discord webhook URL: ' webhook_value; then
  echo
  printf '%s' "$webhook_value" | vault kv patch -mount=secret orbit/infra/lgtm "${webhook_key}=-"
  patch_status=$?
  unset webhook_value
  test "$patch_status" -eq 0
fi
```

#### 적용 확인

`metric` VM의 SSH 세션에서 현재 디렉터리와 관계없이 아래 명령을 실행한다. 설정과 룰 검사에 성공하고, Prometheus의 Alerts 화면에 룰 파일 7개의 룰과 `Watchdog`이 보여야 한다. 마지막 명령에는 `Watchdog` 상태가 `active`로 나와야 한다.

```bash
sudo amtool check-config /etc/prometheus/alertmanager.yml
promtool check rules /etc/prometheus/rules/*.yml
sudo amtool config routes test --config.file=/etc/prometheus/alertmanager.yml --verify.receivers=discord-critical alertname=OrbitRouteTest severity=critical
sudo amtool config routes test --config.file=/etc/prometheus/alertmanager.yml --verify.receivers=discord-warning alertname=OrbitRouteTest severity=warning
sudo amtool config routes test --config.file=/etc/prometheus/alertmanager.yml --verify.receivers=discord alertname=OrbitRouteTest
curl -fsS 'http://127.0.0.1:9093/api/v2/alerts?filter=alertname%3DWatchdog' |
  jq -e 'any(.[]; .labels.alertname == "Watchdog" and .status.state == "active")'
```

실제 전송을 확인할 때는 채널 담당자에게 시험을 알리고 `metric` VM에서 아래 명령을 실행한다. 시험 알림은 3분 후 종료한다. 첫 묶음 대기 30초가 지나면 장애·경고·기존 채널 각각에 시험 알림 한 건이 도착하는지 확인한다.

```bash
until_utc="$(date -u -d '+3 minutes' +%FT%TZ)"
amtool alert add --alertmanager.url=http://127.0.0.1:9093 --end="$until_utc" --annotation='summary=[시험] 장애 채널' OrbitRouteTest severity=critical
amtool alert add --alertmanager.url=http://127.0.0.1:9093 --end="$until_utc" --annotation='summary=[시험] 경고 채널' OrbitRouteTest severity=warning
amtool alert add --alertmanager.url=http://127.0.0.1:9093 --end="$until_utc" --annotation='summary=[시험] 기존 채널' OrbitRouteTest
```

### Grafana 로그 알림

Grafana 조직 `1`의 `ORBIT 로그 알림` 폴더에 이벤트 규칙 8개와 호스트 로그 미수집 규칙 15개를 파일로 관리한다. 두 그룹은 1분마다 평가한다. 검색식과 조사 기준은 [EFK의 Grafana 경보 검색 기준](efk.md#grafana-경보-검색-기준)을 참고한다.

| 배포 파일 | 역할 |
| --- | --- |
| `orbit-log-rules.yml` | `orbit-log-alerts` 그룹의 Edge·Fluent Bit·커널·keepalived·etcd 경보 |
| `orbit-host-log-silence.yml` | `orbit-host-log-silence` 그룹의 호스트별 미수집 경보 |
| `orbit-log-policy.yml` | 조직 전체 알림 정책. Grafana 기본 수신처 `empty` 아래에 로그 알림 분기를 둔다 |
| `orbit-log-contacts.yml` | Ansible이 `grafana-log-contacts.yml.j2`에서 렌더링하는 Discord 수신처 |

`alert_scope=logs`인 경보는 `severity=warning`이면 `orbit-log-warning`(경고 채널), `severity=critical`이면 `orbit-log-critical`(장애 채널)로 간다. Discord 메시지에 규칙 요약과 `kibana_url`이 포함된다. 어느 분기에도 맞지 않는 경보는 기본 수신처 `empty`로 가고 전송되지 않는다. `empty`는 Grafana가 기본 Alertmanager 설정(`pkg/setting/setting_unified_alerting.go`의 `alertmanagerDefaultConfiguration`)으로 빈 DB에도 만드는 전송 수단 없는 수신처라 저장소에서 정의하지 않는다. 파일 provisioning은 `receivers`가 빈 연락처를 만들지 않으므로 같은 수신처를 파일로 정의할 수도 없다. Grafana 판을 올릴 때는 빈 DB에서 이 기본값이 그대로인지 확인한다. 두 웹훅은 Vault `secret/orbit/infra/lgtm`의 `discord_warning_webhook_url`, `discord_critical_webhook_url`에서 읽는다.

1. 적용 전에 운영 Grafana의 **Alerting → Notification configuration → Notification policies → Default policy → More → Export**에서 정책 트리 전체를 YAML로 보관한다. 배포 시점에 기존 분기가 있으면 저장소 정책에 반영한 뒤 적용한다. 최초 전환에는 UI 규칙 그룹도 내보내고, 검증용 Grafana에서 먼저 로드한 뒤 운영의 동일 UID 규칙과 astra 시험용 규칙을 확인한다. [Grafana 파일 provisioning](https://grafana.com/docs/grafana/latest/alerting/set-up/provision-alerting-resources/file-provisioning/)
2. astra에서 [LGTM 플레이북](#플레이북)을 `--limit metric`으로 실행한다. `grafana-log-alerting.yml`이 `metric`의 `/etc/grafana/provisioning/alerting/`에 파일 4개를 설치하고, 파일이 바뀌면 `grafana-server`를 재시작한다. 규칙 변경은 저장소의 YAML에 반영하고 같은 방식으로 적용한다.
3. `metric` SSH 세션에서 아래 명령으로 서비스가 `active`인지, 재시작 시각 이후 provisioning 오류가 없는지 확인한다. Grafana의 **Alert rules**에서 두 그룹의 규칙 수(8개와 15개), 중복 UID, 최근 평가 상태를 확인한다. **Notification policies**에서 라벨과 수신처를 대조한다. 검증용 채널로 등급별 시험 알림을 보내 각 채널의 수신, 본문과 Kibana 링크를 확인한다.

```bash
sudo systemctl is-active grafana-server
sudo journalctl -u grafana-server --since '15 minutes ago' --no-pager
```

원복할 때는 보관한 정책 전체를 배포에 사용하고 Grafana에서 기존 분기와 수신처를 확인한다. 규칙과 연락처를 제거해야 하면 #238에서 생성한 UID를 지정한 `deleteRules`, `deleteContactPoints` 설정을 검증용 Grafana에서 확인한 뒤 적용한다. 정책을 복구해 수신처 참조를 정리한 다음 연락처를 제거하고, Grafana 재시작 후 기존 경보 경로와 #238 리소스 정리를 확인한다. [Grafana 삭제 설정](https://grafana.com/docs/grafana/latest/alerting/set-up/provision-alerting-resources/file-provisioning/)

## 이미지 렌더러

Grafana의 패널·대시보드를 PNG로 받는다(`/render/d-solo/<uid>/x?panelId=<n>`, 화면의 패널 메뉴 Share → Link → Direct link rendered image). 부하 시험 기록에 Grafana 화면을 넣을 때 쓴다.

- 구성: GitHub Releases의 `grafana-image-renderer-linux-amd64`(`lgtm_renderer_version`, checksum 고정)를 `/usr/local/bin`에 두고, 브라우저는 Google Chrome apt 저장소의 `google-chrome-stable`을 쓴다. Ubuntu noble의 `chromium`은 snap이라 쓰지 않는다. Chrome은 저장소에 최신 판만 있어 설치된 판에서 `apt-mark hold`로 멈춘다. 한글 글꼴은 `fonts-noto-cjk`.
- 서비스: `grafana-image-renderer.service`(DynamicUser, `MemoryMax=2G`, 동시 3개). `127.0.0.1:8081`에만 붙어 방화벽 변경이 없다. Grafana `[rendering]`이 이 주소를 부르고, 렌더러의 Chrome은 `http://127.0.0.1:3000/`으로 Grafana를 다시 연다.
- 토큰: Grafana와 렌더러 사이 `X-Auth-Token`은 Vault `secret/orbit/infra/lgtm`의 `grafana_renderer_token`(처음 실행할 때 만듦). metric의 `/etc/grafana/orbit/renderer-token`(Grafana)과 `/etc/default/grafana-image-renderer`(root만)에 둔다.
- 확인: metric에서 `systemctl status grafana-image-renderer`, `curl -s http://127.0.0.1:8081/healthz`(`OK`). 플레이북 확인 단계가 첫 대시보드를 PNG로 그려 본다.
- 판 올리기: `lgtm_renderer_version`과 `lgtm_renderer_checksum`(Releases의 sha256)을 같이 바꾼다. Chrome은 metric에서 `sudo apt-mark unhold google-chrome-stable && sudo apt-get install --only-upgrade google-chrome-stable && sudo apt-mark hold google-chrome-stable` 뒤 `sudo systemctl restart grafana-image-renderer`.

## 방화벽

체인 `ORBIT-METRICS`가 아래 포트를 허용한 출발지에서만 받고 나머지는 버린다. 출발지는 `lgtm_fw_allow`의 `hosts`(인벤토리 호스트, 주소는 `obs_src_ip`)나 `ips`(인벤토리 밖 주소)로 적는다. 다른 포트는 건드리지 않는다. 연결은 INPUT 맨 뒤에 붙인다(vault의 `ORBIT-VAULT`, log의 `ORBIT-EFK`는 맨 앞). fw 쌍에는 이 체인을 두지 않고 fw role의 nftables가 metric의 9100만 받는다.

| 호스트 | 포트 | 허용 |
| --- | --- | --- |
| metric | 3000 | astra, rp-core 두 대, 자기 자신 |
| metric | 9090 | astra, 클러스터 VM 12대(Prometheus agent의 remote write), 자기 자신 |
| metric | 9093 | astra, io(`io_ip`, 부하 시험 알림 경로 감시), 자기 자신 |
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
sudo journalctl -u grafana-server --since '-10 min' --no-pager | grep -i 'failed to save dashboard'   # 출력이 없어야 함
```

### 네트워크 현황 대시보드 배포 확인

astra의 `ansible/`에서 이 문서의 플레이북 실행 절차에 따라 SSH 인증서와 Vault 환경을 준비한 뒤 `ansible-playbook playbooks/lgtm.yml -K --limit metric`을 실행한다.

`metric` VM의 SSH 세션에서 아래 명령으로 최종 파일의 UID와 패널 수를 확인한다. 두 조건이 맞으면 `true`가 출력된다.

```sh
jq -e '.metadata.name == "adwc4tx" and (.spec.elements | length == 33)' \
  /var/lib/grafana/dashboards/network-loadtest.json
```

Grafana에서 기존 대시보드를 열어 33개 패널(맨 위 부하 시험 구간·핀 목록 2개 포함)이 표시되고, 수집 중인 대상의 평상시 데이터가 조회되는지 확인한다.

#### 이슈 #90 검증 결과

- 별도 UID `orbit-network-loadtest`로 배포한 검증용 대시보드가 기존 대시보드와 함께 Grafana 목록에 표시됐다.
- 최종 적용 후 `metric` VM에 배치된 JSON에서 기존 UID `adwc4tx`와 패널 정의 11개를 확인했다. 최종 적용 후 기존 대시보드 화면의 패널 표시 확인은 남아 있다.
- `sol`이 꺼져 있던 동안 Prometheus 수집 대상 4개(`10.10.0.201:9100`, `10.10.41.1~3:9100`)에 연결할 수 없어 플레이북의 `수집 대상이 모두 up인지` 단계가 실패했다.
- 이번 작업은 부하테스트를 위한 사전 준비이며, 실제 OTA·CDN 부하테스트는 아직 실행하지 않았다.
- 2026-12-02 #115에서 확인: 화면에서 만든 원본(UID `adwc4tx`)이 남아 있어 파일 버전이 화면에 반영되지 않았고, 검증용 대시보드는 프로비전된 채 남아 있었다. 정리 내용은 [기록](#기록) 2026-12-02.

### 전체 인프라 대시보드 배포 확인

astra의 `ansible/`에서 이 문서의 플레이북 실행 절차에 따라 SSH 인증서와 Vault 환경을 준비한 뒤 `ansible-playbook playbooks/lgtm.yml -K --limit metric`을 실행한다.

`metric` VM의 SSH 세션에서 최종 배포 파일의 UID, 제목, 패널 정의 수를 확인한다. 세 조건이 모두 맞으면 `true`가 출력된다.

```sh
jq -e '.metadata.name == "orbit-overview" and
  .spec.title == "4. [Infra] 전체 인프라" and
  (.spec.elements | length == 16)' \
  /var/lib/grafana/dashboards/orbit-overview.json
```

Grafana에서 기존 대시보드를 열어 16개 패널(맨 위 부하 시험 구간·핀 목록 2개 포함)이 표시되고, 수집 중인 대상의 Prometheus 데이터가 조회되는지 확인한다.

#### 이슈 #92 검증 결과

- Ansible 문법 검사와 `--check --diff` 미리보기를 통과했다. 미리보기에서는 대시보드 JSON 배치 1건이 변경 예정으로 표시됐다.
- 검증용 UID `orbit-overview-verify`로 배포한 대시보드가 기존 대시보드와 함께 Grafana 목록에 표시됐다. 검증용 배포 실행의 `수집 대상이 모두 up인지` 단계는 실패했다.
- 최종 적용 후 `metric` VM에서 UID `orbit-overview`, 제목 `ORBIT 인프라 현황`, 패널 정의 14개를 확인했다. 기존 Grafana 링크에서 패널 표시와 Prometheus 데이터 조회를 확인했다.
- 2026-12-02 #115에서 확인: 위 링크에서 본 것은 화면에서 만든 원본(UID `orbit-overview`)이었고, 파일 버전은 같은 UID 때문에 반영되지 않았다. 검증용 대시보드는 프로비전된 채 남아 있었다. 정리 내용은 [기록](#기록) 2026-12-02.

## 기록

| 날짜 | 작업 | 결과 |
| --- | --- | --- |
| 2026-11-12 | 적용 | 첫 미리보기가 `copy` 내용의 `ansible_managed`로 실패해 고침(`fca42a9`, VM에 추가 수집기가 따라 깔리지 않게 `install_recommends: false`도 함께). 미리보기, 적용, 재실행 4대 `changed=0`. target 7개 up. 설치 버전: prometheus 2.45.3+ds-2ubuntu0.3, prometheus-alertmanager 0.26.0+ds-1ubuntu0.3, prometheus-node-exporter 1.7.0-1ubuntu0.3, grafana 13.2.6 (모두 hold). 9100은 4대 모두 내부망 주소에만 붙음 |
| 2026-11-13 | 호스트 Fluent Bit | `playbooks/fluent-bit.yml` 적용, 재실행 4대 `changed=0`. Kibana `orbit-host`에서 lgtm `grafana-server.service` 로그 확인 |
| 2026-11-13 | 재부팅 확인 | lgtm 재부팅 뒤 Prometheus, Alertmanager, Grafana, node-exporter, Fluent Bit 자동 시작. 9100 `10.0.0.206`, `ORBIT-METRICS` 유지. 재실행 `changed=0` |
| 2026-11-29 | [#90 네트워크 부하테스트 대시보드 배포](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/90) | 검증용 대시보드 등록을 확인했다. 최종 배포 파일에서 기존 UID `adwc4tx`와 패널 정의 11개를 확인했다. |
| 2026-11-29 | [#92 인프라 현황 대시보드 배포](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/92) | 검증용 대시보드 등록을 확인하고 기존 UID `orbit-overview`로 최종 적용했다. 기존 Grafana 링크에서 14개 패널과 Prometheus 데이터 조회를 확인했다. |
| 2026-12-02 | [#115 대시보드 No data 수정·표시 정리](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/115) | 네트워크 부하테스트 5개 패널의 노드 이름 조인 대상과 rp-ota 주소를 고치고, orbit-server 5xx 비율은 요청이 없으면 '요청 없음'으로 표시. 11/29 검증용 프로비전 때문에 파일 경로가 검증용 대시보드에 묶여 `same uid already exists`로 저장이 거부되던 것을 정리: metric에서 두 파일을 지워 묶음을 풀고, 검증용 2개(`orbit-network-loadtest`, `orbit-overview-verify`)와 화면 원본 2개를 화면에서 영구 삭제한 뒤 lgtm으로 파일을 다시 놓아 원래 UID(`adwc4tx`, `orbit-overview`)로 파일 버전을 다시 만듦(원본은 JSON 백업, 내용은 파일과 같음). 적용 뒤 Grafana 저장 오류 없음. 같은 이슈에서 화면에서 고친 네트워크 부하테스트(22개 패널, 범례 받기·보내기, 게이지·막대 0~1000 Mbps, 클러스터 입구 상태 패널 추가, fw·rp-core 1·2 분리)와 클러스터 파드(워크로드 범례, 퍼센트 0~100%, 서비스별 Main·Sub 파드 수와 Running 파드 목록·노드별 자원 할당 표 추가, 문제·사용률 색 기준 정리, 클러스터 표시 이름 OTA(M)·OTA(S)·CDN(M)·CDN(S), 맨 위 상태 칸 40개를 항목×클러스터 상태 표와 요청 비율 막대로, namespace별 Running 파드 수를 숫자 칸으로, 파드 범례를 워크로드 먼저로, 화면에서 고친 배치)를 파일에 반영. Argo CD 배포 상태는 화면에서 고친 배치로, 숫자 칸을 OTA(M)·OTA(S)·CDN(M)·CDN(S) 순서와 이름으로, Git 확인을 `N초 전`·`N초 뒤`로 1초마다 새로고침(Grafana `min_refresh_interval = 1s`), 색 기준(색 없으면 정상)과 패널 설명 정리. 인프라 현황은 색 기준 통일, 켜짐 여부 ON·OFF, VM 이름 fw(M)·fw(S) 식. Argo CD 배포 상태에 배포 중 수·진행 중 작업과 Git 확인 패널을 더하고, repo-server 지표를 NodePort 31084로 내놓아 job `argocd-repo-server`로 수집. orbit-server 5xx는 최근 5분 대신 현재 버전 기준 비율·건수로, 입구 요청은 초당 값 대신 최근 5분 건수로 |
