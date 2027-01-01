<div align="center">

# orbit-infrastructure

ORBIT의 인프라를 코드로 관리하는 저장소입니다.<br>
온프레미스 물리 호스트 6대와 VM 24대는 Ansible로, AWS 네트워크와 저장소는 Terraform으로 구성합니다.<br>
클러스터 안에 배포하는 애플리케이션은 [orbit-gitops](https://github.com/ORBIT-CLOUD-LABS/orbit-gitops)에서 관리합니다.

[구조](#구조) | [주요 구성](#주요-구성) | [장애 발생 시 전환](#장애-발생-시-전환) | [플레이북](#플레이북) | [Ansible 실행](#ansible-실행) | [Terraform 실행](#terraform-실행) | [비밀값](#비밀값) | [검증](#검증) | [문서](#문서)

</div>

## 구조

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.svg">
  <img src="docs/images/overview-light.svg" alt="온프레미스 물리 호스트 6대에 방화벽, 리버스 프록시, Vault, 관측 서버, k3s 클러스터 4개가 VM 24대로 배치되고, 방화벽이 AWS의 VPN 게이트웨이를 거쳐 RDS와 S3에 연결되는 구조" width="880">
</picture>

온프레미스는 역할별로 네트워크 구역을 나누고, 구역 사이 통신은 방화벽 쌍을 통과합니다.
호스트와 VM의 로그와 지표 수집은 방화벽을 거치지 않으므로, 방화벽 장애 시에도 수집이 유지됩니다.

```text
ansible/
  inventory/    호스트, VM, 그룹별 변수
  playbooks/    구성 단계별 플레이북 17개
  roles/        플레이북이 사용하는 역할
aws/
  terraform/    VPC, VPN, RDS, S3, IAM
  iam/, s3/     초기 정책 정의 기록
scripts/        SSH 인증서 발급, RDS 접속, AWS 점검
tools/          방화벽 정책 변경 조사를 승인하는 Discord 봇
docs/           구성 요소별 설계와 운영 절차
```

기술: Ansible, Terraform, KVM(libvirt), k3s, Cilium, nftables, keepalived, nginx, strongSwan, HashiCorp Vault

## 주요 구성

| 구성 | 내용 |
| --- | --- |
| VM | 물리 호스트마다 지정된 VM을 KVM으로 생성하고, cloud-init으로 이름과 네트워크를 설정합니다. |
| 방화벽 쌍 | nftables로 구역 사이 통신을 기본 차단하고 필요한 포트만 허용합니다. 전환 시 conntrackd로 기존 연결을 인계합니다. |
| 리버스 프록시 쌍 3개 | 도메인과 TLS, OTA, CDN을 각각 담당합니다. Main 클러스터 무응답 시 Sub로 전환합니다. |
| k3s 클러스터 4개 | 클러스터마다 server 3대와 내장 etcd를 사용하며, Cilium Cluster Mesh로 연결합니다. |
| Argo CD | 클러스터마다 설치하고, orbit-gitops를 읽는 root Application과 배포 허용 범위를 등록합니다. |
| Vault | 비밀값 저장, SSH 인증서 서명, 펌웨어 서명을 담당합니다. 스냅샷을 매일 S3에 업로드합니다. |
| 로그와 지표 | Elasticsearch, Kibana, Prometheus, Alertmanager, Grafana를 클러스터 밖 VM에 설치합니다. |
| 보안 관제 | Wazuh로 공용 계정 SSH 로그인, 방화벽 정책 변경, Vault 비밀값 변경을 탐지해 Discord로 알립니다. |
| AWS | 인터넷에 노출하지 않는 VPC에 RDS를 두고, S3는 인터페이스 엔드포인트로 접근합니다. |

## 장애 발생 시 전환

장비 한 대가 중단되어도 서비스가 유지되도록 방화벽과 리버스 프록시는 두 대씩, 클러스터는 Main과 Sub로 구성합니다.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/failover-dark.svg">
  <img src="docs/images/failover-light.svg" alt="방화벽, 리버스 프록시, 클러스터 노드가 중단되면 대기 장비가 VIP를 인계하고, Main 클러스터가 중단되면 리버스 프록시가 Sub 클러스터로 요청을 보내는 전환 구조" width="880">
</picture>

VIP 전환은 keepalived가, Main과 Sub 사이의 전환은 리버스 프록시의 nginx가 담당합니다. 방화벽은 VIP가 이동할 때마다 VPN이 다시 연결되므로, 복구된 장비로 VIP를 되돌리지 않습니다.

## 플레이북

처음 구성할 때는 아래 순서로 실행합니다.

| 단계 | 플레이북 | 하는 일 |
| --- | --- | --- |
| 1. 네트워크 | `network.yml` | 물리 호스트의 브리지, 주소, 경로, NAT |
| 2. 방화벽 | `vms.yml`, `fw.yml` | 방화벽 VM 생성, 구역 규칙, 게이트웨이 VIP, VPN |
| 3. 나머지 VM | `vms.yml`, `base.yml` | VM 생성, 호스트 이름과 시간대 |
| 4. 접속 | `vault.yml`, `ssh-ca.yml`, `personal-accounts.yml` | Vault, SSH 인증서 로그인, 개인 계정 |
| 5. 관측 | `efk.yml`, `fluent-bit.yml`, `lgtm.yml` | 로그 저장소와 수집, 지표와 알림 |
| 6. 입구 | `reverse-proxy.yml` | 리버스 프록시 쌍 3개 |
| 7. 클러스터 | `cluster.yml`, `argocd.yml` | k3s 클러스터 4개, Argo CD |
| 8. 보안 관제 | `wazuh-central.yml`, `wazuh-agent.yml` | Wazuh Manager와 Agent |
| 9. 부하 시험 | `fault-injection.yml`, `query-access.yml` | 장애 주입 계정, 조회 전용 계정 |

플레이북마다 필요한 계정과 선행 조건은 파일 첫머리의 주석에 있습니다.

## Ansible 실행

관리 호스트인 astra에서 개인 계정으로 실행합니다. 대상 호스트의 로그에 실행한 사람이 남습니다.

```bash
git clone https://github.com/ORBIT-CLOUD-LABS/orbit-infrastructure.git
cd orbit-infrastructure/ansible
ansible-galaxy collection install -r requirements.yml
```

Vault에서 SSH 인증서를 발급받고, 미리보기로 변경 내용을 확인한 뒤 적용합니다. 인증서는 8시간 동안 유효합니다.

```bash
../scripts/orbit-ssh-cert.sh
export VAULT_TOKEN=$(cat ~/.orbit/vault-token)
ansible-playbook playbooks/<이름>.yml -K --check --diff
ansible-playbook playbooks/<이름>.yml -K
unset VAULT_TOKEN
```

Vault를 구성하기 전이거나 [`vault.yml` 변수 파일](#비밀값)이 필요한 `network.yml`, `vms.yml` 등은 자동화용 공용 계정으로 실행합니다. 계정별 구분은 [개인 계정 문서](docs/personal-accounts.md#ansible-실행)에 있습니다.

## Terraform 실행

`aws/terraform/terraform.tfvars.credit.example`을 참고해 `terraform.tfvars`를 작성한 뒤 저장소 루트에서 실행합니다. state는 S3에 저장합니다.

```bash
terraform -chdir=aws/terraform init
terraform -chdir=aws/terraform plan
terraform -chdir=aws/terraform apply
```

## 비밀값

비밀값은 저장소에 커밋하지 않고 아래 위치에서 관리합니다.

| 위치 | 내용 |
| --- | --- |
| Vault | 클러스터 join 토큰, 로그와 지표 서버 계정, 애플리케이션 비밀값 |
| `ansible/inventory/group_vars/all/vault.yml` | Vault 구성 전에 필요한 값. ansible-vault로 암호화하며, 형식은 `vault.yml.example`에 있습니다. |
| `aws/terraform/terraform.tfvars` | AWS 계정별 값 |

## 검증

서버에 접속하지 않고 확인할 수 있는 항목입니다.

```bash
# 플레이북 문법 (ansible/)
for p in playbooks/*.yml; do ansible-playbook "$p" --syntax-check; done

# 알림 룰 (ansible/roles/lgtm/)
promtool check rules files/rules/*.yml
promtool test rules tests/*.yml

# Terraform (저장소 루트)
terraform -chdir=aws/terraform init -backend=false
terraform -chdir=aws/terraform fmt -check
terraform -chdir=aws/terraform validate
```

적용 후에는 같은 플레이북을 다시 실행해 `changed=0`인지 확인합니다.

## 문서

| 분류 | 문서 |
| --- | --- |
| 호스트와 네트워크 | [네트워크](docs/network.md), [VM](docs/vms.md), [방화벽](docs/fw.md), [리버스 프록시](docs/reverse-proxy.md) |
| 클러스터 | [k3s](docs/k3s.md), [Argo CD](docs/argocd.md) |
| 접속과 비밀값 | [Vault](docs/vault.md), [개인 계정](docs/personal-accounts.md) |
| 관측 | [로그](docs/efk.md), [지표](docs/lgtm.md), [알림 기준과 대응](docs/alerts.md) |
| 보안 관제 | [Wazuh](docs/wazuh.md), [Wazuh Agent](docs/wazuh-agent.md), [탐지 규칙](docs/wazuh-rules.md) |
| AWS | [AWS 구성](docs/aws.md), [RDS 접속](docs/rds-access.md) |
| 부하 시험 | [장애 주입](docs/fault-injection.md), [분석 조회](docs/query-access.md) |

전체 시스템은 [ORBIT 소개](https://github.com/ORBIT-CLOUD-LABS)에서 확인할 수 있습니다.
