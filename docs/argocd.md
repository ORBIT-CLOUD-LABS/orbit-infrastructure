# Argo CD와 orbit-gitops root Application

구현: [#27](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/27). 선행: [#28](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/28) (k3s SQLite 재설치).
재설계([#61](https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure/issues/61))부터 k3s 클러스터 4개(ota-main, ota-sub, cdn-main, cdn-sub)에 하나씩 둔다. 아래 [적용 기록](#적용-기록)은 옛 단일 클러스터(polaris) 기준이다.
이 문서에는 이름과 절차만 기록한다. admin 비밀번호 값은 Git·Issue·PR·문서·채팅 어디에도 남기지 않는다.

이 레포는 Argo CD 설치, AppProject(배포 허용 범위), root Application을 맡는다. orbit-gitops는 root가 읽는 경로에 자식 Application과 실제 선언을 둔다. 허용 범위는 orbit-gitops PR로 넓힐 수 없고 이 레포에서만 바꾼다.

## 구성

| 항목 | 값 |
| --- | --- |
| 설치 방식 | k3s HelmChart manifest (Cilium과 같음). 클러스터마다 `-1` server의 `/var/lib/rancher/k3s/server/manifests/orbit-argocd.yaml`을 k3s helm-controller가 설치 |
| 버전 | chart `argo-cd` 10.11.6 (Argo CD v3.5.6). `roles/argocd/defaults/main.yml`의 `argocd_chart_version` |
| namespace | `argocd` |
| 구성요소 | application-controller, repo-server, server, redis, applicationset-controller. dex(SSO)·notifications는 끔 |
| 리소스 | 요청 합계 약 0.5 CPU / 1.1Gi, 메모리 상한 합계 약 2.1Gi. CPU 상한 없음. 값은 `roles/argocd/defaults/main.yml`의 `argocd_resources` |
| applicationset-controller 메모리 | 요청 128Mi, 상한 256Mi. 2026-12-14 실사용이 116~121MiB로 예전 상한(128Mi)의 90%를 넘어 올림 |
| 배치 | 그 클러스터의 server 3대 어디에나. 모든 노드가 server이고 taint가 없음 ([k3s 문서](k3s.md)) |
| UI | 공개하지 않음. Service ClusterIP, ingress 없음. 기본은 kubectl로 확인하고 UI는 필요할 때만 port-forward ([상태 확인과 UI](#상태-확인과-ui)) |
| 지표 | application controller 지표(8082)를 NodePort `31082`(`argocd_metrics_nodeport`)로, repo-server 지표(8084)를 NodePort `31084`(`argocd_repo_metrics_nodeport`)로 내놓음. metric VM의 Prometheus가 VIP로 수집하고, Grafana "[CI/CD] Argo CD 배포 현황"에서 4개 클러스터를 함께 봄 ([지표](#지표)) |
| 저장소 인증 | 없음. orbit-gitops는 공개 저장소라 HTTPS로 읽음. 비공개로 바꾸면 읽기 전용 인증을 추가해야 함 |

### AppProject

| 프로젝트 | 용도 | 저장소 | 배포 대상 | 리소스 |
| --- | --- | --- | --- | --- |
| `default` | 쓰지 않음 (잠금) | 없음 | 없음 | 없음 |
| `orbit-k3s-root` | root Application 전용 | orbit-gitops | `argocd` | Application만 |
| `orbit-k3s-addons` | 애드온 (ESO, Fluent Bit, 지표 수집 등) | orbit-gitops, `https://charts.external-secrets.io`, `https://fluent.github.io/helm-charts`, `https://prometheus-community.github.io/helm-charts` | `external-secrets`, `fluent-bit`, `monitoring` | 클러스터: CRD, ClusterRole, ClusterRoleBinding, ValidatingWebhookConfiguration, ClusterSecretStore. namespace 안: Application·ApplicationSet·AppProject를 뺀 전부 |
| `orbit-k3s-workloads` | 업무 앱 (OTA, CDN Edge) | orbit-gitops | `ota`(ota-main·ota-sub), `cdn`(cdn-main·cdn-sub) | 클러스터: 없음. namespace 안: Deployment, Service, ConfigMap, Ingress, HorizontalPodAutoscaler, PodDisruptionBudget, ExternalSecret |
| `orbit-k3s-fault-injection` | 장애 주입 RBAC (orbit-gitops `addons/fault-injection`) | orbit-gitops | `kube-system`, 업무 앱 namespace(`ota` 또는 `cdn`) | 클러스터: ClusterRole. namespace 안: ServiceAccount, RoleBinding |

- `default`는 Argo CD가 자동으로 만들고 모든 것을 허용한다. 자식 Application이 `project: default`로 제한을 우회하지 못하게 비워 둔다.
- 허용 namespace는 플레이북이 미리 만든다. 프로젝트에는 Namespace 생성 권한이 없다.
- 업무 앱 프로젝트(`orbit-k3s-workloads`)는 `argocd_workloads_namespaces`가 있는 클러스터에만 만든다. ota-main·ota-sub는 `ota`, cdn-main·cdn-sub는 `cdn`(CDN Edge)이다.
- 장애 주입 프로젝트(`orbit-k3s-fault-injection`)도 같은 클러스터에만 만든다. 대상 `kube-system`과 업무 앱 namespace는 이미 있어서 플레이북이 만들지 않는다. 애드온 프로젝트에 넣지 않은 이유는 애드온 프로젝트가 namespace 안 리소스를 거의 다 허용해서, 넣으면 `kube-system`과 업무 앱 namespace에도 Secret·Deployment 등을 배포할 수 있게 되기 때문이다.
- AppProject는 리소스 종류만 제한하고 이름·내용(RoleBinding의 `roleRef`·`subjects`, ClusterRole의 `rules`·label)은 제한하지 못한다. 이 프로젝트의 Application은 `kube-system`에 `cluster-admin`을 묶는 RoleBinding, 다른 namespace의 ServiceAccount를 `subjects`로 넣은 RoleBinding, 기존 ClusterRole(`view`·`edit`, 애드온 ClusterRole 등)을 덮어쓰거나 `rbac.authorization.k8s.io/aggregate-to-*` label로 권한을 합치는 ClusterRole도 만들 수 있다. 그래서 orbit-gitops `addons/fault-injection` 변경을 리뷰할 때 아래를 확인한다.
  - ClusterRole은 `orbit-fault` 하나뿐이고, `aggregationRule`과 `aggregate-to-*` label이 없으며, `rules`가 장애 주입에 필요한 동사·리소스로만 되어 있다 (`*` 없음, Secret 없음).
  - RoleBinding은 `orbit-fault` ClusterRole만 묶고, `subjects`는 같은 Application이 만든 장애 주입 ServiceAccount만 가리킨다.

지표 수집(namespace `monitoring`)은 orbit-gitops가 클러스터마다 Prometheus agent와 kube-state-metrics(chart `prometheus-community`)를 둔다. agent는 metric VM으로 remote write하며 수신·방화벽은 [lgtm 문서](lgtm.md#클러스터에서-받는-지표)에 있다.

Fluent Bit의 orbit-gitops #45·#46 공통 값은 namespace `fluent-bit`, ExternalSecret·Secret 이름 `fluent-bit-elasticsearch`, Secret 키 `password`다. 이 플레이북은 namespace와 AppProject 허용 범위를 관리하며 ExternalSecret·Secret 선언은 orbit-gitops에서 관리한다.

### root Application

| 항목 | 값 |
| --- | --- |
| 이름·프로젝트 | `orbit-k3s-root` / `orbit-k3s-root` |
| 소스 | `https://github.com/ORBIT-CLOUD-LABS/orbit-gitops.git`, `main`, `clusters/<클러스터 이름>/apps` (`clusters/ota-main/apps` 등, `argocd_root_path`) |
| 배포 대상 | `argocd` namespace (자식 Application만) |
| Sync | 자동(`enabled: true`), Prune·Self Heal 끔, 실패 시 5회 재시도(5초부터 최대 3분) |
| 삭제 | finalizer 없음. root를 지워도 자식 Application과 그 리소스는 남음 |

orbit-gitops `main`에 그 클러스터의 `clusters/<클러스터 이름>/apps`가 생기기 전에는 root가 "경로 없음" 오류 상태로 남는다. 정상이며, 경로가 생기면 자동 Sync가 알아서 읽는다. 경로에 자식 Application을 올리면 바로 배포가 시작되므로 그 전에 AppProject 허용 범위를 확인한다.

## 실행

astra 개인 계정으로 `ansible/`에서 실행한다 ([개인 계정 문서의 Ansible 실행](personal-accounts.md#ansible-실행)). 먼저 `playbooks/cluster.yml`로 k3s가 설치되어 있어야 한다.

```bash
../scripts/orbit-ssh-cert.sh                                  # SSH 인증서 (8시간)
ansible-playbook playbooks/argocd.yml -K --check --diff       # 미리보기
ansible-playbook playbooks/argocd.yml -K                      # 적용
ansible-playbook playbooks/argocd.yml -K                      # 재실행: changed=0
```

플레이북은 클러스터마다 `-1` server에서 다음 순서로 실행하고, 하나라도 어긋나면 멈춘다. 한 클러스터만 하려면 `--limit ota_main`처럼 클러스터 그룹을 준다.

1. k3s 자동 설치 폴더 확인
2. HelmChart manifest 배치 → HelmChart spec 반영, 최신 Helm release가 원하는 chart 버전·values로 `deployed`인지 확인 (`roles/argocd/files/check-release.py`) → 구성요소 rollout
3. 애드온 namespace와 AppProject 적용 → `default` 잠금과 두 프로젝트 확인 (`/var/lib/rancher/k3s/orbit-argocd/projects.yaml`)
4. root Application 적용 → 프로젝트·소스·Sync 정책 확인 (`/var/lib/rancher/k3s/orbit-argocd/root.yaml`). Sync 상태는 보지 않음

미리보기에서는 파일 변경만 보이고 적용·대기·확인은 건너뛴다.

## 상태 확인과 UI

4개 클러스터를 한 화면에서 보려면 Grafana `https://grafana.orbit-labs.space`의 "[CI/CD] Argo CD 배포 현황" 대시보드를 연다 ([지표](#지표)). 자세한 원인은 아래처럼 그 클러스터에서 kubectl로 본다.

### kubectl로 확인 (기본)

UI 없이 그 클러스터의 server에서 `kubectl`로 확인·조작한다. astra에서는 `KUBECONFIG=~/.kube/orbit-<클러스터 이름>.yaml kubectl ...`로 같은 명령을 쓴다.

```bash
sudo k3s kubectl -n argocd get applications                     # 이름, Sync, Health
sudo k3s kubectl -n argocd get application orbit-k3s-root \
  -o jsonpath='{.status.sync.status} / {.status.health.status}{"\n"}{range .status.conditions[*]}{.type}: {.message}{"\n"}{end}'
sudo k3s kubectl -n argocd get application <이름> -o jsonpath='{range .status.resources[*]}{.kind}/{.name}: {.status} {.health.status}{"\n"}{end}'
sudo k3s kubectl -n argocd get appproject
sudo k3s kubectl -n argocd get pods -o wide
```

### UI (필요할 때만)

UI는 공개하지 않고 기본으로 쓰지 않는다. 필요하면 그 클러스터의 server에서 자기 주소로 port-forward를 잠깐 연다 (예: ota-main-1 `10.10.41.1`).

```bash
sudo k3s kubectl -n argocd port-forward --address 10.10.41.1 svc/argocd-server 8080:443
# 브라우저: https://10.10.41.1:8080 (자체 서명 인증서 경고는 정상). 끝나면 Ctrl+C로 닫음
```

- 열어 둔 동안에는 방화벽이 허용한 곳에서 로그인 화면에 접근할 수 있다. 쓸 때만 연다.
- 클러스터 구역 밖(관리 구역, Tailscale)에서 보려면 방화벽(fw)과 tailnet ACL이 그 주소의 8080을 허용해야 한다.
- `ssh -L` 터널은 쓸 수 없다. 개인 계정 SSH 인증서에 포트 포워딩 권한이 없다 ([개인 계정 문서](personal-accounts.md)).

로그인은 `admin`. 초기 비밀번호는 그 클러스터의 server에서 화면에만 출력한다. 클러스터마다 다르다.

```bash
sudo k3s kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
```

## 지표

chart의 지표 Service는 NodePort 번호를 고정할 수 없어, chart 값은 그대로 두고 Service `argocd-metrics-nodeport`(controller)와 `argocd-repo-server-metrics-nodeport`(repo-server)를 따로 둔다. chart의 NetworkPolicy가 두 지표를 클러스터 안 pod에게만 열어 두므로, 클러스터 밖에서 NodePort로 들어온 요청(Cilium이 `world`로 분류)을 받도록 CiliumNetworkPolicy `argocd-metrics-from-outside`(출발지 `world`, 8082)와 `argocd-repo-server-metrics-from-outside`(출발지 `world`, 8084)를 같은 파일에 둔다. 클러스터 밖에서 이 포트에 닿는 곳은 관측 구역뿐이다. `-1` server의 `/var/lib/rancher/k3s/server/manifests/orbit-argocd-metrics.yaml`을 k3s가 적용한다.

| 항목 | 값 |
| --- | --- |
| 대상 | application controller (`targetPort: metrics`, 8082), repo-server (`targetPort: metrics`, 8084) |
| 포트 | controller NodePort `31082` (`group_vars/all/main.yml`의 `argocd_metrics_nodeport`), repo-server NodePort `31084` (`argocd_repo_metrics_nodeport`). 수집은 클러스터 VIP `10.10.<구역>.100:31082`(job `argocd`), `:31084`(job `argocd-repo-server`) |
| 접근 | 클러스터 구역 밖에서는 관측 구역 VM(metric 등)만 직접 닿고 다른 구역은 방화벽이 막음 ([네트워크 문서](network.md)). 인증 없음. 지표에는 Application 이름, Sync·Health, 공개 저장소 주소만 있음 |
| 주요 지표 | `argocd_app_info` (라벨 `name`, `project`, `sync_status`, `health_status`, `operation`: Sync 진행 중이면 `sync`), `argocd_app_sync_total` (라벨 `phase`), `argocd_git_request_total`·`argocd_git_request_duration_seconds` (라벨 `request_type`: 새 커밋 확인 `ls-remote`, 내려받기 `fetch`) |
| Git 확인 주기 | chart 기본값. controller가 Application마다 120초(`timeout.reconciliation`)에 0~60초 흔들림(`timeout.reconciliation.jitter`)을 더한 간격으로 다시 비교하고, repo-server는 `ls-remote` 결과를 같은 120초 동안 재사용함. 그래서 실제 `ls-remote`는 보통 120~180초마다 한 번이고, 지표에는 실제 요청만 셈. 대시보드의 "다음 Git 확인까지 (예상)"은 180초에서 지난 시간을 뺀 값 |

```bash
sudo k3s kubectl -n argocd get svc argocd-metrics-nodeport argocd-repo-server-metrics-nodeport   # NodePort 31082, 31084
curl -s http://10.10.41.100:31082/metrics | grep -c '^argocd_app_info'            # metric VM에서. Application 수
curl -s http://10.10.41.100:31084/metrics | grep -c '^argocd_git_request_total'   # metric VM에서. 1 이상
```

## 허용 범위 넓히기

orbit-gitops가 chart 렌더링 결과로 필요한 namespace·저장소·리소스 종류를 전달하면 이 레포의 `roles/argocd/defaults/main.yml`을 고치는 PR로 넓힌다.

| 바꿀 것 | 변수 |
| --- | --- |
| 애드온 namespace | `argocd_addons_namespaces` |
| 애드온 chart 저장소 | `argocd_addons_chart_repos` |
| 애드온 클러스터 리소스 종류 | `argocd_addons_cluster_resources` |
| 업무 앱 namespace | 클러스터 `group_vars`의 `argocd_workloads_namespaces` |
| 업무 앱 리소스 종류 | `argocd_workloads_resources` |

허용 범위를 줄일 때는 이미 그 범위로 배포된 자식 Application이 없는지 먼저 확인한다. 범위 밖이 된 리소스는 Sync가 실패한다.

## 업그레이드

1. 새 chart 버전의 릴리스 노트와 values 변경을 확인한다.
2. `argocd_chart_version`을 바꾸고 미리보기 → 적용한다. 플레이북은 새 버전 release가 `deployed`가 되고 rollout이 끝날 때까지 기다린다 (최대 10분).
3. 실패하면 `sudo k3s kubectl -n kube-system logs job/helm-install-argocd`로 설치 작업 로그를 본다. 버전을 되돌리고 다시 실행하면 이전 버전으로 돌아간다.

argocd용 HelmChartConfig를 만들면 그 values가 release에 합쳐져 플레이북의 values 비교가 맞지 않는다. 쓰려면 `check-release.py`도 함께 고친다.

## root 자동 Sync 중지·재개

orbit-gitops에 잘못된 선언이 올라와 배포를 멈춰야 할 때 쓴다. 멈출 클러스터의 server에서 실행한다.

```bash
# 중지
sudo k3s kubectl -n argocd patch application orbit-k3s-root --type merge \
  -p '{"spec":{"syncPolicy":{"automated":{"enabled":false}}}}'
# 재개
sudo k3s kubectl -n argocd patch application orbit-k3s-root --type merge \
  -p '{"spec":{"syncPolicy":{"automated":{"enabled":true}}}}'
```

- root만 멈춘다. 이미 만들어진 자식 Application은 각자의 Sync 정책대로 계속 동작하므로, 자식까지 멈추려면 자식 Application에도 같은 patch를 한다.
- **`playbooks/argocd.yml`을 다시 실행하면 root 자동 Sync가 다시 켜진다** (템플릿이 `enabled: true`를 명시함). 중지 중에는 플레이북을 실행하지 않는다.

## 제거와 복구

### 제거

HelmChart manifest 파일을 지워도 설치된 Argo CD는 지워지지 않는다. 그 클러스터의 `-1` server에서 순서대로 실행한다.

```bash
sudo k3s kubectl -n argocd delete application orbit-k3s-root          # finalizer 없음: 자식은 남음
sudo rm /var/lib/rancher/k3s/server/manifests/orbit-argocd.yaml       # 먼저 지워야 k3s가 HelmChart를 다시 만들지 않음
sudo k3s kubectl -n kube-system delete helmchart argocd               # helm-controller가 helm uninstall 실행
sudo rm -r /var/lib/rancher/k3s/orbit-argocd
```

- chart의 `crds.keep: true`(기본값)로 Argo CD CRD는 남는다. CRD를 지우면 남은 Application·AppProject도 함께 지워진다.
- 자식 Application이 배포한 리소스(ESO 등)는 Argo CD 제거와 상관없이 남는다.

### k3s 재설치 뒤 복구

k3s를 다시 설치하면 Argo CD와 AppProject, root가 모두 사라진다. `cluster.yml` 다음에 `argocd.yml`을 실행하면 같은 설정으로 다시 만들어지고, root가 orbit-gitops를 다시 읽어 자식 Application을 배포한다.

## 적용 기록

아래는 옛 단일 클러스터(polaris + 워커 3대) 기준이다. `jyvnee`가 astra에서 실행하고 공유한 플레이북 출력과 orbit-gitops #45 적용·검증 완료 확인을 기준으로 작성했다. 최초 Argo CD 설치 시점은 이번 기록으로 확정하지 않는다.

| 날짜 | 단계 | 결과 |
| --- | --- | --- |
| 2026-11-10 | 미리보기 (`--check --diff`) | `changed=1`, `failed=0`, `unreachable=0`. projects.yaml에 `fluent-bit` Namespace와 `orbit-k3s-addons`의 해당 namespace 목적지만 추가. HelmChart·root 파일 변경 없음 |
| 2026-11-10 | 적용 | `ok=22`, `changed=2`, `failed=0`, `unreachable=0`. namespace·AppProject 정의 파일과 실제 적용 단계만 변경. 원하는 chart·values의 Helm release 배포 상태, 구성요소 5개 rollout, 파드 5개의 워커 배치, default 잠금·프로젝트 존재, root 프로젝트·소스·자동 Sync 정책 검사 통과 |
| 2026-11-10 | 재실행 | `ok=22`, `changed=0`, `failed=0`, `unreachable=0`, `skipped=0`. 모든 확인 단계 재통과 |
| 2026-11-10 | orbit-gitops #45 연결 검증 | 사용자 확인: #45 적용 완료, ESO의 Vault 연결·비밀값 읽기와 ExternalSecret 동기화 검증 완료. `fluent-bit` namespace 생성·배포 허용 설정과 함께 기록 |

장애 주입 프로젝트 추가(#263). 클러스터 4개(ota-main-1·ota-sub-1·cdn-main-1·cdn-sub-1)에서 `xoruddl`이 개인 계정으로 실행한 출력 기준이다.

| 날짜 | 단계 | 결과 |
| --- | --- | --- |
| 2026-12-17 | 미리보기 (`--check --diff`) | 4대 모두 `ok=10`, `changed=1`, `failed=0`. projects.yaml에 `orbit-k3s-fault-injection` AppProject만 추가 (대상 `kube-system` + ota 클러스터 `ota`, cdn 클러스터 `cdn`). Namespace·기존 프로젝트·HelmChart·root 변경 없음 |
| 2026-12-17 | 적용 | 4대 모두 `ok=18`, `changed=2`, `failed=0`, `unreachable=0`. namespace·AppProject 정의 파일과 적용 단계만 변경. default 잠금·프로젝트 존재(장애 주입 포함), root 프로젝트·소스·Sync 정책 검사 통과 |
| 2026-12-17 | 재실행 | 4대 모두 `ok=18`, `changed=0`, `failed=0`, `skipped=0` |

root의 Sync·Health 상태는 이 플레이북이 검사하지 않는다. orbit-gitops 연결 후 `Synced`·`Healthy` 확인과 허용 범위 밖 리소스 거부 시험을 별도로 기록한다.
