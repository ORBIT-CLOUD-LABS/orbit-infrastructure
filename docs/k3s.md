# k3s 클러스터 4개

구성: [#61](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/61) (재설계). 옛 단일 클러스터(polaris + 워커 3대, SQLite)의 구성과 재설치 기록은 [#3](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/3), [#28](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/28)과 이 문서의 Git 이력에 있다.
이 문서에는 이름과 절차만 기록한다. join 토큰, Cilium CA 키, kubeconfig 내용은 Git·Issue·PR·문서·채팅 어디에도 남기지 않는다.

## 구성

노트북마다 클러스터 하나, 클러스터마다 server VM 3대(내장 etcd). 워커(agent)는 두지 않는다.

| 클러스터 | 그룹 | 노트북 | server | 입구·API VIP | cluster.id | Pod 대역 | Service 대역 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `ota-main` | `ota_main` | sol | `ota-main-1`~`3` (`10.10.41.1`~`.3`) | `10.10.41.100` (입구 `10.10.41.101`) | 1 | `10.41.0.0/16` | `10.141.0.0/16` |
| `ota-sub` | `ota_sub` | mercury | `ota-sub-1`~`3` (`10.10.42.1`~`.3`) | `10.10.42.100` (입구 `10.10.42.101`) | 2 | `10.42.0.0/16` | `10.142.0.0/16` |
| `cdn-main` | `cdn_main` | vesper | `cdn-main-1`~`3` (`10.10.51.1`~`.3`) | `10.10.51.100` | 3 | `10.51.0.0/16` | `10.151.0.0/16` |
| `cdn-sub` | `cdn_sub` | terra | `cdn-sub-1`~`3` (`10.10.52.1`~`.3`) | `10.10.52.100` | 4 | `10.52.0.0/16` | `10.152.0.0/16` |

| 항목 | 값 |
| --- | --- |
| 버전 | k3s `v1.35.9+k3s1`, Cilium `1.20.4` (`inventory/group_vars/k3s.yml`) |
| 클러스터별 값 | `inventory/group_vars/<클러스터 그룹>.yml` (이름, ID, 대역, VRRP ID) |
| 데이터 저장소 | 내장 etcd. `-1`이 `cluster-init`, `-2`·`-3`이 붙음. 한 대가 멈춰도 두 대로 정족수 유지 |
| taint | 없음. 3대 모두 일반 파드를 받음 |
| 입구·API VIP | keepalived. 3대가 VRRP(unicast)로 `10.10.<구역>.100`을 나눠 가짐. 평소 `-1`, 자기 API 서버(`/readyz`)가 두 번(CDN 클러스터는 15번) 연속 응답하지 않으면 내려놓음 ([API 확인 완화](#api-확인-완화-cdn)) |
| 클러스터 입구 | k3s 기본 Traefik을 NodePort로: HTTP `30080`, HTTPS `30443`. servicelb(klipper)는 끔. rp-ota·rp-cdn이 VIP의 이 포트로 보냄. HTTP 요청 읽기 상한 `600s`(`k3s_ingress_read_timeout`, Traefik v3 기본 60s는 큰 펌웨어 업로드를 끊음, [리버스 프록시 문서](reverse-proxy.md#펌웨어-업로드와-대시보드-스트림-ota)). Ingress status에는 VIP를 적음(`publishedService` 끄고 `ingressendpoint.ip`). k3s 기본값은 Traefik Service 주소를 복사하는데 NodePort라 비어, Argo CD가 Ingress를 계속 Progressing으로 봤음. status의 주소는 Argo CD Healthy 판단용일 뿐 요청이 통하는지는 뜻하지 않음. 파드 3개(`k3s_ingress_replicas`)를 노드마다 하나씩(hostname 기준 분산, `ScheduleAnyway`) 두고 PDB `maxUnavailable: 1`, request cpu 250m · memory 256Mi(`k3s_ingress_requests`), limit 없음. 한 노드가 죽어도 남은 파드가 바로 받는다. Service `externalTrafficPolicy`(`k3s_ingress_traffic_policy`)는 ota `Cluster`, CDN `Local`([입구 트래픽 정책](#입구-트래픽-정책-cdn)) |
| 네트워크 | flannel·k3s NetworkPolicy 끄고 Cilium. Cilium은 각 노드의 자기 API 서버(`127.0.0.1:6443`)로 붙음 |
| Cluster Mesh | 4개 클러스터를 Cilium Cluster Mesh로 묶음. clustermesh-apiserver NodePort `32379`, 다른 클러스터는 VIP의 이 포트로 붙음. 4개가 같은 Cilium CA를 씀 |
| Hubble | 클러스터마다 Hubble Relay. Hubble UI는 `ota-main`에만 두고 NodePort `31235` (`10.10.41.100:31235`). Cluster Mesh로 4개 클러스터 흐름을 함께 봄. rp-core의 `hubble` 도메인이 이 주소로 |
| cilium-agent 자원 | 요청 cpu 200m · memory 512Mi(`k3s_cilium_agent_requests`), 상한 없음. 없으면 노드가 꽉 찼을 때 CPU 몫이 가장 낮게 잡힘 |
| CoreDNS | k3s 내장. 파드 2개(`k3s_coredns_replicas`)를 `kubectl scale`로 둠. 내장 매니페스트는 replicas를 적지 않아 k3s를 다시 시작해도 2개로 남고, 매니페스트의 hostname 분산(`DoNotSchedule`)으로 서로 다른 노드에 뜸. 1개면 그 노드가 죽을 때 클러스터 안 이름 풀이가 멈춤 |
| kubeconfig | `cluster.yml`을 실행한 astra 계정의 `~/.kube/orbit-<클러스터 이름>.yaml` (`0600`). 서버 주소는 VIP, 클러스터·컨텍스트·사용자 이름은 클러스터 이름 |
| 비밀값 (Vault KV) | join 토큰 `secret/orbit/infra/k3s-<클러스터 이름>` (`token`), Cilium CA `secret/orbit/infra/cilium-ca` (`ca_crt`, `ca_key`). 없으면 처음 실행할 때 만들어 저장 |
| Vault Kubernetes 인증 | 클러스터마다 `auth/kubernetes-<클러스터 이름>`. Vault가 그 클러스터 VIP의 6443으로 TokenReview ([Vault 문서](vault.md)) |

방화벽(fw)에서 열어야 하는 것 (구역 사이): astra·vault → VIP 6443, rp-ota → OTA 입구 VIP(`.101`) 30080·30443, rp-cdn → CDN VIP(`.100`) 30080·30443, rp-core → `10.10.41.100:31235`, 클러스터 구역끼리 TCP 32379(clustermesh-apiserver), UDP 8472(VXLAN), TCP 4240(health), TCP 4244(Hubble peer).

## 입구 VIP (ota)

OTA 클러스터 2개는 입구 전용 VIP `10.10.<구역>.101`을 API VIP(`.100`)와 따로 둔다. orbit-server 파드가 모두 죽어도 클러스터와 Traefik은 살아 있어서, rp-ota는 연결이 되고 503을 받는다. rp-ota는 503을 넘기지 않으므로([리버스 프록시 문서](reverse-proxy.md#mainsub-전환-rp_ota-rp_cdn)) 체크인이 Sub로 가지 않는다. 그래서 준비된 파드가 없으면 입구 VIP를 내려놓아 rp-ota가 연결 실패로 보고 Sub로 넘기게 한다. 연결 실패는 POST도 다시 보낸다.

| 항목 | 값 |
| --- | --- |
| 대상 | `k3s_ingress_check_service`를 둔 클러스터. `ota_main`·`ota_sub`: `ota/orbit-server` |
| 주소 | `k3s_ingress_vip` (`group_vars/k3s.yml`). 다른 클러스터는 `k3s_vip`와 같음 |
| keepalived | 같은 keepalived에 인스턴스 하나 더(`<클러스터 이름>-ingress`, VRRP ID `구역 + 100`: 141·142). 우선순위와 짝은 API VIP와 같음 |
| 확인 | `/etc/keepalived/k3s-ingress-check.sh`. 이 노드의 API 서버로 `orbit-server` Service의 EndpointSlice를 읽어 `ready: true`가 하나라도 있으면 성공. 5초 간격, 두 번 실패하면 내려놓고 두 번 성공하면 다시 가짐. 클러스터 전체 상태라 세 대가 함께 내려놓음 |
| 그대로 남는 것 | API VIP `.100`: kubeconfig, Vault TokenReview, Argo CD 지표, Cluster Mesh, Hubble UI |
| Ingress status | 입구 VIP를 적음(`ingressendpoint.ip`) |

- 파드가 0개가 된 뒤 VIP가 사라지기까지 최대 약 10초 걸린다. 그동안 rp-ota는 Traefik의 503을 그대로 돌려준다.
- 입구 VIP가 사라지면 rp-ota는 3초 연결 시간 초과(`rproxy_connect_timeout`)로 그 요청을 Sub로 다시 보내고, 10초에 3번이 쌓이면 Main을 10초 동안 뺀다.
- 파드가 다시 준비되면 약 10초 뒤 VIP가 돌아오고, rp-ota는 Main을 뺀 10초가 지나면 다시 Main으로 보낸다.
- CDN 클러스터는 입구 VIP를 따로 두지 않는다. Traefik은 준비된 파드가 없는 Service에 503을 주고(k3s Traefik 차트 기본 `allowEmptyServices: true`), rp-cdn은 503을 Sub로 넘긴다. CDN Edge는 503을 직접 만들지 않아 과부하를 넘기는 일이 없다.

```bash
# OTA 클러스터 server에서
ip -br addr show dev enp1s0                     # 10.10.41.101이 붙은 노드가 입구 VIP 주인 (없으면 orbit-server 0개)
sudo /etc/keepalived/k3s-ingress-check.sh; echo $?   # 0이면 준비된 파드 있음
```

## 입구 트래픽 정책 (CDN)

[#282](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/282)

Traefik Service의 `externalTrafficPolicy`를 CDN 클러스터만 `Local`로 둔다. `Cluster`(기본값)면 VIP 노드가 받은 연결을 다른 노드의 Traefik으로도 넘기고, 펌웨어 바이트가 그만큼 노드 사이(VXLAN)를 한 번 더 건넌다. 12/18 부하 시험에서 다운로드가 몰릴 때 cdn-main에서 이 구간이 약 340Mbps였다(측정은 #282 댓글).

| 항목 | 값 |
| --- | --- |
| 변수 | `k3s_ingress_traffic_policy`. 기본 `Cluster`, `cdn_main`·`cdn_sub` group_vars에서 `Local` |
| 넣는 곳 | Traefik 차트 값 `service.spec.externalTrafficPolicy`. k3s v1.35.9+k3s1의 차트(40.x)는 `service.spec`을 Service에 그대로 넣는다 |
| 받는 쪽 | VIP를 가진 노드의 Traefik만. 그 노드에 준비된 Traefik이 없으면 연결이 실패한다(다른 노드로 넘기지 않음) |
| VIP가 넘어가면 | 새 VIP 노드의 Traefik이 받는다. 노드마다 Traefik이 하나씩 있어야 하는 이유 |
| 확인 | `cluster.yml` 마지막 확인이 Service 값이 변수와 같은지, `Local`이면 server마다 준비된 Traefik이 있는지 본다 |

- Traefik 분산은 `ScheduleAnyway`라 다시 뜰 때 한 노드에 몰릴 수 있다(12/16 cdn-main: main-2에 2개, main-3에 0개). `Local`에서는 Traefik이 없는 노드가 VIP를 가지면 다운로드가 끊기므로, 적용 전과 Traefik이 다시 뜬 뒤에 노드마다 하나인지 본다.
- Traefik이 Edge로 넘기는 구간(Traefik → Edge)은 이 설정과 상관없다. Traefik은 Edge 파드 IP로 바로 나눠 보내므로 다른 노드의 Edge로도 간다.

```bash
# astra에서. 노드마다 그 노드 NodePort로 Edge 헬스체크 (Local이라 그 노드 Traefik이 받아야 200)
ssh cdn-main-1 'for i in 1 2 3; do printf "10.10.51.$i "; curl -s -o /dev/null -w "%{http_code}\n" -H "Host: cdn.orbit-labs.space" http://10.10.51.$i:30080/seoul/healthz; done'
ssh cdn-main-1 'sudo k3s kubectl -n kube-system get pods -l app.kubernetes.io/name=traefik -o wide'   # 노드마다 하나
```

## 플레이북

astra 개인 계정으로 `ansible/`에서 실행한다 ([개인 계정 문서의 Ansible 실행](personal-accounts.md#ansible-실행)).

```bash
../scripts/orbit-ssh-cert.sh                       # SSH 인증서와 Vault 토큰 (8시간)
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)    # join 토큰·Cilium CA (secret/orbit/infra)
ansible-playbook playbooks/cluster.yml -K --check --diff   # 미리보기
ansible-playbook playbooks/cluster.yml -K                  # 적용
unset VAULT_TOKEN
```

| 순서 | 대상 | 하는 일 |
| --- | --- | --- |
| 1 | 클러스터마다 `-1` (한 대씩) | Vault에서 join 토큰을 읽고, 없으면 만들어 저장. `ota-main-1`에서 Cilium CA를 읽고, 없으면 만들어 저장 |
| 2 | `-1` 4대 | 커널 확인 → `config.yaml`(`cluster-init`), Cilium·Traefik 설정 → k3s 설치 → keepalived → kubeconfig를 astra로 |
| 3 | `-2` 4대 | `-1`에 붙음 (`server:`) → keepalived |
| 4 | `-3` 4대 | 같은 방식 |
| 5 | `-1` 4대 | CoreDNS를 2개로 (3대가 모두 붙은 뒤라야 서로 다른 노드에 뜸) |
| 6 | `-1` 4대 | 확인: 내장 etcd, 3대 Ready, 3대 모두 control-plane·etcd 라벨, taint 없음, Cilium·Hubble·clustermesh-apiserver rollout, Traefik Service `externalTrafficPolicy`(`Local`이면 server마다 준비된 Traefik), VIP가 한 대에만, astra에서 VIP로 `/readyz` 응답 |
| 7 | `-1` 4대 | Cluster Mesh 확인: `cilium-dbg status`의 `ClusterMesh: 3/3 remote clusters ready` |

- `-2`와 `-3`을 나눈 것은 etcd에 한 클러스터당 한 번에 한 대씩 붙이려는 것이다.
- 한 클러스터만 할 때는 `--limit ota_main`처럼 그룹을 준다. 이때 7단계는 나머지 클러스터가 아직 없으면 시간 초과로 실패한다.
- 처음 설치는 Cilium 이미지를 받느라 노드 Ready가 늦을 수 있다. `-e k3s_nodes_ready_retries=120`으로 대기를 20분으로 늘린다. 시간 초과로 실패하면 같은 명령을 다시 실행한다.
- 설정 파일이 바뀌면 그 노드의 k3s가 재시작된다. 한 클러스터의 3대가 같은 배치에 있지 않도록 위 순서로 돈다.

## 확인

```bash
export KUBECONFIG=~/.kube/orbit-ota-main.yaml
kubectl get nodes -o wide                                   # 3대, ROLES control-plane,etcd
kubectl -n kube-system get pods -o wide
kubectl -n kube-system exec ds/cilium -c cilium-agent -- cilium-dbg status | grep ClusterMesh
kubectl get ingress -A                                      # ADDRESS가 그 클러스터 VIP (OTA 클러스터)
```

VIP를 가진 노드는 그 클러스터의 server에서 확인한다.

```bash
ip -br addr show dev enp1s0      # 10.10.41.100이 붙어 있는 노드가 지금 주인
sudo journalctl -u keepalived -n 20
```

## 수신 패킷 분산

CDN 클러스터(`cdn_main`·`cdn_sub`), fw, rp-core, rp-cdn에서 켠다(`net_rps_enabled: true`). 작업은 base role의 `tasks/rps.yml`이고 k3s · fw · reverse_proxy role이 부른다. 값은 `net_rps_ifaces`(NIC), `net_rps_cpus`(비트마스크), `net_netdev_max_backlog`이다. VM NIC(virtio)의 수신 큐가 1개라 받은 패킷 처리(softirq)가 CPU0 하나에 몰린다. 12/9 부하 시험에서 `cdn-main-1`의 CPU0 softirq가 99.9%, 나머지 코어는 2~11%였고 패킷을 버리면서 다운로드 처리량이 떨어졌다.

| 항목 | 값 |
| --- | --- |
| RPS | `/sys/class/net/<NIC>/queues/rx-*/rps_cpus`를 비트마스크로. 이 파일은 재부팅하면 0으로 돌아가므로 `orbit-rps.service`(oneshot)가 NIC가 생긴 뒤 매번 다시 씀 (`net_rps_cpus`) |
| 대상별 값 | 클러스터 노드(4 vCPU): `enp1s0`, `e`(CPU1~3, CPU0은 NIC 인터럽트). fw(2 vCPU): `enp1s0` · `enp2s0`, `3`. rp-core · rp-cdn(2 vCPU): `enp1s0`, `3`. vCPU가 1개면 나눌 코어가 없어 base role이 멈춤 |
| 수신 대기열 | `net.core.netdev_max_backlog` 1000 → 5000, `/etc/sysctl.d/90-orbit-netdev.conf` (`net_netdev_max_backlog`) |
| 적용 | 클러스터는 `cluster.yml`(k3s를 재시작하지 않음), fw는 `fw.yml`, rp는 `reverse-proxy.yml`. 대기 쪽(-2)부터 |

```bash
cat /sys/class/net/enp1s0/queues/rx-*/rps_cpus     # 클러스터 노드 e, fw · rp 3
sysctl -n net.core.netdev_max_backlog              # 5000
systemctl is-enabled orbit-rps                     # enabled
grep -E "CPU|NET_RX" /proc/softirqs                # 부하 중 CPU1~3의 NET_RX도 늘어남
```

[커널 문서 Scaling in the Linux Networking Stack](https://docs.kernel.org/networking/scaling.html)

## API 확인 완화 (CDN)

[#283](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/283)

CDN 클러스터만 API 서버 확인을 15번 연속 실패해야 VIP를 내려놓는다. 다운로드가 몰려 CPU가 차면 노드가 살아 있어도 확인이 시간 초과되고, VIP가 넘어갔다가 돌아오면서 받던 다운로드가 끊긴다. 12/18 부하 시험(16:45~20:05)에서 cdn-main-1이 36번 모두 시간 초과로 VIP를 내려놓았고, 가장 긴 연속 실패는 약 58초였다. VRRP 광고가 늦어 넘어간 경우는 없었다.

| 항목 | 값 |
| --- | --- |
| 변수 | `k3s_vrrp_api_fall`. 기본 2, `cdn_main`·`cdn_sub` group_vars에서 15 |
| 간격·시간 초과 | 5초·4초. 모든 클러스터가 같음 |
| API 서버만 응답하지 않을 때 | 내려놓기까지 약 9초 → 약 74초 (시간 초과로 실패할 때). 그동안 VIP를 쓰는 kubeconfig, Vault TokenReview, Cluster Mesh 접속이 실패할 수 있음 |
| 노드가 꺼지거나 NIC가 끊길 때 | 그대로. 이 확인과 상관없이 VRRP 광고가 멈추면 몇 초 안에 넘어감 |

## 한 대가 멈췄을 때

- `-1`을 멈추면 keepalived가 VIP를 `-2`로 넘긴다. kubeconfig, Vault TokenReview, rp-ota·rp-cdn은 VIP로 접속하므로 그대로 동작한다.
- etcd는 두 대로 정족수를 유지한다. 두 대가 멈추면 그 클러스터의 API가 멈춘다.
- `-1`이 돌아오면 우선순위가 높아 VIP를 다시 가져간다.
- keepalived는 비정상 종료면 systemd가 2초 뒤 다시 띄운다(`/etc/systemd/system/keepalived.service.d/10-orbit-restart.conf`, `Restart=on-failure`). `systemctl stop`으로 멈춘 것은 그대로 둔다.

## 옛 클러스터 제거

옛 클러스터(polaris + sol, terra, luna 워커)는 재설계에서 버렸다. 물리 호스트의 k3s 제거와 Cilium 잔여 정리는 물리 호스트 네트워크 변경 작업([#56](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/56))에서 했다. polaris는 전원을 끄고 이 구성에서 뺐다.
