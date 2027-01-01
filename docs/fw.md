# 방화벽 쌍 (fw role)

구역 사이 통신이 지나는 방화벽 쌍 fw-1, fw-2를 다룬다. 둘 다 astra 위 VM이다. 물리 호스트의 주소와 astra NAT는 [network.md](network.md)에 둔다.

- 플레이북: `ansible/playbooks/fw.yml` (role `fw`)
- 값: `ansible/inventory/hosts.yml`(`lan_ip`, `outer_ip`, `zone_ips`), `ansible/inventory/group_vars/fw.yml`, `ansible/roles/fw/defaults/main.yml`(장치 이름, 포트)

## 주소

| 구역 | 대역 | fw-1 | fw-2 | VIP (게이트웨이) | NIC |
| --- | --- | --- | --- | --- | --- |
| 관리 | `10.10.0.0/24` | `.252` | `.253` | `.254` | 안쪽 `enp1s0` |
| 리버스 프록시 | `10.10.20.0/24` | `.252` | `.253` | `.254` | 안쪽 `enp1s0` |
| 관측 | `10.10.30.0/24` | `.252` | `.253` | `.254` | 안쪽 `enp1s0` |
| 클러스터 4개 | `10.10.41.0/24`, `.42`, `.51`, `.52` | `.252` | `.253` | `.254` | 안쪽 `enp1s0` |
| 바깥 | `10.10.10.0/24` | `.252` | `.253` | `.254` (바깥 VIP) | 바깥 `enp2s0` |

- 안쪽 NIC는 astra `br0`, 바깥 NIC는 astra 바깥 브리지에 붙는다. 주소는 VM을 만들 때 cloud-init이 넣고(libvirt role), VIP는 keepalived가 붙인다.
- fw의 기본 경로는 바깥 NIC로 astra 바깥 다리 `10.10.10.200`이다.
- 관측 구역으로 가는 수집은 방화벽을 거치지 않는다(각 호스트의 직접 경로). 관측 VM도 모든 구역으로 직접 보낸다. 단, 바깥 구역의 io는 `br-outer`에 있어 직접 닿지 않으므로 metric ↔ io는 양쪽 모두 fw를 거친다([lgtm.md](lgtm.md#수집-대상)의 경로 표).

## 규칙 (nftables)

`/etc/nftables.conf` 하나에 모두 있다. 파일 첫 줄이 `flush ruleset`이라 다시 읽으면 전체를 바꾼다. iptables로 넣은 규칙도 함께 지워지므로 fw에서는 다른 role의 iptables 단계를 쓰지 않는다.

통과(forward)는 기본 차단이고 아래만 허용한다. 응답(`established`, `related`)은 모두 허용한다.

| 출발 | 도착 | 포트 | 용도 |
| --- | --- | --- | --- |
| astra (`10.10.0.200`, `10.10.10.200`) | 모든 구역 | tcp 22, ping | Ansible, 관리 접속 |
| astra | 클러스터 구역 (API VIP `.100`) | tcp 6443 | `kubectl` |
| Tailscale 접속 (astra `10.10.10.200`으로 보임) | `vip-rp-int` `10.10.20.101` | tcp 443 | 관제 화면 |
| io `10.10.10.207` | `vip-rp-int` `10.10.20.101` | tcp 443 | Grafana로 Prometheus를 조회함 (orbit-loadtest). rp-core가 io는 `grafana`만 받음 ([리버스 프록시 문서](reverse-proxy.md#이름)) |
| astra · Tailscale 접속 (astra `10.10.10.200`) | `vip-rp-svc` `10.10.20.100` | tcp 443 | 서비스 (`ota`, `cdn`은 지금 내부에서만 씀). io는 이 길로 들어오지 않고 바깥 VIP로만 들어와 실제 차량과 같이 주소 변환을 거친다 |
| 바깥 VIP `10.10.10.254`로 들어온 요청 | `vip-rp-svc` `10.10.20.100` | tcp 443 | 서비스 입구 (DNAT, SNAT) |
| 클러스터 구역 | `vip-rp-svc` `10.10.20.100` | tcp 443 | OTA 서버의 CDN Edge 헬스체크(`cdn`), Edge의 차단 목록 조회(`ota`) |
| 클러스터 구역 | Vault `10.10.0.1` | tcp 8200 | ESO, 인증 |
| Vault | 클러스터 구역 | tcp 6443 | Kubernetes 인증 |
| io `10.10.10.207` | Vault `10.10.0.1` | tcp 8200 | 부하 시험 실행 서버의 펌웨어 서명 (AppRole `loadtest-runserver`, [Vault 문서](vault.md#부하-시험-실행-서버-approle)). io는 Vault를 fw 바깥 VIP로 보낸다([네트워크](network.md)) |
| rp-ota | OTA-Main·Sub 입구 VIP `10.10.41.101`, `10.10.42.101` (API VIP `.100`도) | tcp 30080·30443 | 서비스 (Traefik NodePort). 입구 전용 VIP ([k3s 문서](k3s.md#입구-vip-ota)). `.100`은 입구 VIP로 옮기는 동안 끊기지 않게 둠 |
| rp-cdn | CDN-Main·Sub 입구 VIP `10.10.51.100`, `10.10.52.100` | tcp 30080·30443 | 서비스 (Traefik NodePort) |
| rp-core | OTA-Main VIP `10.10.41.100` | tcp 31235 | Hubble UI (NodePort) |
| metric `10.10.30.2` | io `10.10.10.207` | tcp 9100 | 부하 발생기 node-exporter 수집 (`io_ip`) |
| io `10.10.10.207` | metric `10.10.30.2` | tcp 9093 | 부하 시험 알림 경로 감시가 Alertmanager에서 Watchdog을 읽음 (orbit-loadtest) |
| io `10.10.10.207` | log `10.10.30.1` | tcp 9200 | 분석 조회 래퍼가 읽기 전용 계정 `orbit_query`로 로그 검색 ([분석 조회 접근](query-access.md)) |
| 클러스터 구역 | 클러스터 구역 | tcp 4240·4244·32379, udp 8472, ping | Cluster Mesh |
| 모든 구역 | 인터넷 | tcp 53·80·443, udp 53·123, ping | DNS, NTP, 패키지, 이미지 |
| 관리 구역 | 인터넷 | udp 3478, udp 출발 41641 | 물리 호스트의 Tailscale 직접 연결 |
| 클러스터 구역 | AWS `10.20.0.0/16` (VPN 터널만) | tcp 3306·443 | RDS, S3 엔드포인트 |
| Vault `10.10.0.1` | AWS `10.20.0.0/16` (VPN 터널만) | tcp 443 | Vault 스냅샷 백업 (사설 S3 엔드포인트) |

- 같은 구역 안의 통신은 fw를 지나지 않는다.
- 터널이 없는 동안 AWS 대역으로 가는 것은 모두 버린다(`rt ipsec missing`).
- IPsec ESP + NAT-T(UDP `4500`) 캡슐화 오버헤드로 줄어드는 경로 MTU 때문에 대용량 S3 업로드·다운로드가 멈추지 않도록 `to_aws` 체인에서 TCP SYN의 MSS를 `1360`(`fw_vpn_mss`)으로 맞춘다.
- 버리는 패킷은 분당 10개까지 커널 로그에 `orbit-fw drop:`으로 남는다 (`sudo journalctl -k -g orbit-fw`).

주소 변환:

| 규칙 | 내용 | 이유 |
| --- | --- | --- |
| DNAT | 바깥 NIC로 `10.10.10.254:443`에 온 요청을 `10.10.20.100:443`으로 | astra가 와이파이로 들어온 443을 바깥 VIP로 넘김 |
| SNAT | 그 요청의 출발지를 `10.10.20.254`로 | 응답이 fw를 거쳐 돌아오고, fw가 넘어가도 같은 주소 |
| SNAT | 구역에서 바깥 NIC로 인터넷에 나가는 것의 출발지를 `10.10.10.254`로 | astra가 관리·관측 구역에 직접 닿아 있어, 없으면 응답이 fw를 건너뛰어 상태 추적에 막힘 |

fw 자신(input)은 ping, astra의 SSH, 짝의 VRRP·conntrackd, metric의 node-exporter 수집(tcp 9100)만 받는다. 나가는 것(output)은 막지 않는다.

ICMP redirect는 보내지 않는다(`send_redirects=0`). 모든 구역이 안쪽 NIC 하나에 있어서, 켜 두면 fw가 상대에게 직접 보내라고 알려 통신이 방화벽을 건너뛴다.

## 이중화 (keepalived, conntrackd)

- keepalived 인스턴스 하나에 VIP 8개(구역 7개의 `.254`, 바깥 `10.10.10.254`)를 넣어 함께 넘어간다. VRID `254`, 쌍끼리 unicast, 두 대가 같이 뜨면 fw-1(우선순위 150)이 가진다. 두 대 모두 `state BACKUP` + `nopreempt`라 fw-1이 죽었다 돌아와도 VIP는 fw-2에 남는다. VIP를 받은 쪽이 VPN을 다시 붙이므로, 되찾으면 장애 한 번에 VPN이 두 번 끊기고 그때마다 서버의 DB 연결이 끊긴다.
- 바깥 NIC가 끊겨도 FAULT가 되어 VIP를 내려놓는다.
- VIP를 손으로 fw-1에 되돌리기: fw-1의 keepalived가 떠 있는지(`ssh fw-1 'systemctl is-active keepalived'`) 확인한 뒤, VIP를 가진 fw-2에서 `ssh -t fw-2 'sudo systemctl restart keepalived'`. fw-2가 잠깐 빠지는 동안 fw-1이 VIP를 받고, 다시 뜬 fw-2는 되찾지 않는다. VPN이 한 번 끊기므로 시험·사용이 없을 때 한다.
- 상태가 바뀌면 `/usr/local/sbin/orbit-fw-notify.sh`가 conntrackd 동기화를 전환하고(conntrackd 예제 `primary-backup.sh`와 같은 순서) strongSwan을 켜거나 끈다. 기록: `sudo journalctl -t orbit-fw`
- conntrackd는 FTFW 방식으로 관리 구역 주소끼리 UDP 3780으로 연결 상태를 맞춘다. VIP를 넘겨받은 쪽이 기존 연결을 이어 받는다.
- keepalived는 비정상 종료면 systemd가 2초 뒤 다시 띄운다(`/etc/systemd/system/keepalived.service.d/10-orbit-restart.conf`, `Restart=on-failure`). `systemctl stop`으로 멈춘 것은 그대로 둔다. 대기 쪽 keepalived가 죽은 채로 남으면 전환이 되지 않기 때문이다.

## 수신 패킷 분산

VM NIC(virtio)의 수신 큐가 1개라 받은 패킷 처리(softirq)가 CPU0에 몰린다. 2026-12-14 부하 시험에서 fw-1의 cpu0 softirq가 77.5%였고 다른 코어는 한가했다. 두 NIC(`enp1s0`, `enp2s0`)의 RPS를 `3`(CPU0~1)으로 켜고 수신 대기열을 5000으로 둔다(`group_vars/fw.yml`의 `net_rps_*`). 동작과 확인 명령은 [k3s 문서 수신 패킷 분산](k3s.md#수신-패킷-분산)과 같다.

## AWS VPN (strongSwan, #75)

- `charon-systemd`와 `strongswan-swanctl`(`strongswan.service`)을 설치하고 부팅 시 자동 시작은 꺼 둔다. VIP를 가진 쪽(`MASTER`)에서만 `/usr/local/sbin/orbit-fw-notify.sh`가 서비스를 시작하고 `swanctl --load-all` 및 주 터널(`aws-tunnel-1-child`) 연결을 개시한다. `BACKUP`·`FAULT`·`STOP`이 되면 즉시 중지한다.
- 주 터널(`aws-tunnel-1`)만 붙이고 예비 터널(`aws-tunnel-2`)은 설정만 올려 두고 붙이지 않는다(`start_action = none`). 두 터널이 같은 대역(`10.10.0.0/16 === 10.20.0.0/16`, 정책 기반)으로 동시에 붙으면 커널의 받는 정책이 한 터널 주소에만 묶인다. 그러면 AWS가 다른 터널로 돌려보낸 응답이 `XfrmInTmplMismatch`로 버려진다. 2026-12-02 fw-1 강제 종료 절체 시험에서 fw-2가 두 터널을 동시에 붙여 RDS·S3가 약 17분 끊겼고, 예비 터널을 내려 복구했다.
- AWS가 주 터널을 점검하거나 주 터널이 계속 안 붙으면, VIP를 가진 fw에서 손으로 넘긴다: `sudo swanctl --terminate --ike aws-tunnel-1; sudo swanctl --initiate --child aws-tunnel-2-child`. 주 터널로 돌아갈 때는 반대로 한다. 두 터널이 다 붙어 있는지는 `sudo swanctl --list-sas | grep aws-tunnel`로 보고, 둘 다 있으면 하나를 내린다.
- 강의실 외부 포트로는 들어오는 연결을 받지 않으므로 `fw` 쪽에서 먼저 연결하며, astra NAT 뒤에서 NAT-T(`encap = yes`, UDP `4500`)로 동작한다.
- 설정 파일(`/etc/swanctl/conf.d/orbit-aws.conf`)과 사전 공유 키(`/etc/swanctl/conf.d/orbit-aws-secrets.conf`)는 모두 `root:root 0600`으로 배치하며, 비밀키 작업은 `no_log: true`로 플레이북 출력에서 숨긴다.
- 활성화 절차(`astra`):
  1. `aws/terraform` 출력값(`vpn_tunnel1_address`, `vpn_tunnel2_address`, `vpn_tunnel1_preshared_key`, `vpn_tunnel2_preshared_key`)을 `ansible/inventory/group_vars/all/vault.yml`(`ansible-vault`)의 `vault_aws_vpn_tunnel1_ip`, `vault_aws_vpn_tunnel2_ip`, `vault_aws_vpn_tunnel1_psk`, `vault_aws_vpn_tunnel2_psk`에 넣는다(터널 외부 공인 IP도 공개 저장소에 남기지 않기 위해 `vault.yml`에서 읽음).
  2. `ansible/inventory/group_vars/fw.yml`의 `fw_vpn_enabled`를 `true`로 바꾼 뒤 `fw.yml`을 실행한다.
- 터널 및 절체 확인:

```bash
ssh fw-1 'sudo swanctl --list-sas'                 # INSTALLED, 10.10.0.0/16 === 10.20.0.0/16 확인
ssh fw-1 'sudo ip xfrm policy'                     # IPsec 정책 적재 확인
# 절체 시험: fw-1의 keepalived를 멈추면 fw-2가 MASTER가 되며 strongSwan을 켜고 터널을 이어받음
ssh fw-1 'sudo systemctl stop keepalived'
ssh -t fw-2 'sudo swanctl --list-sas'            # aws-tunnel-1만 있어야 함
ssh -t fw-1 'sudo systemctl start keepalived'    # nopreempt라 VIP는 fw-2에 남음. 되돌리기는 위 이중화 절
```

## 적용

astra 개인 계정에서 실행한다. 한 대씩, 대기 쪽(fw-2)부터 적용한다.

```bash
cd ~/orbit-infrastructure/ansible
ansible-playbook playbooks/fw.yml -K --check --diff
ansible-playbook playbooks/fw.yml -K
```

- 규칙 파일은 `nft -c`, keepalived 설정은 `keepalived -t`로 검사한 뒤에만 바꾼다.
- keepalived 설정이 바뀌면 재시작한다. VIP를 가진 쪽을 재시작하면 VIP가 다른 쪽으로 넘어가고 돌아오지 않는다(`nopreempt`). VPN이 한 번 끊긴다.
- `nopreempt`를 처음 넣을 때: fw-2(대기)부터 적용하면 VIP가 움직이지 않는다. fw-1을 적용하면 VIP가 fw-2로 넘어가 남는다. fw-1로 돌리려면 위 이중화 절의 되돌리기를 한다.

## 확인

```bash
ssh fw-1 'ip -br addr show enp1s0; ip -br addr show enp2s0'   # VIP .254가 한쪽에만 (nopreempt라 fw-2일 수 있음)
ssh fw-1 'sudo nft list ruleset | head -20'
ssh fw-1 'sudo conntrackd -s | head'
```

## 규칙을 잘못 넣어 접속이 끊겼을 때

astra에서 VM 콘솔로 들어간다 (`orbit` 계정, sudo 비밀번호).

```bash
sudo virsh console fw-1
```

```bash
sudo nft flush ruleset
```

- 규칙이 모두 없어져 모든 통신이 허용된다. 원인을 고친 뒤 fw 플레이북을 다시 실행한다.
- 콘솔에서 나오기: `Ctrl` + `]`

## 기록

| 날짜 | 작업 | 결과 |
| --- | --- | --- |
| 2026-11-20 | fw 쌍 구성 | 재설계 전체 적용에서 fw-1, fw-2를 새로 만들고 노트북의 기본 경로를 관리 구역 게이트웨이(VIP)로 바꿈 |
