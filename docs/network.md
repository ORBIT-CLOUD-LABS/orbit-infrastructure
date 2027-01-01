# 물리 호스트 네트워크 (network, gateway role)

물리 호스트 6대(astra, sol, mercury, vesper, terra, luna)의 주소, 브리지, 경로와 astra의 NAT를 다룬다. 구역 사이 통신을 맡는 방화벽 쌍은 [fw.md](fw.md)에 둔다.

- 플레이북: `ansible/playbooks/network.yml` (role `network`, astra는 `gateway`도)
- 값: `ansible/inventory/hosts.yml`, `ansible/inventory/group_vars/all/main.yml`, `ansible/inventory/group_vars/vm_hosts.yml`

## 주소

온프레미스 전체는 `10.10.0.0/16`이고 구역 하나가 `10.10.<구역>.0/24`다. 모든 구역이 스위치 하나(같은 L2)에 있다.

| 구역 | 대역 | 물리 호스트가 가진 주소 |
| --- | --- | --- |
| 관리 | `10.10.0.0/24` | astra `.200`, sol `.201`, mercury `.202`, vesper `.203`, terra `.204`, luna `.205` (브리지 `br0`) |
| 바깥 | `10.10.10.0/24` | astra `.200` (브리지 `br-outer`), io `.207` (유선 `enp0s31f6`, `io_ip`) |
| 관측 | `10.10.30.0/24` | 없음. 직접 경로만 둠 |

끝자리 규칙: VM `.1`부터, VIP `.100`부터, 물리 호스트 `.200`~`.206`, 방화벽 `.252`·`.253`, 구역 게이트웨이(방화벽 VIP) `.254`.

와이파이 주소는 강의실 예약대로 astra `.200`, sol `.201`, mercury `.202`, vesper `.203`, terra `.204`, luna `.205`다.

## 호스트별 구성

| 항목 | astra | 노트북 5대 |
| --- | --- | --- |
| `br0` | 유선 포트를 넣은 브리지. 관리 구역 주소 | 같음 |
| `br-outer` | 바깥 구역 브리지. fw 쌍의 바깥 NIC와 io가 붙음 | 없음 |
| 관측 구역 경로 | `10.10.30.0/24`를 `br0`로 직접, 출발지는 관리 구역 주소 | 같음 |
| 다른 구역 경로 | `10.10.0.0/16`을 방화벽 바깥 VIP `10.10.10.254`로 | 기본 경로를 따름 |
| 기본 경로 | 와이파이 | `net_role: wifi`면 와이파이, `net_role: fw`면 관리 구역 게이트웨이 `10.10.0.254`(와이파이는 예비) |

- VM은 호스트의 `br0`에 붙어 자기 구역 주소를 쓴다. 호스트는 그 구역 주소를 갖지 않는다.
- 관측 구역으로 가는 수집은 방화벽을 거치지 않는다. 부하 시험이나 방화벽 장애 때도 수집이 끊기지 않게 하려는 것이다.
- astra는 구역 VM에게 바깥 구역 주소 `10.10.10.200`으로 보인다(관리·관측 구역 제외).
- io는 Ansible이 관리하지 않는다. 경로와 DNS는 [io](#io-ansible-밖)에 둔다.

## astra NAT (gateway role)

iptables 규칙이다. Docker가 있으면 `DOCKER-USER`, 없으면 `FORWARD` 체인에 넣고 `netfilter-persistent`로 저장한다.

| 규칙 | 내용 |
| --- | --- |
| NAT | `10.10.0.0/16`에서 와이파이로 나가는 패킷의 출발지를 astra 와이파이 주소로 |
| 통과 허용 | `br0`, `br-outer`에서 와이파이로 나가는 `10.10.0.0/16`, 그 응답 |
| 브리지 안 | `br0` 안, `br-outer` 안 통신 (Docker의 `br_netfilter` 때문에 필요) |
| 443 DNAT | 와이파이로 들어온 TCP 443의 목적지를 방화벽 바깥 VIP `10.10.10.254`로. 출발지는 바꾸지 않음 ([reverse-proxy.md](reverse-proxy.md)) |
| 443 통과 허용 | 와이파이에서 `br-outer`의 `10.10.10.254`로 가는 TCP 443 |

구역 VM의 인터넷 통신은 방화벽 쌍이 바깥 VIP로 SNAT한 뒤 `br-outer`로 들어와 astra NAT를 거친다.

## 적용

`vault.yml`(와이파이 비밀번호)이 필요해서 astra의 `orbit` 계정으로, `tmux` 안에서 실행한다. 한 번에 한 대만 적용한다.

```bash
cd ~/orbit-infrastructure/ansible
ansible-playbook playbooks/network.yml -K --ask-vault-pass --private-key ~/.ssh/orbit_ansible --check --diff --limit <호스트>
ansible-playbook playbooks/network.yml -K --ask-vault-pass --private-key ~/.ssh/orbit_ansible --limit <호스트>
```

- 적용하면 이전 netplan을 `/root/netplan-backup/prev`에 두고, 확인 ping(`net_checks`)이 5분 안에 끝나지 않으면 `orbit-net-revert.sh`가 이전 설정으로 되돌린다.
- 확인 대상(`net_checks`): astra는 다른 호스트 한 대와 인터넷, 노트북은 astra와 인터넷(`net_role: wifi`) 또는 게이트웨이(`net_role: fw`).
- 호스트를 새로 넣을 때는 `hosts.yml`에 `lan_mac`, `wifi_mac`을 적는다. role이 MAC으로 장치 이름을 찾는다.

## io (Ansible 밖)

io(부하 발생기, 바깥 구역 `10.10.10.207`)는 Ansible이 관리하지 않는다. 아래 설정은 io에 손으로 두고, 바꾸면 이 절을 고친다.

io가 방화벽 쌍을 거치는 것은 차량이 보내는 통신(바깥 VIP `10.10.10.254`로 들어오는 서비스 요청, [reverse-proxy.md](reverse-proxy.md))과 다른 구역으로 가는 내부망 통신이다(관리·관측 구역 예외는 아래 경로 표). 인터넷(Discord, Anthropic API, ghcr.io, DNS)은 방화벽을 거치지 않고 astra 바깥 다리 `10.10.10.200`으로 바로 보낸다. astra NAT가 `br-outer`의 `10.10.0.0/16`을 와이파이로 내보내므로 astra·방화벽 규칙은 따로 두지 않는다.

### 경로

| 목적지 | 다음 홉 | 이유 |
| --- | --- | --- |
| 기본 경로 | astra `10.10.10.200` (유선 `enp0s31f6`, metric 100) | 인터넷. USB 와이파이 어댑터가 절전에서 못 깨어나 11시간 끊긴 일(2026-12-18, #274) 뒤로 유선으로 바꿈 |
| 기본 경로 (예비) | 와이파이 `<와이파이 연결 이름>` (NetworkManager, metric 600) | 유선 링크가 끊겼을 때만. astra가 꺼지거나 astra 와이파이가 끊겨도 유선 링크가 살아 있으면 넘어가지 않으므로 손으로 내린다(`sudo ip route del default via 10.10.10.200`, 재부팅·`netplan apply`로 돌아옴) |
| `10.10.0.0/16` | astra `10.10.10.200` | 내부망. astra가 방화벽 바깥 VIP로 넘김. 단 관리 `10.10.0.0/24`, 관측 `10.10.30.0/24`는 astra가 `br0`로 직접 보내 방화벽을 건너뛰므로, 응답이 방화벽으로 돌아오는 VM은 아래처럼 `/32`로 방화벽에 바로 보낸다 |
| metric `10.10.30.2/32`, log `10.10.30.1/32`, Vault `10.10.0.1/32` | 방화벽 바깥 VIP `10.10.10.254` | 이 VM들은 io로 가는 응답을 방화벽으로 보내므로(metric·log는 `/32` 경로, Vault는 기본 경로), io가 astra로 바로 보내면 방화벽이 처음 보는 응답을 버림 ([lgtm.md](lgtm.md#수집-대상), [query-access.md](query-access.md#경로-io--elasticsearch), [vault.md](vault.md#부하-시험-실행-서버-approle)) |

### 이름 풀이

- DNS는 유선에 `8.8.8.8`, `1.1.1.1`(물리 호스트의 `dns`와 같음)을 둔다. 와이파이 연결은 DHCP DNS를 받지 않고 같은 서버를 직접 둔다(`ipv4.ignore-auto-dns yes`, `ipv4.dns "8.8.8.8 1.1.1.1"`). 유선 링크가 내려가면 그 링크의 DNS도 빠지므로, 예비 경로로 넘어갔을 때 이름 풀이가 되려면 와이파이에도 있어야 한다.
- `grafana.orbit-labs.space`는 `/etc/hosts`에 `10.10.20.101`로 고정한다. rp-core는 io를 `vip-rp-int`로만 받으므로([reverse-proxy.md](reverse-proxy.md#이름)) 공용 DNS 답으로는 닿지 않는다.

### 파일

| 파일 | 내용 |
| --- | --- |
| `/etc/netplan/60-io-internal-route.yaml` | `enp0s31f6`의 위 경로 표(기본 경로 포함)와 `nameservers` |
| NetworkManager `<와이파이 연결 이름>` (`nmcli connection show`로 확인) | `ipv4.route-metric 600`, `ipv4.ignore-auto-dns yes`, `ipv4.dns "8.8.8.8 1.1.1.1"`, `802-11-wireless.powersave 2` |
| `/etc/modprobe.d/rtw88-no-lps.conf` | `options rtw88_core disable_lps_deep=y`. 예비 와이파이가 절전에서 안 깨어나는 것을 막음 |
| `/etc/hosts` | `10.10.20.101 grafana.orbit-labs.space` |

`60-io-internal-route.yaml`의 `enp0s31f6`에 더하는 부분(이미 있는 `routes` 목록에 기본 경로 한 줄, `nameservers`는 새 키):

```yaml
      routes:
        # (기존 10.10.0.0/16, /32 경로들은 그대로)
        - to: default
          via: 10.10.10.200
          metric: 100
      nameservers:
        addresses: [8.8.8.8, 1.1.1.1]
```

### 적용

Tailscale로 io에 붙어 있으면 기본 경로가 바뀔 때 접속이 끊길 수 있다. astra에서 유선으로 접속한다(`ssh <계정>@10.10.10.207`, `br-outer` 안이라 와이파이·방화벽과 상관없음). `netplan try`는 확인하지 못하면 120초 뒤 되돌아간다. 시험 컨테이너의 veth가 많으면(2026-12-21에 2,000개) 확인 문구가 뜨기까지 몇 분 걸리므로, 문구가 뜰 때까지 기다린다. 적용은 시험이 돌지 않을 때 한다.

```bash
sudo cp -a /etc/netplan/60-io-internal-route.yaml /root/60-io-internal-route.yaml.bak-$(date +%Y%m%d)
sudo netplan generate            # 아무것도 안 나오면 정상
sudo netplan get ethernets.enp0s31f6   # 주소(50-cloud-init.yaml), nameservers, 경로 5개가 합쳐져 보여야 함
sudo netplan try                 # 다른 창에서 아래 확인 후 Enter. 못 하면 120초 뒤 되돌아감
sudo nmcli connection modify "<와이파이 연결 이름>" ipv4.route-metric 600 ipv4.ignore-auto-dns yes \
  ipv4.dns "8.8.8.8 1.1.1.1" 802-11-wireless.powersave 2
sudo nmcli connection up "<와이파이 연결 이름>"
echo 'options rtw88_core disable_lps_deep=y' | sudo tee /etc/modprobe.d/rtw88-no-lps.conf
grep -q 'grafana.orbit-labs.space' /etc/hosts || echo '10.10.20.101 grafana.orbit-labs.space' | sudo tee -a /etc/hosts
```

`rtw88-no-lps.conf`는 모듈을 다시 올릴 때 적용되므로 io를 재부팅한 뒤 `cat /sys/module/rtw88_core/parameters/disable_lps_deep`이 `Y`인지 본다.

### 확인

```bash
ip route show default            # enp0s31f6 via 10.10.10.200 metric 100 이 먼저, 와이파이는 metric 600
tracepath -n -m 2 1.1.1.1        # 첫 홉 10.10.10.200 (방화벽 10.10.10.254를 거치지 않음)
resolvectl status                # enp0s31f6에 8.8.8.8 1.1.1.1. tailscale0이 ~. 를 가지면 아래 참고
curl -s -o /dev/null -w '%{http_code}\n' http://10.10.30.2:9093/-/healthy   # 200. fw는 io → metric에 ping을 허용하지 않으므로 9093으로 봄
sudo nmcli radio wifi off        # 와이파이가 이미 disconnected면 생략
curl -sI https://discord.com https://api.anthropic.com https://ghcr.io | grep -i '^HTTP'   # 200, 404, 405 (모두 닿은 것)
getent hosts grafana.orbit-labs.space   # 10.10.20.101
sudo nmcli radio wifi on
```

- 와이파이를 끌 수 없으면 `curl --interface enp0s31f6`으로 유선만 쓰게 해서 확인한다.

- Tailscale이 DNS를 받으면(`tailscale0`에 `~.`) 모든 이름 풀이가 `100.100.100.100`으로 간다. 와이파이를 끈 채 이름이 풀리지 않으면 `sudo tailscale set --accept-dns=false`로 끄고 다시 확인한다.

## 기록

| 날짜 | 작업 | 결과 |
| --- | --- | --- |
| 2026-11-20 | 재설계 주소 적용 | 재설계 전체 적용(#60까지 10단계)에서 물리 호스트 6대의 주소와 경로를 새 대역으로 바꿈 |
| 2026-12-18 | io 와이파이 두 번째 끊김 | 03:41 `ssid-not-found`로 끊긴 뒤 NetworkManager가 다시 붙지 않아 기본 경로·DNS가 사라짐(01:44 펌웨어 절전 장애와 다른 원인). 손으로 `ip route add default via 10.10.10.200`, `resolvectl dns enp0s31f6 8.8.8.8 1.1.1.1`을 넣어 복구 |
| 2026-12-21 | io 기본 경로를 astra 유선으로 (#274) | netplan `60-io-internal-route.yaml`에 기본 경로·DNS 추가, `<와이파이 연결 이름>`를 metric 600·DNS 직접 지정으로. `netplan try` 확정(veth 2,000개라 확인 문구까지 몇 분). 와이파이 `disconnected` 상태에서 기본 경로 `via 10.10.10.200 proto static metric 100`, `tracepath` 첫 홉 `10.10.10.200`, DNS `8.8.8.8 1.1.1.1`, discord·anthropic·ghcr 200·404·405, grafana `10.10.20.101`, metric 9093 200 |
