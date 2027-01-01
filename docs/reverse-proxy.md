# 리버스 프록시 (rp VM 쌍 3개)

서비스와 관제 화면의 입구다. astra 위 VM 쌍 3개가 nginx와 keepalived로 VIP를 나눠 든다. 같은 `reverse_proxy` role을 쓰고, 쌍마다 다른 값은 `ansible/inventory/group_vars/rp_core.yml`, `rp_ota.yml`, `rp_cdn.yml`에 둔다.

| 쌍 | VM | VIP | 하는 일 |
| --- | --- | --- | --- |
| `rp_core` | `rp-core-1` `10.10.20.1`, `rp-core-2` `.2` | `vip-rp-svc` `10.10.20.100`, `vip-rp-int` `10.10.20.101` | TLS를 끝내고 도메인을 보고 나눔 |
| `rp_ota` | `rp-ota-1` `10.10.20.3`, `rp-ota-2` `.4` | `vip-rp-ota` `10.10.20.102` | OTA-Main 클러스터로, 응답하지 않으면 OTA-Sub로 |
| `rp_cdn` | `rp-cdn-1` `10.10.20.5`, `rp-cdn-2` `.6` | `vip-rp-cdn` `10.10.20.103` | CDN-Main 클러스터로, 응답하지 않으면 CDN-Sub로 |

## 이름

| 도메인 | DNS (Cloudflare, DNS only) | 받는 VIP | 가는 곳 |
| --- | --- | --- | --- |
| `ota.orbit-labs.space` | `10.10.20.100` | `vip-rp-svc` | rp-ota `10.10.20.102:80` → OTA-Main `10.10.41.101:30080` (장애 시 OTA-Sub `10.10.42.101:30080`, 입구 전용 VIP) |
| `campaign.orbit-labs.space` | `10.10.20.100` | `vip-rp-svc` | GitHub 팀 로그인 뒤 rp-ota `10.10.20.102:80` → OTA-Main·Sub의 같은 입구. Ingress가 `/`는 캠페인 대시보드, `/api`는 orbit-server로 나눔 |
| `swagger.orbit-labs.space` | `10.10.20.100` | `vip-rp-svc` | GitHub 팀 로그인 뒤 rp-ota `10.10.20.102:80` → OTA-Main·Sub의 같은 입구. Ingress가 `/swagger-ui`·`/v3/api-docs`·`/api`를 orbit-server로 보냄. `/`는 rp-core가 `/swagger-ui/index.html`로 넘김 |
| `cdn.orbit-labs.space` | `10.10.20.100` | `vip-rp-svc` | rp-cdn `10.10.20.103:80` → CDN-Main `10.10.51.100:30080` (장애 시 CDN-Sub `10.10.52.100:30080`) |
| `wazuh.orbit-labs.space` | `10.10.20.101` | `vip-rp-int` | secure `https://10.10.30.3:443` (자체 서명, 확인 안 함) |
| `kibana.orbit-labs.space` | `10.10.20.101` | `vip-rp-int` | log `https://10.10.30.1:5601` (log의 efk CA로 확인, 이름 `log`) |
| `grafana.orbit-labs.space` | `10.10.20.101` | `vip-rp-int` | metric `http://10.10.30.2:3000` |
| `hubble.orbit-labs.space` | `10.10.20.101` | `vip-rp-int` | ota-main Hubble UI `http://10.10.41.100:31235` (클러스터 4개를 Cluster Mesh로 함께 봄) |

- `ota`, `cdn`, `campaign`, `swagger`는 지금 내부(io, Tailscale을 켠 팀원)에서만 쓴다. io는 바깥 VIP로만 들어오므로 rp와 Edge에는 모든 차량이 fw 주소 하나로 보인다. 바깥 공개(Cloudflare 프록시, Origin Rules)는 나중에 정한다.
- 서비스 도메인은 `vip-rp-svc`에서만, 관제 도메인은 `vip-rp-int`에서만 받는다. 바깥에서 들어온 443은 `vip-rp-svc`로만 오므로 관제 화면에 닿지 않는다.
- 관제 도메인은 출발지도 가린다(나머지는 403). `vip-rp-int`에 listen하는 사이트는 모두 `rproxy_vip_allow`의 기본값(Tailscale 접속, astra 바깥 주소 `10.10.10.200`으로 보임)만 받는다. `grafana`만 `allow`로 io `10.10.10.207`을 더 받는다. io의 실행 서버 보고서와 설치 점검이 Grafana로 Prometheus를 조회하기 때문이다(#266). fw가 io → `vip-rp-int` 443을 넘기므로, 로그인이 없는 Hubble UI 등 나머지는 여기서 막는다.
- VIP마다 모르는 이름은 연결을 끊는다 (`default_server`, 444). 다른 VIP의 이름도 여기에 걸린다.
- `http://`(80)는 rp-core에서 받지 않는다. rp-ota·rp-cdn의 80은 rp-core가 넘기는 요청만 받는다.

## 경로

```
인터넷 ─공유기─▶ astra 와이파이 443 ─DNAT─▶ fw 바깥 VIP 10.10.10.254 ─DNAT─▶ vip-rp-svc 10.10.20.100:443 ─▶ vip-rp-ota/cdn :80 ─▶ 클러스터 입구 VIP :30080 (Traefik)
팀원 ─Tailscale─▶ astra ─▶ fw ─▶ vip-rp-int 10.10.20.101:443 ─▶ log, metric, secure
팀원 ─▶ astra ─▶ fw ─▶ vip-rp-svc 10.10.20.100:443 (ota, cdn, campaign 내부 경로)
io 10.10.10.207 ─▶ fw 바깥 VIP 10.10.10.254:443 ─DNAT─▶ vip-rp-svc 10.10.20.100:443 (부하 시험, 실제 차량과 같은 경로)
io 10.10.10.207 ─▶ astra ─▶ fw ─▶ vip-rp-int 10.10.20.101:443 ─▶ metric (grafana만)
```

- Tailscale ACL(관리 콘솔)의 팀원 규칙은 `vip-rp-int` `10.10.20.101`과 `vip-rp-svc` `10.10.20.100`의 tcp 443을 연다. `.100`이 빠지면 팀원은 `campaign`에 연결이 멈춘다(관리자는 전체 허용이라 보이지 않음).
- astra의 443 DNAT은 gateway role([network.md](network.md)), fw의 DNAT과 구역 사이 허용은 fw role([fw.md](fw.md))이 맡는다.
- rp-core에서 관측 VM으로 가는 요청은 같은 L2의 직접 경로로 간다. log 5601, metric 3000은 rp-core 주소(`10.10.20.1`·`.2`)를 허용한다 (efk, lgtm role).
- nginx는 VIP에만 listen한다. 대기 쪽도 같은 VIP에 listen하도록 `net.ipv4.ip_nonlocal_bind=1`을 둔다.
- 방화벽 체인 `ORBIT-PROXY`가 `lo`, `enp1s0` 밖에서 오는 포트(rp-core 443, rp-ota·rp-cdn 80)를 버린다.

## 동시 연결 수

패키지 nginx.conf의 `worker_connections`(기본 768)와 `worker_rlimit_nofile`을 role이 바꾼다. 값은 `roles/reverse_proxy/defaults/main.yml`의 `rproxy_worker_*`이고 세 쌍이 같다.

| 항목 | 값 | 이유 |
| --- | --- | --- |
| `worker_connections` | `8192` | 프록시는 요청 하나에 클라이언트·upstream 연결 2개를 쓴다. 768이면 worker 하나가 동시 다운로드 약 380개에서 막힌다(worker 수는 vCPU 수와 같다. rp-cdn은 2개). 차량 2,500대가 동시에 받으면 5,000개가 넘는다 |
| `worker_rlimit_nofile` | `16384` | 연결마다 파일 하나를 연다. 기본 상한(1024)보다 크게, 연결 수의 2배로 둔다 |

- events 블록은 `conf.d`(http 블록 안)에서 바꿀 수 없어 nginx.conf의 그 줄만 바꾼다. 바꾸면 nginx를 reload한다(받던 연결은 끊지 않는다).
- 모자라면 nginx 오류 로그에 `worker_connections are not enough`가 남는다.

## VIP (keepalived)

- 쌍의 `-1`이 우선순위 150, `-2`가 100이다. 평소 `-1`이 VIP를 들고, `-1`이 다시 뜨면 VIP를 되찾는다.
- `-1`의 nginx가 멈추거나(2초 간격 확인, 두 번 실패) VM이 멈추면 `-2`가 VIP를 넘겨받는다.
- 같은 L2에 VRRP가 여럿(fw, rp 쌍 3개)이라 짝에게만 보내고(`unicast_peer`), `virtual_router_id`를 쌍마다 다르게 둔다: rp_core 100, rp_ota 102, rp_cdn 103 (VIP 끝자리). fw는 254, 클러스터 입구는 41·42·51·52.
- rp-core의 두 VIP는 한 묶음으로 함께 넘어간다.
- nginx와 keepalived는 비정상 종료(`kill -9`, 오류 종료)면 systemd가 2초 뒤 다시 띄운다(`/etc/systemd/system/<서비스>.service.d/10-orbit-restart.conf`, `Restart=on-failure`, `RestartSec=2`). 사람이 `systemctl stop`으로 멈춘 것은 다시 띄우지 않는다.
  - nginx가 다시 뜨는 시간(약 2초)이 판정 시간(4초)보다 짧으면 VIP가 넘어가지 않는다. 장애 시험에서 "nginx 종료"로 전환을 보려면 `systemctl stop nginx`를 쓴다.
  - `-1`의 keepalived가 다시 뜨면 우선순위가 높아 VIP를 되찾으므로 VIP가 한 번 더 움직일 수 있다.
  - 대기 쪽 keepalived가 죽은 채로 남으면 전환 자체가 되지 않으므로 keepalived도 다시 띄운다.

## 수신 패킷 분산 (rp_core, rp_cdn)

2026-12-14 부하 시험에서 rp-core-1의 cpu0이 87%였다(VM NIC 수신 큐가 1개라 패킷 처리가 CPU0에 몰림). rp-core · rp-cdn은 `enp1s0`의 RPS를 `3`(CPU0~1)으로 켜고 수신 대기열을 5000으로 둔다(`group_vars/rp_core.yml` · `rp_cdn.yml`의 `net_rps_*`). 두 쌍 모두 2 vCPU 이상이다. 1 vCPU면 나눌 코어가 없어 base role이 멈춘다. rp-ota(1 vCPU)는 켜지 않는다. 동작과 확인 명령은 [k3s 문서 수신 패킷 분산](k3s.md#수신-패킷-분산)과 같다.

## Main·Sub 전환 (rp_ota, rp_cdn)

nginx upstream의 `backup`이다. Main에 3초 안에 연결되지 않거나, 응답 시간을 넘기거나, 502·504를 받으면 그 요청을 Sub로 다시 보낸다. 10초 안에 이런 실패가 3번 쌓이면 Main을 10초 동안 빼 두고 모든 요청을 Sub로 보낸다. 10초가 지나면 다시 Main으로 보낸다.

| 값 | nginx | 이유 |
| --- | --- | --- |
| 503은 넘기지 않음(ota) | `proxy_next_upstream error timeout http_502 http_504` | 503은 앱(orbit-server)이 DB 커넥션을 받지 못해 돌려준 과부하 응답일 수 있다. 이걸 Main 장애로 세면 Main을 빼고 Sub로 몰아 같은 DB에 부하만 늘린다. Traefik도 준비된 Pod가 없으면 503을 주지만 둘을 구분할 수 없어서, Pod가 0개인 경우는 클러스터가 입구 VIP를 내려놓아 연결 실패로 넘긴다 ([k3s 문서](k3s.md#입구-vip-ota)) |
| 503도 넘김(cdn) | 사이트 옵션 `next_upstream_503: true` → `http_503` 추가 | 펌웨어 다운로드는 GET이라 Sub에서 다시 받아도 안전하다. 2026-12-14 부하 시험에서 Edge 파드가 다시 뜨는 동안(20:02~20:07) Main이 다운로드를 처리하지 못했는데 Sub로 넘기지 않았다. 503도 실패 횟수로 세므로 10초에 3번을 넘으면 Main 전체가 10초 빠지고 모든 다운로드가 Sub로 간다. CDN Sub에 Edge가 배포된 뒤에 적용한다(없으면 Sub가 404를 줌) |
| `max_fails=3` | `rproxy_max_fails` | 1이면 부하 중 시간 초과 한 번에 10초 동안 모든 요청이 Sub로 간다. 진짜 장애면 초당 수십 건이 실패하므로 3번은 바로 찬다 |
| `fail_timeout=10s` | `rproxy_fail_timeout` | 실패를 세는 구간이자 Main을 빼 두는 시간 |

- POST 같은 비멱등 요청은 Main에 이미 보낸 뒤 실패하면 Sub로 다시 보내지 않는다(nginx 기본). 연결 자체가 안 된 경우만 다시 보낸다.
- Main·Sub가 실제로 받은 요청 수는 Grafana `3. [Infra] 네트워크 현황`의 `OTA 클러스터별 받은 요청`·`CDN 클러스터별 받은 요청` 패널로 본다. 평소에는 Sub가 0이다.

## 펌웨어 업로드와 대시보드 스트림 (ota)

orbit-server는 관리자 펌웨어 등록에서 최대 1GB 파일을 받고(요청 상한 1025MB), 대시보드 차량 상태는 SSE(`/api/v1/dashboard/vehicles/stream`)로 1초마다 보낸다. 요청이 rp-core와 rp-ota를 모두 지나므로 두 쌍의 `ota` 사이트에 같은 값을 둔다. 값은 `roles/reverse_proxy/defaults/main.yml`의 `rproxy_ota_*`이다.

| 사이트 항목 | nginx | 값 | 이유 |
| --- | --- | --- | --- |
| `body_max` | `client_max_body_size` | `1025m` | 기본 1MB를 넘는 업로드가 413으로 막힘. 서버 요청 상한과 같게 |
| `stream: true` | `proxy_request_buffering off`, `proxy_buffering off` | | 업로드를 rp 디스크에 쌓지 않고 받는 대로 넘김. SSE 이벤트를 모으지 않고 바로 보냄 |
| `read_timeout` | `proxy_read_timeout` | `600s` | 서버는 업로드를 다 받은 뒤 S3에 올리고 응답함. 그동안 끊기지 않게 |

- `ota` 응답은 모두 작은 JSON과 SSE라 사이트 전체의 응답 버퍼링을 끈다. 펌웨어 내려받기는 `cdn`으로 간다.
- SSE는 서버가 15초마다 keep-alive를 보내므로 `read_timeout`과 상관없이 이어진다.
- 업로드 본문을 받는 대로 넘기므로, 업로드 도중 Main이 끊기면 그 요청은 Sub로 다시 보내지 않고 실패한다. 다시 올리면 된다.
- 클러스터 입구 Traefik도 요청 읽기 상한(`k3s_ingress_read_timeout`, `600s`)을 같게 둔다 ([k3s 문서](k3s.md)). 1GB를 10분 안에 올리려면 약 14Mbps 이상이 필요하다.

## 펌웨어 내려받기 (cdn)

nginx는 차량이 받는 속도보다 뒤쪽(Edge)이 주는 속도가 빠르면 메모리 버퍼를 넘는 응답을 임시 파일(`/var/lib/nginx/proxy`, 기본 최대 1GB)에 쌓는다. 2026-12-14 부하 시험에서 rp-core-1 · rp-cdn-1의 디스크 쓰기가 117MB/s · 84MB/s까지 올랐고 rp-core-1의 루트 디스크가 100%까지 찼다. 펌웨어는 Edge가 이미 캐시하므로 rp-core · rp-cdn의 `cdn` 사이트는 임시 파일을 쓰지 않는다.

| 사이트 항목 | nginx | 값 | 이유 |
| --- | --- | --- | --- |
| `temp_file: false` | `proxy_max_temp_file_size 0` | | 응답을 디스크에 쌓지 않음. 메모리 버퍼(기본값)는 그대로 쓰고, 버퍼가 차면 차량이 받는 속도에 맞춰 뒤쪽에서 읽음 |

- 뒤쪽(Edge) 연결이 차량 다운로드가 끝날 때까지 열려 있게 된다. 적용 뒤 Edge 연결 수를 같이 본다.
- 적용 확인: 부하 중 `sudo du -sh /var/lib/nginx/proxy`가 늘지 않고 루트 디스크 사용률이 그대로다.

## GitHub 팀 로그인 (campaign, swagger)

`campaign`과 `swagger`는 rp-core에서 GitHub 로그인을 먼저 받는다. ORBIT-CLOUD-LABS의 `orbit` 팀(Vault GitHub 로그인과 같은 팀, `hvault_github_team`)만 통과한다. 로그인은 사이트에 `auth: true`를 둔 이름에만 걸고, 차량이 쓰는 `ota`는 그대로 둔다.

| 항목 | 값 |
| --- | --- |
| 프로그램 | oauth2-proxy `v7.15.6` (GitHub 릴리스, sha256 파일로 확인 뒤 설치). rp-core 두 대 각자 `127.0.0.1:4180` |
| nginx | `location /`에서 `auth_request /oauth2/auth`로 묻고, 로그인하지 않았으면 `/oauth2/start`로 GitHub 로그인에 보냄. 로그인 뒤 처음 열던 주소로 돌아감 |
| 콜백 | `redirect_url`을 적지 않아 로그인을 시작한 이름의 `/oauth2/callback`으로 돌아온다. 쿠키도 그 이름에 붙어 이름마다 한 번씩 로그인한다 |
| 쿠키 | `_orbit_oauth2`, 7일(`rproxy_oauth2_cookie_expire`). 두 대가 같은 cookie secret을 써서 VIP가 넘어가도 로그인이 이어짐 |
| 비밀값 | Vault `secret/orbit/infra/oauth2-proxy`의 `client_id`, `client_secret`, `cookie_secret`. role이 Vault 호스트(`hvault_host`)에서 읽어 rp-core의 `/etc/oauth2-proxy/oauth2-proxy.env`(root:oauth2-proxy `0640`)에 둠 |
| GitHub OAuth App | `ORBIT Team Login`, ORBIT-CLOUD-LABS 조직 소유. Homepage `https://campaign.orbit-labs.space`, Redirect URI `https://campaign.orbit-labs.space/oauth2/callback`, `https://swagger.orbit-labs.space/oauth2/callback` (wildcard 끔) |
| 설정 위치 | `roles/reverse_proxy/defaults/main.yml`의 `rproxy_oauth2_*`, 사이트의 `auth: true` (`group_vars/rp_core.yml`) |

처음 한 번 (플레이북 적용 전):

1. GitHub 조직 ORBIT-CLOUD-LABS → Settings → Developer settings → OAuth Apps → New OAuth App. 위 표의 Homepage와 callback URL을 넣고 만든 뒤 Generate a new client secret.
2. Vault에 넣는다 (Vault CLI가 있는 곳. 값은 화면과 history에 남기지 않음, cookie secret은 새로 만듦). `read` 줄은 한 줄씩 따로 붙여 넣고 값을 입력한다. 블록을 통째로 붙여 넣으면 `read`가 다음 줄을 값으로 받아 빈 값이 들어간다:

   ```bash
   export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
   read -rp 'client_id: ' CID
   ```

   ```bash
   read -rsp 'client_secret: ' CSEC; echo
   ```

   ```bash
   [ -n "$CID" ] && [ -n "$CSEC" ] && printf '{"client_id":"%s","client_secret":"%s","cookie_secret":"%s"}' "$CID" "$CSEC" "$(openssl rand -base64 32 | tr -- '+/' '-_')" \
     | vault kv put -mount=secret orbit/infra/oauth2-proxy -
   unset CID CSEC
   vault kv get -mount=secret -format=json orbit/infra/oauth2-proxy | jq '.data.data | map_values(length)'   # 세 키 모두 0보다 큼
   ```

3. Cloudflare에 `campaign.orbit-labs.space`, `swagger.orbit-labs.space`를 `10.10.20.100`으로 등록한다 (DNS only). 와일드카드 인증서라 다시 받지 않는다.

- client secret을 바꿀 때: GitHub에서 새 secret을 만들고 위 2번을 다시 넣은 뒤 플레이북을 적용한다. 그다음 GitHub에서 옛 secret을 지운다. cookie secret도 새로 만들어지므로 모두 다시 로그인한다.
- 다른 이름에 로그인을 걸 때: 그 사이트에 `auth: true`를 더하고, 같은 OAuth App에 그 이름의 Redirect URI(`https://<이름>.orbit-labs.space/oauth2/callback`, 최대 10개)를 더한다. Cloudflare에 그 이름을 등록한다.
- 로그인한 뒤 `orbit` 팀이 아니면 oauth2-proxy가 403 화면을 보낸다. 팀에서 빠진 사람은 쿠키가 끝날 때(최대 7일)까지 들어올 수 있다. 바로 막으려면 cookie secret을 바꿔 적용한다.

## 플레이북

astra 개인 계정으로 실행한다 ([개인 계정 문서](personal-accounts.md#ansible-실행)).

```bash
cd ~/orbit-infrastructure/ansible
../scripts/orbit-ssh-cert.sh                      # Vault 토큰 (8시간)
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)    # Cloudflare 토큰, oauth2-proxy 비밀값을 Vault에서 읽음 (rp_core)
ansible-playbook playbooks/reverse-proxy.yml -K --check --diff   # 미리보기
ansible-playbook playbooks/reverse-proxy.yml -K --diff           # 적용. 다시 실행하면 changed=0
unset VAULT_TOKEN
```

관제 사이트를 추가할 때는 `group_vars/rp_core.yml`의 `rproxy_sites`에 한 항목을 더하고(`name`은 앞부분만, `listen: 10.10.20.101`. 출발지 제한은 `rproxy_vip_allow`에서 VIP 단위로 걸리므로 따로 적지 않음), Cloudflare에 `<앞부분>.orbit-labs.space`를 `10.10.20.101`로 등록한다. 와일드카드 인증서라 다시 받지 않는다.

## 인증서

| 항목 | 값 |
| --- | --- |
| 이름 | `*.orbit-labs.space` (certbot 인증서 이름 `orbit-labs.space`) |
| 발급 | Let's Encrypt, DNS-01. rp-core-1, rp-core-2가 각자 발급하고 각자 갱신한다. certbot Cloudflare 플러그인이 `_acme-challenge` TXT 레코드를 만들고 지움. 서버를 밖에 열지 않음 |
| 파일 | rp-core 각자 `/etc/letsencrypt/live/orbit-labs.space/fullchain.pem`, `privkey.pem` |
| 갱신 | 패키지의 `certbot.timer`(하루 두 번, 만료 30일 전부터). 갱신되면 `/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh`가 nginx reload |
| Cloudflare 토큰 | API Token `orbit-astra-certbot-dns`, 권한 Zone → DNS → Edit, 대상 zone `orbit-labs.space` 하나, 만료 2027-11-10. Vault `secret/orbit/infra/cloudflare`의 `dns_api_token`. role이 Vault 호스트(`hvault_host`)에서 읽어 rp-core의 `/etc/letsencrypt/cloudflare.ini`(root `0600`)에 둠 |
| 되돌리기 | `rproxy_tls_mode: selfsigned`로 바꿔 적용하면 자체 서명 인증서(`/etc/nginx/tls`)로 돌아감 |

토큰 넣기와 바꾸기 (Vault CLI가 있는 곳. 토큰은 화면과 history에 남기지 않음, [vault.md](vault.md)):

```bash
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
read -rs CF && printf '%s' "$CF" | vault kv put -mount=secret orbit/infra/cloudflare dns_api_token=- ; unset CF
```

- 토큰이 만료되면 인증서 갱신이 실패하고, 마지막 인증서가 끝나는 날(최대 90일 뒤) 경고가 다시 뜬다. 만료일(2027-11-10) 전에 아래 방법으로 바꾼다.
- 바꿀 때: Cloudflare에서 새 토큰을 만들고 위 명령으로 넣은 뒤 플레이북을 적용한다(두 rp-core의 자격 증명 파일이 바뀜). 그다음 Cloudflare에서 옛 토큰을 지운다.
- 새었을 때: Cloudflare에서 그 토큰을 바로 지우고(Roll 또는 Delete), 새 토큰으로 위와 같이 바꾼다. 인증서 자체는 다시 받을 필요가 없다.

확인 (rp-core 각자):

```bash
sudo certbot certificates                 # 이름, 도메인, 만료일
sudo certbot renew --dry-run              # 갱신 시험 (실제로 바꾸지 않음)
systemctl list-timers certbot.timer       # 다음 갱신 시도 시각
```

## 확인

```bash
ip -br addr show enp1s0                   # rp VM: VIP를 든 쪽에 VIP가 보임
sudo ss -lntp | grep nginx                # rp VM: VIP의 443 또는 80
sudo iptables -S ORBIT-PROXY
journalctl -u keepalived -n 20 --no-pager # MASTER, BACKUP 전환 기록
curl -sI https://kibana.orbit-labs.space/ | head -1   # 팀원 Mac (Tailscale): HTTP/1.1 302
systemctl status oauth2-proxy --no-pager   # rp-core: active (running)
curl -sI https://campaign.orbit-labs.space/ | grep -iE '^HTTP|^location'   # 팀원 Mac: 302, location이 github.com/login/oauth/authorize
curl -sI https://swagger.orbit-labs.space/swagger-ui/index.html | grep -iE '^HTTP|^location'   # 팀원 Mac: 302, location의 redirect_uri가 swagger.orbit-labs.space
```

브라우저로 `https://campaign.orbit-labs.space`를 열면 GitHub 로그인(처음이면 앱 허용)을 거쳐 대시보드가 뜬다. `https://swagger.orbit-labs.space`는 `/swagger-ui/index.html`로 넘어가 로그인 뒤 API 문서가 뜬다. `orbit` 팀이 아닌 계정은 403이다.

`ota` 업로드 상한 (팀원 Mac, Tailscale). 2MB 본문이 rp에서 413으로 막히지 않고 클러스터까지 가는지 본다. 413이 아니면 통과다 (서버가 떠 있으면 인증 실패 `401`, 서버가 뜨기 전이면 Traefik의 `404`·`503`):

```bash
head -c 2097152 /dev/zero | curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/octet-stream' --data-binary @- https://ota.orbit-labs.space/api/v1/admin/artifacts
```

## 기록

| 날짜 | 작업 | 결과 |
| --- | --- | --- |
| 2026-11-10 | astra nginx 적용 | 미리보기 → 적용 → 재실행 `changed=0`. nginx `10.0.0.201:443`, `ORBIT-PROXY` 적용·저장 |
| 2026-11-10 | 접속 확인 | `wazuh-ui`·`kibana` 302, `grafana` 502(Grafana 설치 전), 모르는 이름 연결 끊김. Kibana `server.publicBaseUrl` 서비스 이름으로 변경 |
| 2026-11-10 | Cloudflare 토큰 | `orbit-astra-certbot-dns` 발급(만료 2027-11-10), Vault 저장 |
| 2026-11-10 | Let's Encrypt 적용 | staging 발급 확인 뒤 정식 발급(`*.orbit-labs.space`, 만료 2027-02-08), 재실행 `changed=0`, staging 인증서 삭제, `renew --dry-run` 성공 |
| 2026-11-20 | rp VM 쌍으로 이전 | 재설계 전체 적용에서 astra nginx가 하던 일을 rp-core, rp-ota, rp-cdn 쌍으로 옮김. 인증서는 rp-core 두 대가 각자 발급 |
