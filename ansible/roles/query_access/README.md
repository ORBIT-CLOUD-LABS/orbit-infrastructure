# io 분석 조회 래퍼의 astra 계정

astra에 조회 스크립트(orbit-loadtest `infra-query/orbit-query-astra.sh`)와 io 강제 명령 키를 두고, 스크립트가 읽기 전용 kubeconfig로 `kubectl get`·`logs`, `systemd-journal` 그룹으로 `journalctl`을 실행하는 `orbit-query` 계정을 만든다.

| tasks | 대상 |
| --- | --- |
| `main.yml` | astra: 계정, 스크립트, io `authorized_keys`, kubeconfig 권한 |
| `verify.yml` | astra: `orbit-query`로 거부할 명령, 클러스터별 `kubectl get namespaces`, `journalctl` |

Elasticsearch 읽기 계정(`orbit_query`)은 efk role, io → Elasticsearch 통과는 fw role이 맡는다. 적용·io 키 등록·kubeconfig 배치·반납은 [분석 조회 접근 문서](../../../docs/query-access.md)를 따른다.
