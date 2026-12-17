# io 인프라 장애 스크립트의 계정과 권한

astra에 장애 스크립트(orbit-loadtest `infra-fault/orbit-fault.sh`)와 io 강제 명령 키를 두고, 스크립트가 붙는 물리 호스트(libvirt)·fw·rp·클러스터 VM(서비스 stop·start sudo)에 `orbit-fault` 계정과 astra 키를 배포한다.

| tasks | 대상 |
| --- | --- |
| `astra.yml` | astra (`tasks_from`): 계정, 스크립트, 설정, 접속 키, io `authorized_keys`, kubeconfig 권한 |
| `main.yml` | 물리 호스트(클러스터 VM의 `vm_host`)와 서비스가 정해진 VM으로 나눔 |
| `vm.yml` | fw·rp·클러스터 VM: 계정, astra 키, sudoers |
| `remote_account.yml` | 물리 호스트·VM 공통: 계정과 astra 키 (astra에서 공개키를 읽음) |
| `account.yml` | 세 곳 공통: `orbit-fault` 계정 |
| `verify.yml` | astra (`tasks_from`): `orbit-fault`로 스크립트·VM sudo·libvirt·kubeconfig 읽기 |

적용·io 키 등록·kubeconfig 배치·반납은 [인프라 장애 주입 접근 문서](../../../docs/fault-injection.md)를 따른다.
