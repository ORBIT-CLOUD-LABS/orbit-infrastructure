# io 인프라 장애 스크립트의 계정과 권한

astra에 장애 스크립트(orbit-loadtest `infra-fault/orbit-fault.sh`)와 io 강제 명령 키를 두고, 스크립트가 붙는 물리 호스트(libvirt)·fw·rp·클러스터 VM(서비스 stop·start sudo)에 `orbit-fault` 계정과 astra 키를 배포한다.

| tasks | 대상 |
| --- | --- |
| `astra.yml` | astra: 계정, 스크립트, 설정, 접속 키, io `authorized_keys`, kubeconfig 권한 |
| `libvirt_host.yml` | sol·mercury·vesper·terra: 계정, `libvirt` 그룹, astra 키 |
| `vm.yml` | fw·rp·클러스터 VM: 계정, astra 키, sudoers |
| `remote_account.yml` | 위 두 곳의 공통 (계정과 astra 키) |
| `verify.yml` | astra에서 `orbit-fault`로 스크립트·VM sudo·libvirt·kubeconfig 읽기 |

적용·io 키 등록·kubeconfig 배치·반납은 [인프라 장애 주입 접근 문서](../../../docs/fault-injection.md)를 따른다.
