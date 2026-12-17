# 인프라 장애 주입 접근

[io 인프라 장애 스크립트용 계정·키·sudoers #258](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/258)

io의 부하 시험 앱은 astra에서 장애 스크립트(orbit-loadtest [`infra-fault/orbit-fault.sh`](https://github.com/ORBIT-CLOUD-LABS/orbit-loadtest/blob/develop/infra-fault/README.md))를 불러 VM 종료·NIC 끊기·서비스 멈춤·파드 삭제·Deployment 0개 장애를 넣고 되돌린다.
io는 방화벽 바깥에 있어 astra가 대신 실행한다. 이 문서는 그 스크립트가 쓰는 계정·키·권한(`fault_injection` role)을 다룬다.
이름·경로는 orbit-loadtest `docs/io-setup.md` "인프라 장애 키 (astra)"와 같다. io 설치 스크립트가 이 이름으로 준비 여부를 점검하므로 바꾸지 않는다.

## 구성

| 위치 | 계정 `orbit-fault` | 받는 키 | 권한 |
| --- | --- | --- | --- |
| astra | 시스템 계정, 홈 `/var/lib/orbit-fault`(장애 상태), `libvirt` 그룹 | io 키 (`restrict,from="<io>",command="/usr/local/sbin/orbit-fault.sh <io\|runserver>"`) | 스크립트만 실행. fw·rp VM을 `qemu:///system`으로 |
| sol·mercury·vesper·terra | 시스템 계정, `libvirt` 그룹 | astra 키 (`restrict,from="<astra>"`) | 클러스터 VM을 `qemu+ssh://orbit-fault@<호스트>/system`으로 |
| fw·rp·클러스터 VM | 시스템 계정 | astra 키 (`restrict,from="<astra>"`) | `sudo systemctl stop\|start <서비스>`만 (fw: keepalived, rp: nginx·keepalived, 클러스터: k3s) |

astra의 파일:

| 경로 | 소유·권한 | 내용 |
| --- | --- | --- |
| `/usr/local/sbin/orbit-fault.sh` | `root:root 0755` | orbit-loadtest 고정 커밋에서 받음 (`fault_injection_script_commit`, sha256 검증) |
| `/etc/orbit-fault/` | `root:orbit-fault 0750` | |
| `/etc/orbit-fault/orbit-fault.conf` | `root:orbit-fault 0640` | `rerun_minutes` (`fault_injection_rerun_minutes`, 기본 60) |
| `/etc/orbit-fault/id_ed25519` | `orbit-fault 0600` | VM·물리 호스트 접속 키. role이 처음 실행할 때 만들고, 개인키는 astra 밖으로 나가지 않음 |
| `/etc/orbit-fault/kube/orbit-<클러스터>.yaml` | `root:orbit-fault 0640` | 손으로 발급해 둠 ([kubeconfig](#kubeconfig)). role은 권한만 맞춤 |
| `/var/lib/orbit-fault/.ssh/authorized_keys` | `orbit-fault 0600` | io 키. `inventory/host_vars/astra.yml`의 `fault_injection_callers`로 파일 전체를 씀 |
| `/var/log/orbit-fault/fault.log` | `orbit-fault` | 부를 때마다 한 줄 (journal `-t orbit-fault`에도) |

- 대상 키의 `from=`에는 astra 주소 두 개(`10.10.0.200`, `10.10.10.200`)를 넣는다. 관리 구역(fw, 물리 호스트)은 `lan_ip`로 직접, 다른 구역(rp, 클러스터)은 바깥 다리에서 fw를 거쳐 나가기 때문이다. Tailscale 접속도 이 주소로 보인다([권한의 범위](#권한의-범위)).
- 호스트 키는 따로 두지 않는다. base role이 astra `/etc/ssh/ssh_known_hosts`에 모든 장비의 이름·주소·키를 넣어 두고, 스크립트의 ssh(`BatchMode=yes`)와 `qemu+ssh`가 이 파일을 읽는다.
- 셸이 `/bin/bash`인 것은 sshd가 강제 명령을 계정 셸로 실행하기 때문이다. 비밀번호는 `*`(로그인 불가)다. `!`는 sshd가 잠긴 계정으로 보아 공개키 로그인도 막을 수 있다.
- 개인 계정의 인증서 전용 sshd 설정(`Match User`, [personal-accounts.md](personal-accounts.md))은 개인 계정 목록에만 걸려 `orbit-fault`는 `authorized_keys`를 쓴다.

### 권한의 범위

- 물리 호스트와 astra의 `libvirt` 그룹은 그 호스트의 VM 전부를 다룰 수 있어 root에 가까운 권한이다. astra에서는 vault·secure VM도 포함된다.
  다룰 대상은 스크립트의 목록이 제한하고(vault·log·metric·secure·astra·io는 없음), io 키는 강제 명령으로 이 스크립트만 부른다.
- astra 키의 `from=`은 astra 주소만 받지만, astra subnet router가 SNAT하는 Tailscale 접속도 같은 주소로 보여 통과한다. 그래서 `from=`은 "astra를 거친 접속"까지만 거르고, 실제 보호는 개인키(`/etc/orbit-fault/id_ed25519`, `orbit-fault 0600`)가 astra 밖으로 나가지 않는 것에 기댄다.
- VM의 sudo는 인자까지 같은 `systemctl stop|start <서비스>`만 허용한다. 셸 로그인은 되지만 root 권한은 없다.
- astra 키를 가진 사람(astra root, `orbit-fault`)은 위 권한을 모두 쓸 수 있다. 시험을 마치면 [반납](#반납)한다.

## 적용

astra의 저장소 `ansible/`에서 개인 계정으로 실행한다 ([personal-accounts.md](personal-accounts.md#ansible-실행)). 순서대로 astra → 물리 호스트·VM → 확인이다.

```bash
../scripts/orbit-ssh-cert.sh                                        # SSH 인증서 (8시간)
ansible-playbook playbooks/fault-injection.yml -K --check --diff --limit astra   # 처음 미리보기는 /etc/orbit-fault가 아직 없어 접속 키 단계에서 멈춤. 그 앞까지 보고 astra를 먼저 적용
ansible-playbook playbooks/fault-injection.yml -K --limit astra
ansible-playbook playbooks/fault-injection.yml -K --check --diff    # 이제 대상의 계정·키·sudoers를 미리보기
ansible-playbook playbooks/fault-injection.yml -K
ansible-playbook playbooks/fault-injection.yml -K                   # 다시 실행해 changed=0
```

대상 호스트는 astra 공개키(`/etc/orbit-fault/id_ed25519.pub`)를 astra에서 직접 읽는다. 어느 물리 호스트에 libvirt 계정을 둘지는 클러스터 VM의 `vm_host`, VM 서비스는 그룹별 `fault_injection_vm_services`로 정한다.

마지막 play가 astra에서 `orbit-fault`로 아래를 읽어 본다. 장애는 넣지 않는다. astra에서 도는 play라 `--limit`에 astra가 있을 때만 돌고, `--limit` 범위 안의 호스트만 본다 (예: `--limit astra,rp-cdn-2`).

- `orbit-fault.sh list` (기록에 `caller=ansible-verify`로 남음)
- fw·rp·클러스터 VM마다 `ssh orbit-fault@<VM> sudo -n -l`에 그 VM 서비스의 stop·start가 있는지
- 물리 호스트마다 `virsh -c qemu+ssh://...` 목록에 그 호스트의 클러스터 VM이 있는지
- 없는 kubeconfig (있으면 알리기만 함)

### io 키 등록

io에서 키를 만들면(orbit-loadtest `deploy/io/install.sh <io> --fault-host <astra 주소>`가 실행 서버 키를 만들고 공개키를 보여 줌) 공개키를 `inventory/host_vars/astra.yml`에 넣고 astra만 다시 적용한다. 공개키라 평문으로 둔다.

```yaml
fault_injection_callers:
  - { name: io, key: "ssh-ed25519 AAAA... orbit-fault@io" }                  # 관리 앱 (io 계정의 ~/.ssh/orbit-fault.pub)
  - { name: runserver, key: "ssh-ed25519 AAAA... orbit-fault@io-runserver" } # 실행 서버 (/etc/orbit-loadtest/orbit-fault-key.pub)
```

```bash
ansible-playbook playbooks/fault-injection.yml -K --limit astra
```

`name`은 스크립트 인자로 기록의 `caller`에 남는다. 키 줄에 줄바꿈이 있거나 `ssh-ed25519`가 아니면 적용 전에 멈춘다 (`authorized_keys`에 다른 옵션 줄이 끼지 않게).

### kubeconfig

토큰이 들어 있어 Git에 두지 않고 손으로 발급한다. 권한(ServiceAccount `kube-system/orbit-fault`, 파드 삭제·Deployment 개수 변경만)과 발급 명령은 orbit-gitops [docs/fault-injection.md](https://github.com/ORBIT-CLOUD-LABS/orbit-gitops/blob/develop/docs/fault-injection.md)를 따른다.
발급한 파일은 astra에서 아래처럼 둔다. 플레이북을 다시 실행해도 권한을 맞춘다.

```bash
sudo install -m 0640 -o root -g orbit-fault orbit-ota-main.yaml /etc/orbit-fault/kube/   # ota-main, ota-sub, cdn-main, cdn-sub
rm orbit-ota-main.yaml
sudo -u orbit-fault kubectl --kubeconfig /etc/orbit-fault/kube/orbit-ota-main.yaml auth can-i delete pods -n ota   # yes
```

토큰 기한(기본 30일)이 끝나기 전에 다시 발급해 바꾼다.

## 확인 (io에서)

```bash
ssh orbit-fault list
ssh orbit-fault infra.service-stop rp-cdn-2:nginx       # → ok
ssh orbit-fault recovery.service-start rp-cdn-2:nginx   # → ok
ssh orbit-fault                                         # → 거부 (셸 없음)
ssh orbit-fault 'id; bash'                              # → 거부: 허용하지 않는 문자
ssh -N -L 18080:localhost:80 orbit-fault                # → 포트 전달 거부
```

astra에서 `sudo tail /var/log/orbit-fault/fault.log`, `journalctl -t orbit-fault --since -10min`에 위 호출이 남는다. 그 밖의 확인과 남은 장애 정리는 orbit-loadtest `docs/io-setup.md` "확인"을 따른다.

## 스크립트 올리기

orbit-loadtest의 `infra-fault/orbit-fault.sh`가 바뀌면 `roles/fault_injection/defaults/main.yml`의 커밋과 sha256을 함께 고치고 astra만 다시 적용한다.

```bash
c=<orbit-loadtest 커밋>
curl -fsSL https://raw.githubusercontent.com/ORBIT-CLOUD-LABS/orbit-loadtest/$c/infra-fault/orbit-fault.sh | shasum -a 256
```

VM별 서비스가 바뀌었으면 `fault_injection_vm_services`도 스크립트의 `vm_services`와 맞춘다. 물리 호스트와 클러스터 이름은 인벤토리에서 구하므로, 클러스터 VM을 옮기면 스크립트의 `vm_host`만 같이 고치면 된다.

## 반납

시험을 마치면 권한을 거둔다. role은 계정을 지우지 않으므로 손으로 한다.

1. astra: `/var/lib/orbit-fault/.ssh/authorized_keys`를 비우고 `inventory/host_vars/astra.yml`의 `fault_injection_callers`도 비운다. io가 바로 붙지 못한다.
2. astra: `/etc/orbit-fault/kube/*.yaml`을 지운다. 토큰을 바로 무효로 하려면 orbit-gitops 문서대로 ServiceAccount를 지운다.
3. 물리 호스트·VM: `/etc/sudoers.d/90-orbit-fault`와 `/var/lib/orbit-fault/.ssh/authorized_keys`를 지우고 `sudo userdel -r orbit-fault`.
4. astra: `sudo userdel -r orbit-fault`, `/etc/orbit-fault`·`/var/log/orbit-fault`·`/usr/local/sbin/orbit-fault.sh`를 지운다(기록이 필요하면 먼저 옮긴다).
