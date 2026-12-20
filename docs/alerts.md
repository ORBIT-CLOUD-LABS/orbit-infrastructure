# 알림 기준과 대응 절차

알림을 받으면 발생 시각과 `severity`, `host`, `cluster`, `namespace`, `pair`를 확인하고 아래 링크에서 해당 대상과 시간으로 좁힌다. `critical`은 장애 채널, `warning`은 경고 채널에서 확인한다. Watchdog은 상시 발화하는 경로 점검이며 전용 수신처의 동작을 확인한다. 조치 후에는 원인 지표와 알림 해소를 함께 확인한다.

## Prometheus 알림

`지속` 시간은 조건이 유지되어야 하는 시간이다. 지속 시간이 없는 규칙은 평가 시점에 조건을 충족하면 발화한다.


### 카나리

| 알림 | 등급 | 조건 | 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- | --- |
| <a name="orbitcanaryhalted"></a>`OrbitCanaryHalted` | warning | 최근 2분 중단 판정 증가량 > 0 | 카나리 자동 중단 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-server) | 캠페인 진행 현황과 서버 로그에서 PAUSED 원인과 실패 사유를 확인한다. 재개 전 실패율과 대상군을 확인한다. | 시험 캠페인이나 계획한 중단 |
| <a name="orbitcanaryjudgefailing"></a>`OrbitCanaryJudgeFailing` | warning | 최근 5분 실패 판정 증가 > 0가 5분 지속 | 카나리 자동 판정 실패 지속 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-server) | 서버 로그의 자동 판정 오류와 DB 연결을 확인하고 최근 실행이 성공하는지 비교한다. | 일시적 DB 또는 배포 오류가 조회 창에 남아 있음 |
| <a name="orbitcanaryjudgestopped"></a>`OrbitCanaryJudgeStopped` | warning | 서버가 살아 있고 최근 5분 판정 횟수 증가 = 0가 5분 지속 | 카나리 판정 스케줄러 멈춤 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-server) | 카나리 판정 지표와 서버 스케줄러 로그를 비교하고, 실행 시각과 서버 재시작 시각을 확인한다. | 배포 직후 카운터에 샘플이 쌓이는 중 |

### 인프라 상태

| 알림 | 등급 | 조건 | 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- | --- |
| <a name="orbithostdown"></a>`OrbitHostDown` | critical | node-exporter 대상 up = 0가 30초 지속 | 호스트 수집 실패 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 동일 호스트의 네트워크와 exporter 상태를 확인하고, 호스트 접속과 다른 서비스 상태를 교차 확인한다. | exporter 또는 수집 경로만 중단 |
| <a name="orbitvipownerinvalid"></a>`OrbitVIPOwnerInvalid` | critical | pair별 VIP 소유자 합 ≠ 1이 15초 지속 | VIP 보유자 수 이상 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 쌍 양쪽의 VIP 주소와 keepalived 상태를 확인한다. 같은 시각의 수집 누락과 실제 이중 소유를 구분한다. | 전환 순간 또는 소유 지표 수집 지연 |
| <a name="orbitvipmoved"></a>`OrbitVIPMoved` | warning | 최근 1분 VIP 소유 변경 횟수 > 0 | VIP 보유 상태 전환 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 쌍의 현재 VIP 소유자와 keepalived 로그를 대조하고 전환 반복 여부와 서비스 응답을 확인한다. | 계획된 절체 |
| <a name="orbitclusternodenotready"></a>`OrbitClusterNodeNotReady` | critical | Ready=true 지표가 0인 노드가 1분 지속 | 클러스터 노드 NotReady | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 노드 Conditions·이벤트와 kubelet 로그를 확인하고 다른 노드와 서비스 Ready 수를 확인한다. | 계획된 노드 점검 또는 재부팅 |
| <a name="orbitclustermetricsmissing"></a>`OrbitClusterMetricsMissing` | critical | 대상 클러스터 중 kube_pod_info 부재가 2분 지속 | 클러스터 지표 끊김 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 클러스터 접속, kube-state-metrics 및 Prometheus 수집 대상 상태를 비교한다. | 수집기 재배포 또는 cluster 라벨 변경 |
| <a name="orbitscrapetargetdown"></a>`OrbitScrapeTargetDown` | warning | Argo CD·repo-server·Grafana·Alertmanager의 up = 0가 1분 지속 | 수집 대상 응답 없음 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 대상 job·instance의 scrape 오류를 열고 exporter health, TLS와 접근 경로를 확인한다. | 수집 주소 변경 또는 점검 재시작 |

### 파드와 Argo CD

| 알림 | 등급 | 조건 | 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- | --- |
| <a name="orbitservicepodszero"></a>`OrbitServicePodsZero` | critical | orbit-server·Edge·Traefik 중 Ready 복제본 0이 30초 지속 | 서비스 준비 파드 0개 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | 해당 Deployment의 롤아웃과 이벤트, Ready 검사 실패를 확인한다. 서비스 엔드포인트 영향을 대조한다. | 계획된 0 스케일 또는 신규 배포 초기 |
| <a name="orbitdeploymentreplicaslow"></a>`OrbitDeploymentReplicasLow` | warning | 가용 복제본 < 원하는 복제본이 5분 지속 | Deployment 가용 파드 부족 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | Deployment 및 ReplicaSet 이벤트에서 스케줄링·이미지·Readiness 실패를 확인한다. | 느린 계획 롤아웃이나 스케일 아웃 |
| <a name="orbitpodrestartshigh"></a>`OrbitPodRestartsHigh` | warning | 컨테이너별 최근 10분 재시작 증가 ≥ 3 | 컨테이너 재시작 반복 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | 컨테이너의 직전 종료 이유와 이전 로그를 확인하고 동일 워크로드의 다른 파드를 비교한다. | 유지보수 중 의도한 반복 재시작 |
| <a name="orbitpodoomkilled"></a>`OrbitPodOOMKilled` | warning | 최근 2분 재시작 증가 > 0이며 마지막 종료가 OOMKilled | 컨테이너 메모리 부족 종료 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | 직전 종료 사유, working set, memory limit와 트래픽을 확인한다. | 시험 워크로드의 메모리 부하 |
| <a name="orbitpodmemorylimithigh"></a>`OrbitPodMemoryLimitHigh` | warning | working set / 양수 memory limit > 90%가 2분 지속 | 컨테이너 메모리 한도 근접 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | 파드별 메모리 사용 추이와 limit를 확인해 정상 부하와 지속 증가를 구분한다. | 기동 또는 시험 중 일시적 증가 |
| <a name="orbitpodcputhrottlinghigh"></a>`OrbitPodCPUThrottlingHigh` | warning | 최근 5분 제한 주기 비율 > 25%가 5분 지속 | 컨테이너 CPU 쓰로틀링 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | CPU limit와 사용률, 처리량·응답시간을 대조해 병목 범위를 확인한다. | 짧은 배치 부하에서 서비스 영향 없이 제한됨 |
| <a name="orbithpamaxed"></a>`OrbitHPAMaxed` | warning | 현재 복제본 = 양수 HPA 최대 복제본이 5분 지속 | HPA 최대 복제본 도달 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-service-pods) | HPA 이벤트, 복제본 수, 지표 및 노드 여유를 확인한다. | 부하 시험 중 예상된 최대 확장 |
| <a name="orbitargoappdegraded"></a>`OrbitArgoAppDegraded` | warning | Argo CD Application Degraded가 5분 지속 | Argo CD Degraded | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-argocd) | Application 리소스별 health와 이벤트를 확인하고 실패 리소스부터 조사한다. | 계획된 롤아웃 중 일시적 Degraded |
| <a name="orbitargoappoutofsync"></a>`OrbitArgoAppOutOfSync` | warning | Argo CD Application OutOfSync가 15분 지속 | Argo CD OutOfSync | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-argocd) | Argo CD diff와 마지막 sync 결과에서 실제 변경과 누락된 동기화를 확인한다. | 승인 대기 중인 수동 동기화 |

### 호스트 자원

| 알림 | 등급 | 조건 | 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- | --- |
| <a name="orbithostcpuhigh"></a>`OrbitHostCPUHigh` | warning | 최근 2분 평균 CPU 사용률 > 90%가 5분 지속 | CPU 사용률 높음 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 호스트별 top 소비 프로세스, load와 처리 지연을 비교한다. | 빌드나 예정된 부하 시험 |
| <a name="orbithostsoftirqhigh"></a>`OrbitHostSoftIRQHigh` | warning | fw·rp의 코어별 최근 2분 softirq > 80%가 5분 지속 | 코어 softirq 사용률 높음 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/adwc4tx) | 코어와 NIC별 트래픽·드롭 지표를 대조한다. | 시험 트래픽이 한 코어에 집중 |
| <a name="orbithostmemorylow"></a>`OrbitHostMemoryLow` | warning | MemAvailable / MemTotal < 10%가 5분 지속 | 사용 가능 메모리 부족 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 메모리 사용 상위 프로세스, swap과 OOM 로그를 확인한다. | 시험 또는 계획 작업의 일시적 메모리 사용 |
| <a name="orbitrootdiskwarning"></a>`OrbitRootDiskWarning` | warning | 루트 사용률 > 85%가 5분 지속 | 루트 디스크 사용률 경고 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 루트 파일시스템 사용량과 증가 경로를 확인해 보관 정책을 점검한다. | 종료 예정인 대량 로그·배치 파일 |
| <a name="orbitrootdiskcritical"></a>`OrbitRootDiskCritical` | critical | 루트 사용률 > 95%가 5분 지속 | 루트 디스크 사용률 장애 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 남은 공간과 쓰기 실패를 확인하고 승인된 정리·증설 절차를 시작한다. | 임시 파일이 정리되기 전의 순간 사용량 |
| <a name="orbitrootdiskexhaustionpredicted"></a>`OrbitRootDiskExhaustionPredicted` | warning | 최근 1시간 샘플 ≥ 360, 가용 공간 > 0, 4시간 뒤 가용 공간 < 0 예측이 10분 지속 | 4시간 후 루트 디스크 공간 부족 예측 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 현재 용량과 증가 원인을 확인해 실제 증가가 이어지는지 대조한다. | 한 번의 대량 쓰기로 선형 예측이 과대 추정 |
| <a name="orbitconntrackwarning"></a>`OrbitConntrackWarning` | warning | fw·rp 연결 추적 엔트리 / 한도 > 70%가 1분 지속 | 연결 추적 사용률 경고 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/adwc4tx) | 해당 호스트 세션 수와 요청 증가를 보고 conntrack 포화 로그와 대조한다. | 예정된 동시 연결 부하 시험 |
| <a name="orbitconntrackcritical"></a>`OrbitConntrackCritical` | critical | fw·rp 연결 추적 엔트리 / 한도 > 90%가 1분 지속 | 연결 추적 사용률 장애 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/adwc4tx) | 드롭, 재전송과 커널 테이블 포화 로그를 확인하고 영향 구간을 좁힌다. | 시험 트래픽의 순간 연결 폭증 |
| <a name="orbithosttemperaturehigh"></a>`OrbitHostTemperatureHigh` | warning | coretemp 최대 > 90°C가 5분 지속 | CPU 센서 온도 높음 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 호스트 부하, 센서 이력과 냉각 상태를 확인한다. | 작업량이 큰 시험이 종료되기 직전 |
| <a name="orbitlinkthroughputhigh"></a>`OrbitLinkThroughputHigh` | warning | 선택 NIC의 최근 2분 RX·TX 중 최대 > 850 Mbps가 1분 지속 | 인터페이스 처리량 높음 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/adwc4tx) | 해당 NIC의 전송 방향, 드롭과 서비스 지연을 확인한다. | 예정된 펌웨어 전송이나 부하 시험 |
| <a name="orbithosttemperaturespike"></a>`OrbitHostTemperatureSpike` | warning | 최근 1분 coretemp 최대 ≥ 94°C | CPU 센서 온도 급등 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 최고 온도 시각의 CPU 부하와 냉각 상태를 확인하고 반복 여부를 본다. | 단일 센서 급등 샘플 |
| <a name="orbitprometheusstoragehigh"></a>`OrbitPrometheusStorageHigh` | warning | metric 루트 사용률 > 80%가 10분 지속 | Prometheus 저장 디스크 사용률 높음 | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/d/orbit-overview1) | 루트에서 TSDB와 기타 파일의 용량을 비교하고 보관 기간 및 수집 증가를 점검한다. | 백업 등 일시 파일 증가 |

### Watchdog

| 알림 | 등급 | 조건 | 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- | --- |
| <a name="watchdog"></a>`Watchdog` | warning | 항상 참인 vector(1) | ORBIT 알림 경로 Watchdog | [대시보드 또는 알림 목록](https://grafana.orbit-labs.space/alerting/list) | Prometheus에서 상시 Firing과 Alertmanager 수신을 확인한다. 보이지 않으면 수집·규칙 평가·전달 경로를 차례로 확인한다. | 예정된 재시작 직후의 짧은 공백 |

## 서비스와 수집 기반 알림

| 알림 | 등급 | 조건 | 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- | --- |
| <a name="orbitserver5xxwarning"></a>OrbitServer5xxWarning | warning | 최근 1분 5xx 비율 > 1%가 2분 지속 | orbit-server 5xx 비율 초과 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | 클러스터의 5xx와 요청 수를 확인하고 서버 오류를 조회한다. | 낮은 트래픽에서 소수 오류가 비율을 높임 |
| <a name="orbitserver5xxcritical"></a>OrbitServer5xxCritical | critical | 최근 1분 5xx 비율 > 5%가 2분 지속 | orbit-server 5xx 비율 초과 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | 영향 구간과 클러스터를 확인하고 최근 배포·DB 오류와 비교한다. | 낮은 트래픽에서 소수 오류가 비율을 높임 |
| <a name="orbitservercheckinslow"></a>OrbitServerCheckInSlow | warning | 체크인 p95 > 1초가 5분 지속 | 체크인 응답 지연 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | 체크인 트래픽·응답 시간과 DB 풀 대기, 최근 배포를 대조한다. | 부하 시험 또는 매우 적은 샘플 |
| <a name="orbitdbconnectionspending"></a>OrbitDBConnectionsPending | warning | Hikari 연결 대기 합 > 0이 1분 지속 | DB 연결 대기 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | 클러스터의 풀 사용량과 RDS 전체 연결 수를 비교하고 오래 걸리는 쿼리를 조사한다. | 짧은 연결 급증이 막 해소됨 |
| <a name="orbitdbconnectionstimeout"></a>OrbitDBConnectionsTimeout | critical | 최근 1분 Hikari 연결 타임아웃 증가 ≥ 1 | DB 연결 타임아웃 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | RDS 응답과 풀 포화를 확인하고 서버 로그에서 영향받은 작업을 찾는다. | 계획된 DB 전환 또는 재시작 |
| <a name="orbitservererrorlogshigh"></a>OrbitServerErrorLogsHigh | warning | 최근 5분 ERROR 증가 > 10 | 서버 ERROR 로그 증가 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | Kibana에서 해당 클러스터와 시간대의 서버 로그를 오류 유형별로 좁힌다. | 오류를 의도적으로 발생시키는 시험 |
| <a name="orbittraefik5xxhigh"></a>OrbitTraefik5xxHigh | warning | web 입구의 최근 1분 5xx 비율 > 1%가 2분 지속 | Traefik 입구 5xx 비율 초과 | [대시보드](https://grafana.orbit-labs.space/d/orbit-server) | Traefik의 상태 코드·서비스와 upstream Ready 상태부터 확인한다. | 롤아웃 중 일부 요청 실패 또는 낮은 요청 수 |
| <a name="orbitvaultsnapshotstale"></a>OrbitVaultSnapshotStale | warning | Vault 스냅숏 마지막 성공 후 26시간 초과 | Vault 스냅숏 마지막 성공 지연 | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | Vault 백업 작업의 마지막 실행·성공 시각과 저장소 쓰기 결과를 확인한다. | 계획된 백업 시간 변경 |
| <a name="orbitfirmwarebucketlistfailed"></a>OrbitFirmwareBucketListFailed | warning | 펌웨어 Origin 버킷 목록 조회 성공 지표가 0으로 5분 지속 | 펌웨어 버킷 조회 실패 | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | 버킷 조회 작업의 실행 로그와 IAM 역할, S3 경로를 확인한다. | 자격 증명 교체나 예정된 네트워크 점검 |
| <a name="orbitvaultsealed"></a>OrbitVaultSealed | critical | Vault 봉인 지표 = 1이 1분 지속 | Vault 봉인 | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | Vault 상태와 최근 재시작을 확인한 뒤 승인된 unseal 절차를 따른다. | 계획된 Vault 유지보수 |
| <a name="orbitvaultunavailable"></a>OrbitVaultUnavailable | critical | Vault 로컬 HTTPS 응답 지표 = 0이 1분 지속 | Vault API 응답 실패 | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | Vault 서비스 상태와 로컬 HTTPS·인증서 오류를 확인한다. | 계획된 재시작 또는 인증서 교체 |
| <a name="orbitawstunneldown"></a>OrbitAWSTunnelDown | critical | 활성 fw의 터널 지표가 0으로 1분 지속 | AWS VPN 터널 단절 | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | 활성 방화벽의 VPN SA와 AWS 터널 상태를 양쪽에서 대조한다. | 계획된 절체 직후 재협상 |
| <a name="orbitrpcertificateexpiring"></a>OrbitRPCertificateExpiring | warning | 리버스 프록시 인증서 잔여 기간 < 14일 | 리버스 프록시 인증서 만료 임박 | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | 대상 호스트의 제공 인증서 만료일과 갱신 작업 로그를 확인한다. | 갱신이 끝났으나 exporter가 이전 인증서를 보고 있음 |
| <a name="orbitelasticsearchred"></a>OrbitElasticsearchRed | critical | log의 Elasticsearch red 지표 = 1이 5분 지속 | Elasticsearch red | [대시보드](https://grafana.orbit-labs.space/d/orbit-overview1) | 클러스터 health와 할당되지 않은 primary shard, 노드 용량을 확인한다. | 계획된 복구 중 primary shard 재할당 |

## Grafana 로그 알림

| 알림 | 등급 | 조건과 의미 | 먼저 볼 화면 | 조치 | 정상 상황에서도 울릴 수 있는 경우 |
| --- | --- | --- | --- | --- | --- |
| <a name="eg7ixmjdfmwaoc"></a>Edge 차단 급증 | warning | 5분 > 100 | [Kibana](https://kibana.orbit-labs.space/app/r/s/WOdVl) | 차단 사유와 edge_id를 확인하고 접두 경로·동시 발생 지점을 비교한다. | 시험용 만료·폐기 URL 요청 |
| <a name="bg7izyn145kowf"></a>Edge 5xx 급증 | warning | 5분 > 20 | [Kibana](https://kibana.orbit-labs.space/app/r/s/usumw) | 상태 코드와 edge_id, origin 응답 및 Edge 대시보드를 대조한다. | 계획된 장애 시험 또는 짧은 origin 재시작 |
| <a name="bg7j10888wvlsd"></a>Fluent Bit 전송 실패 | warning | 5분 카운터 증가 > 0 | [Grafana Explore](https://grafana.orbit-labs.space/explore), 수신 측 [Kibana](https://kibana.orbit-labs.space/app/r/s/lzgye) | Prometheus에서 인스턴스별 output 오류 및 재시도 실패 증가를 보고 Elasticsearch 가용성과 수신 오류를 확인한다. | 과거 순간 오류가 5분 창에 남음 |
| <a name="bg7j1m51f320wf"></a>커널 메모리 부족 종료 | warning | 5분 > 0 | [Kibana](https://kibana.orbit-labs.space/app/r/s/VwBJp) | 같은 호스트의 커널 로그에서 종료 프로세스와 cgroup을 확인하고 메모리 추이를 본다. | 메모리 부하 시험 |
| <a name="cg7l98wujg3cwe"></a>연결 추적 테이블 포화 | critical | 5분 > 0 | [Kibana](https://kibana.orbit-labs.space/app/r/s/GO5JD) | 해당 호스트의 conntrack 사용량·한도 및 요청 드롭을 비교한다. | 계획된 연결 부하 시험 |
| <a name="cg7l9hmagrfnkb"></a>디스크 I/O 오류 | critical | 5분 > 0 | [Kibana](https://kibana.orbit-labs.space/app/r/s/39zva) | 장치명과 같은 시간대 파일시스템·스토리지 오류를 확인한다. | 분리한 시험 장치의 오류 |
| <a name="dg7la2hknulmod"></a>keepalived MASTER 진입 | warning | 5분 > 0 | [Kibana](https://kibana.orbit-labs.space/app/r/s/sQY5S) | VIP 소유자와 양쪽 keepalived 상태를 확인하고 반복 절체 여부를 본다. | 계획된 VIP 절체 |
| <a name="orbit-log-etcd-leader"></a>k3s etcd 리더 변경 | warning | 5분 > 0 | [Kibana](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27systemd.unit%3A%20%22k3s.service%22%20AND%20message%3A%20%22raft.node%22%20AND%20message%3A%20%22elected%20leader%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) | 같은 클러스터의 선출 시각·노드 Ready·etcd 로그를 확인한다. | 계획된 리더 노드 재시작 |

### 호스트 로그 미수집

모두 `warning`이다. 각 호스트의 최근 10분 문서 합계가 1 미만이거나 조회 결과가 No Data면 발화한다. 호스트별 Discover에서 최신 로그 시각을 보고 다른 호스트와 비교한다. 호스트 접속, 로컬 로그, Fluent Bit, Elasticsearch를 순서대로 확인한다. 계획된 점검, 로그가 드문 구간, 색인 지연에도 울릴 수 있다. Grafana 쿼리가 Error라면 데이터 소스 조회 오류부터 본다.

| 알림 | 첫 조회 |
| --- | --- |
| <a name="orbit-log-silent-astra"></a>호스트 로그 미수집 (astra) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22astra%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-metric"></a>호스트 로그 미수집 (metric) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22metric%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-vault"></a>호스트 로그 미수집 (vault) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22vault%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-cdn-main-1"></a>호스트 로그 미수집 (cdn-main-1) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22cdn-main-1%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-cdn-main-2"></a>호스트 로그 미수집 (cdn-main-2) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22cdn-main-2%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-cdn-main-3"></a>호스트 로그 미수집 (cdn-main-3) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22cdn-main-3%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-cdn-sub-1"></a>호스트 로그 미수집 (cdn-sub-1) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22cdn-sub-1%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-cdn-sub-2"></a>호스트 로그 미수집 (cdn-sub-2) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22cdn-sub-2%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-cdn-sub-3"></a>호스트 로그 미수집 (cdn-sub-3) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22cdn-sub-3%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-ota-main-1"></a>호스트 로그 미수집 (ota-main-1) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22ota-main-1%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-ota-main-2"></a>호스트 로그 미수집 (ota-main-2) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22ota-main-2%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-ota-main-3"></a>호스트 로그 미수집 (ota-main-3) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22ota-main-3%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-ota-sub-1"></a>호스트 로그 미수집 (ota-sub-1) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22ota-sub-1%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-ota-sub-2"></a>호스트 로그 미수집 (ota-sub-2) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22ota-sub-2%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |
| <a name="orbit-log-silent-ota-sub-3"></a>호스트 로그 미수집 (ota-sub-3) | [호스트 로그](https://kibana.orbit-labs.space/app/discover#/?_g=%28filters%3A%21%28%29%2CrefreshInterval%3A%28pause%3A%21t%2Cvalue%3A60000%29%2Ctime%3A%28from%3Anow-1h%2Cto%3Anow%29%29&_a=%28dataSource%3A%28dataViewId%3Aorbit-host%2Ctype%3AdataView%29%2Cfilters%3A%21%28%29%2Cquery%3A%28language%3Akuery%2Cquery%3A%27host.name%3A%20%22ota-sub-3%22%27%29%2Csort%3A%21%28%21%28%27%40timestamp%27%2Cdesc%29%29%29) |

## 임계값 변경 이력

날짜는 변경 커밋 기준이다. 이후 문턱이나 지속 시간을 바꿀 때는 이전·이후 값, 변경 이유와 PR을 같은 행에 기록한다.

| 날짜 | 규칙 또는 범위 | 변경 | 이유 |
| --- | --- | --- | --- |
| 2026-12-09 | 카나리 판정 | 판정 중단·실패·정지 알림 도입 | 카나리 자동화 실패를 알림으로 확인 |
| 2026-12-16 | 인프라·자원·파드 | 인프라 상태와 포화, 워크로드의 가용성 기준 도입 | 서비스와 인프라 문제의 최초 확인 경로 마련 |
| 2026-12-16 | OrbitHostTemperatureSpike | 1분 내 최고 온도 94°C 이상 경고 추가 | 지속 조건에서 놓치는 단기 급등 기록 |
| 2026-12-17 | 서비스·수집 기반 | HTTP·DB·Vault·VPN·인증서·Elasticsearch 기준 도입 | 서비스와 의존성 장애를 함께 판단 |
| 2026-12-18 | 호스트 로그 미수집 | 호스트별 10분 1건 미만 또는 No Data로 배포 | 빈 수집 구간을 감지하고 호스트별로 조사 |

## 수동 silence

시험 중에도 알림을 자동으로 끄지 않는다. 시험 목적상 알림을 억제해야 할 때는 담당자가 종료 시각과 대상 라벨을 정하고 직접 silence를 건다. silence는 전송에 적용되며 규칙 평가는 계속된다.

- Grafana 로그 경보는 **Alerting → Silences → Alertmanager: Grafana → Create silence**에서 시작·종료 시각, 사유, 대상 라벨을 입력한다. 예를 들어 astra에만 적용하려면 `alertname=호스트 로그 미수집 (astra)`와 `host=astra`를 함께 지정한다. 적용 대상 미리보기를 확인한 뒤 저장하고, 일찍 끝나면 **Unsilence**를 선택한다. [Grafana silence 설정](https://grafana.com/docs/grafana/latest/alerting/configure-notifications/create-silence/)
- Prometheus 경보는 metric의 Prometheus Alertmanager에서 해당 경보의 라벨을 복사한다. 예를 들어 metric의 루트 디스크 경고만 15분 억제하려면 metric SSH 세션에서 아래처럼 실행한다. 출력된 ID로 범위와 만료 시각을 확인하고 시험이 끝나면 해당 ID를 만료시킨다.

```bash
amtool --alertmanager.url=http://127.0.0.1:9093 silence add \
  --duration=15m --author="$USER" --comment='승인된 metric 디스크 점검' \
  'alertname=OrbitPrometheusStorageHigh' 'host=metric'
amtool --alertmanager.url=http://127.0.0.1:9093 silence query
```

조기 종료할 경우 같은 세션에서 `amtool --alertmanager.url=http://127.0.0.1:9093 silence expire <silence-id>`로 앞서 생성한 ID만 만료시킨다. Alertmanager와 Grafana에서 평가 상태 및 전송 재개를 확인한다.
