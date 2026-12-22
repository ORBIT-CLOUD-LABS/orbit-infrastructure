# Orbit RDS 접속 가이드 (팀원용)

Dec 10, 2026 · @성아

## 개요

팀원은 본인 PC에서 **AWS IAM 계정으로 로그인 → SSM 터널 → DB 클라이언트** 순서로 private 서브넷의 RDS(`vehicle` DB)에 접속합니다. 처음 한 번은 설치를 포함해 **20\~30분**, 다음부터는 **2\~3분**이면 됩니다.

접속 경로: 내 PC → (IAM 인증) → AWS Systems Manager → admin-jump(`i-01e8581998b3e6629`) → RDS 3306. VPN이나 IP 등록은 필요 없고, **IAM 계정이 있는 사람만** 터널을 열 수 있습니다.

시작 전에 성아에게서 받을 것:

|항목|값|받는 곳|
|-|-|-|
|IAM 사용자명|예: `dohyun`|성아 DM|
|IAM 임시 비밀번호|이 문서에 적지 않음|성아 DM|
|DB 사용자|`vehicle_app`|이 문서|
|DB 비밀번호|이 문서에 적지 않음|팀 Vault|

**이 문서는 누구나 같은 순서로 따라 하면 됩니다.** 명령에 나오는 `<이름>`은 모두 **본인 IAM 사용자명**(예: `dohyun`)으로 바꿔서 입력하세요. 그 밖의 값(계정 `orbit-cloud-labs`, 인스턴스 ID, RDS 주소, 포트, DB 사용자 `vehicle_app`)은 모든 팀원이 같습니다.

## 다운로드·설치 목록

내 PC에 아래 세 가지가 있어야 합니다. 이미 설치돼 있으면 건너뜁니다.

|프로그램|용도|macOS|Windows|Ubuntu|
|-|-|-|-|-|
|AWS CLI v2|AWS 로그인, 터널 명령|[AWSCLIV2.pkg](https://awscli.amazonaws.com/AWSCLIV2.pkg)|[AWSCLIV2.msi](https://awscli.amazonaws.com/AWSCLIV2.msi)|[x86\_64 zip](https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip) · [arm64 zip](https://awscli.amazonaws.com/awscli-exe-linux-aarch64.zip)|
|Session Manager 플러그인|SSM 터널|[Apple silicon pkg](https://s3.amazonaws.com/session-manager-downloads/plugin/latest/mac_arm64/session-manager-plugin.pkg) · [Intel pkg](https://s3.amazonaws.com/session-manager-downloads/plugin/latest/mac/session-manager-plugin.pkg)|[SessionManagerPluginSetup.exe](https://s3.amazonaws.com/session-manager-downloads/plugin/latest/windows/SessionManagerPluginSetup.exe)|[x86\_64 deb](https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb) · [arm64 deb](https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_arm64/session-manager-plugin.deb)|
|DB 클라이언트 (하나만)|DB 조회·작업|[Sequel Ace](https://sequel-ace.com/) 또는 [DBeaver](https://dbeaver.io/download/)|[DBeaver](https://dbeaver.io/download/)|DBeaver 또는 `mysql-client`|

그 밖에 필요한 것: **크롬**(시크릿 창 로그인용). Windows는 프로그램 설치에 **관리자 권한**, Ubuntu는 **sudo 권한**이 필요합니다.

공식 설치 문서: [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) · [Session Manager 플러그인](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)

## 1단계: AWS 콘솔 첫 로그인과 비밀번호 변경

처음 한 번만 합니다. 반드시 **크롬 시크릿 창**(맥 Cmd + Shift + N, 윈도우 `Ctrl + Shift + N`)에서 하세요. 일반 창에 남은 예전 로그인 정보 때문에 실패하는 경우가 많습니다.

1. 주소창에 `https://orbit-cloud-labs.signin.aws.amazon.com/console` 입력
2. **IAM user** 선택 → 계정 `orbit-cloud-labs` / 사용자명 / 임시 비밀번호 (**복사해서 붙여넣기**, 자동완성 쓰지 않기)
3. 새 비밀번호 설정: **14자 이상**, 영문 대문자·소문자·숫자·특수문자 모두 포함, 최근 5개 재사용 불가
4. 콘솔 홈이 보이면 성공

이후 CLI 로그인에는 **3번에서 바꾼 비밀번호**를 씁니다. 임시 비밀번호는 더 이상 쓰지 않습니다.

MFA는 팀원에게 **권장, 필수 아님**입니다(관리자는 필수). 등록하려면 오른쪽 위 계정명 → 보안 자격 증명 → MFA 디바이스 할당. 장치 이름은 **IAM 사용자명과 같게** 하세요. 두 번째 MFA를 추가할 때는 로그아웃 후 **첫 번째 MFA로 다시 로그인한 상태**에서만 됩니다.

## 2단계: 프로그램 설치

### macOS (터미널)

**터미널** 앱(Spotlight에서 `터미널` 검색)을 열고 한 줄씩 실행합니다. `sudo`에서 묻는 비밀번호는 **맥 로그인 비밀번호**이고, 입력해도 화면에 표시되지 않는 게 정상입니다.

```bash
uname -m   # arm64 = Apple silicon(M1~M4), x86_64 = Intel

# AWS CLI v2
cd ~
curl "https://awscli.amazonaws.com/AWSCLIV2.pkg" -o AWSCLIV2.pkg
sudo installer -pkg AWSCLIV2.pkg -target /

# Session Manager 플러그인 (Apple silicon 기준, Intel 맥이면 주소의 mac_arm64 → mac)
curl "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/mac_arm64/session-manager-plugin.pkg" -o session-manager-plugin.pkg
sudo installer -pkg session-manager-plugin.pkg -target /
sudo mkdir -p /usr/local/bin
sudo ln -sf /usr/local/sessionmanagerplugin/bin/session-manager-plugin /usr/local/bin/session-manager-plugin

# 확인: 두 줄 모두 버전이 나오면 끝
aws --version
session-manager-plugin --version
```

Homebrew를 쓰고 있다면 `brew install awscli`와 `brew install --cask session-manager-plugin`으로 설치해도 됩니다.

### Windows (PowerShell)

1. AWS CLI v2 설치 (설치 창이 뜨면 다음 → 설치)

```powershell
msiexec.exe /i https://awscli.amazonaws.com/AWSCLIV2.msi
```

2. Session Manager 플러그인 설치

```powershell
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$f = "$HOME\Downloads\SessionManagerPluginSetup.exe"
Invoke-WebRequest -UseBasicParsing -Uri "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/windows/SessionManagerPluginSetup.exe" -OutFile $f
Get-Item $f | Select-Object Name, Length   # Length가 수 MB여야 정상
Start-Process $f -Wait
```

다운로드가 안 되거나 `지정된 파일을 찾을 수 없습니다`가 나오면, 같은 주소를 크롬에 붙여넣어 받고 더블클릭으로 설치하세요.

3. **PowerShell을 닫고 새로 연 뒤** 확인. 두 줄 모두 버전이 나오면 끝입니다.

```powershell
aws --version
session-manager-plugin --version
```

### Ubuntu (터미널)

먼저 `uname -m`으로 CPU를 확인합니다. `x86_64`면 아래 그대로, `aarch64`면 주소의 `x86_64`·`ubuntu_64bit`를 `aarch64`·`ubuntu_arm64`로 바꿉니다. 주소가 줄바꿈으로 깨지지 않도록 변수에 넣어서 받습니다.

```bash
cd ~
sudo apt update && sudo apt install -y unzip curl
U=https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip
curl -fSL "$U" -o awscliv2.zip && unzip -oq awscliv2.zip && sudo ./aws/install --update
U=https://s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb
curl -fSL "$U" -o ssm.deb && sudo dpkg -i ssm.deb
aws --version
session-manager-plugin --version
```

다운로드가 `AccessDenied`로 실패하면 같은 주소를 브라우저에서 열어 받은 뒤 그 파일로 설치하세요.

## 3단계: CLI 로그인과 터널 열기

`<이름>`에는 본인 IAM 사용자명을 넣습니다. 다른 AWS 설정과 섞이지 않게 **이름으로 된 프로필**을 씁니다.

**① 로그인**

```powershell
aws login --remote --profile <이름> --region ap-northeast-2
```

1. 출력된 URL을 복사 → **새 시크릿 창**에 붙여넣기 (한 줄로 이어져 있는지 확인)
2. `orbit-cloud-labs` / 사용자명 / **1단계에서 바꾼 비밀번호** → 바로 로그인 (링크는 일회용이고 몇 분 뒤 만료). MFA를 등록한 사람은 이어서 MFA(패스키 또는 인증 앱 코드)까지 입력
3. 화면에 나온 **인증 코드**를 터미널에 붙여넣고 Enter

로그인 직후 **리전을 프로필에 저장**합니다(처음 한 번만). 안 하면 `No region is set for profile` 에러가 납니다.

```powershell
aws configure set region ap-northeast-2 --profile <이름>
```

로그인할 때 주의할 점:

* 브라우저에 **다른 AWS 계정(개인 계정, 다른 사람 계정)**으로 로그인돼 있으면, `aws login`이 그 계정을 그대로 가져갑니다. ② 확인에서 **본인 이름이 아니면** `aws logout --profile <이름>` 후, AWS에 로그인한 적 없는 브라우저(크롬 **게스트** 창 등)에서 다시 합니다.
* 로그인 화면에서 **Windows 보안(PIN) 창이 뜨면 취소**하고 IAM user로 직접 입력합니다. 그 PC에 저장된 다른 사람의 패스키일 수 있습니다.
* 링크는 **일회용**입니다. 실패하면 `Ctrl + C`로 멈추고 `aws login`을 처음부터 다시 실행해 **새 링크**를 받습니다.
* 이후 모든 명령에는 **`--profile <이름>`을 붙여야** 합니다. 빼면 `Unable to locate credentials`가 납니다.

**② 확인**: `arn:aws:iam::262501350099:user/<이름>`이 나오면 성공입니다.

```powershell
aws sts get-caller-identity --profile <이름> --query Arn --output text
```

**③ 터널 열기 (Windows PowerShell)**: 이 창은 DB 작업이 끝날 때까지 닫지 않습니다.

긴 한 줄을 붙여넣다 주소가 깨지거나 `--target`이 잘리는 일이 많아서, **짧은 줄로 나눠** 실행합니다. 아래를 **통째로 복사해서 붙여넣으세요** (손으로 고치지 마세요).

```powershell
$json = '{"host":["orbit-vehicle-mysql.c948iykaq3yk.ap-northeast-2.rds.amazonaws.com"],"portNumber":["3306"],"localPortNumber":["13306"]}'
Set-Content -Encoding ascii -Path $env:TEMP\params.json -Value $json
Select-String -Path $env:TEMP\params.json -Pattern 'ap-northeast-2\.rds' -Quiet
Select-String -Path $env:TEMP\params.json -Pattern '"portNumber":\["3306"\]' -Quiet
```

마지막 두 줄이 모두 **`True`**여야 합니다. `False`면 붙여넣기가 깨진 것이니 다시 복사합니다. (실제로 `ap-northeast2`처럼 하이픈 하나가 빠져 `no such host`, `portNumber`가 빠져 엉뚱한 80번 포트로 연결되는 일이 있었습니다.)

```powershell
$T = "i-01e8581998b3e6629"
$D = "AWS-StartPortForwardingSessionToRemoteHost"
$P = "file://$env:TEMP\params.json"
aws ssm start-session --profile <이름> --region ap-northeast-2 --target $T --document-name $D --parameters $P
```

**③ 터널 열기 (macOS, Ubuntu)**

```bash
aws ssm start-session --profile <이름> --region ap-northeast-2 \
  --target i-01e8581998b3e6629 \
  --document-name AWS-StartPortForwardingSessionToRemoteHost \
  --parameters '{"host":["orbit-vehicle-mysql.c948iykaq3yk.ap-northeast-2.rds.amazonaws.com"],"portNumber":["3306"],"localPortNumber":["13306"]}'
```

`Waiting for connections...`가 뜨면 터널이 열린 것입니다. Windows에서 `connect.ps1`을 받았다면 ①\~③ 대신 `powershell -ExecutionPolicy Bypass -File .\connect.ps1 -AwsProfile <이름>` 한 줄로 해도 됩니다.

## 4단계: DB 클라이언트 접속

터널 창을 열어 둔 채로, DB 클라이언트에서 아래 값으로 접속합니다. RDS가 TLS 연결을 쓰도록 설정돼 있으니 **SSL을 켜 두세요.**

|항목|값|
|-|-|
|호스트|`127.0.0.1`|
|포트|`13306`|
|사용자|`vehicle_app`|
|비밀번호|팀 Vault|
|DB|`vehicle`|
|SSL|**켜기**|

**Sequel Ace** (macOS, 무료): 앱 실행 → **Standard** 탭 → Host `127.0.0.1`, Username `vehicle_app`, Password 팀 Vault, Database `vehicle`, Port `13306` → **`Require SSL` 체크** → Connect. 맥에서는 Sequel Ace나 아래 DBeaver 중 편한 걸 씁니다.

**DBeaver** (Windows 기본 · macOS · Ubuntu, 무료 Community판)

설치는 셋 중 하나로 합니다.

* 설치판: [dbeaver.io/download](https://dbeaver.io/download/)에서 *Windows (installer)* 받아 실행
* **관리자 권한이 없는 PC(실습실 등)**: 같은 페이지의 *Windows (zip)* → 압축 풀고 `dbeaver.exe` 바로 실행
* PowerShell: `winget install dbeaver.dbeaver`

접속 설정 (터널 창은 **켜 둔 채로**, 터널 창에 `Waiting for connections...`가 떠 있어야 함):

1. 메뉴 **데이터베이스 → 새 데이터베이스 연결** (`Ctrl + Shift + N`) → **MySQL** → 다음
2. **메인** 탭 맨 위 **연결 방식**을 **URL**로 바꾸고 아래를 그대로 붙여넣기 (탭을 찾아 SSL·드라이버 속성을 따로 설정할 필요 없음):

```
jdbc:mysql://127.0.0.1:13306/vehicle?sslMode=REQUIRED&allowPublicKeyRetrieval=true
```

3. 사용자명 **`vehicle_app`** (Windows 사용자명이 자동으로 들어가 있으면 지우고 입력), 비밀번호 팀 Vault
4. **연결 테스트** → 드라이버를 내려받겠냐고 물으면 **다운로드** → 연결됨 → **완료**
5. **반드시 확인**: 연결 우클릭 → SQL 편집기 → 새 SQL 스크립트에서 실행 (`Ctrl + Enter`)

```sql
SELECT CURRENT_USER(), @@hostname;
```

`vehicle_app@%` + `ip-10-20-...`이 나오면 성공입니다. **본인 PC 이름(예: `DESKTOP-XXXX`)이나 다른 사용자명이 나오면 실패**입니다. PC에 원래 깔린 MySQL(3306)에 붙은 것이니 URL의 포트가 `13306`인지, 사용자명이 `vehicle_app`인지 고친 뒤 연결을 끊었다 다시 붙으세요.

**Windows 기본은 DBeaver입니다.** HeidiSQL은 권장하지 않습니다. 접속 주소가 `127.0.0.1`이라 SSL을 켜면 `certificate verify failed`, 끄면 `SSL connection is required`로 실패하고, 인증서 검증을 끄는 옵션이 없습니다.

(선택) HeidiSQL을 꼭 써야 한다면:

1. RDS 인증서 받기: 크롬에서 `https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem` 열기 → `Ctrl + S`로 `rds-ca.pem` 저장
2. **관리자 권한 PowerShell**에서 hosts에 한 줄 추가: `Add-Content -Path C:\Windows\System32\drivers\etc\hosts -Value "127.0.0.1 orbit-vehicle-mysql.c948iykaq3yk.ap-northeast-2.rds.amazonaws.com"`
3. HeidiSQL: 호스트 = RDS 주소, 포트 `13306`, 라이브러리 `libmysql…`, SSL 탭에서 `SSL 사용` 체크 + SSL CA 인증서 `rds-ca.pem`
4. 빌린 PC라면 끝난 뒤 hosts에서 그 줄을 지웁니다.

**터미널** (Ubuntu): `mysql -h 127.0.0.1 -P 13306 -u vehicle_app -p --ssl-mode=REQUIRED vehicle`

테이블 목록이 보이면 성공입니다. **그 화면을 캡처해서 성아에게** 보내 주세요.

## 끝낼 때와 다음 접속부터

**끝낼 때**: DB 클라이언트를 닫고, 터널 창에서 `Ctrl + C`.

**다음 접속부터**는 설치와 첫 로그인을 건너뛰고 아래만 합니다.

1. `aws sts get-caller-identity --profile <이름>` → 에러가 나면 로그인이 만료된 것이니 3단계 ① 다시
2. 3단계 ③ 터널 열기
3. DB 클라이언트에서 저장해 둔 세션 열기

**다른 사람 PC를 빌려서 썼다면**, 끝난 뒤 반드시 로그아웃하고 흔적을 지웁니다.

```bash
# macOS, Ubuntu
aws logout --profile <이름>
```

```powershell
aws logout --profile <이름>
Remove-Item $env:TEMP\params.json -ErrorAction SilentlyContinue
```

DB 클라이언트에 저장한 세션(비밀번호 포함)도 삭제하고, 시크릿 창을 닫으세요. 그 PC의 `~\.aws` 폴더는 주인의 설정이 있을 수 있으니 **통째로 지우지 마세요.**

## 자주 나는 에러

막히면 **단계 번호와 에러 화면 캡처**를 성아에게 보내 주세요.

|단계|에러|원인|해결|
|-|-|-|-|
|1|`Authentication failed` (인증 정보가 정확하지 않음)|일반 창의 예전 로그인, 비밀번호 오타, 임시 비밀번호를 다시 입력|시크릿 창, 복사 붙여넣기, **바꾼 비밀번호** 사용|
|1|새 비밀번호 거부|정책 미달|14자 이상, 대·소문자·숫자·특수문자|
|1|MFA 추가 시 `authenticated with an MFA device`|MFA가 이미 있는데 MFA 없이 로그인한 상태|로그아웃 → 기존 MFA로 로그인 → 추가|
|2|`aws` / `session-manager-plugin` 인식 안 됨|설치 후 터미널(PowerShell)을 새로 열지 않음|창을 닫고 새로 열기|
|2|`ssm.deb is not a Debian format archive`|다운로드 실패(주소 깨짐)|변수에 주소를 넣어 다시 받기, 안 되면 브라우저로 받기|
|3|`잘못된 요청` / 400 Bad Request|로그인 링크 재사용 또는 만료|`aws login` 다시 실행 → **새 링크, 새 시크릿 창**|
|3|`Unknown options: ---profile`|붙여넣기 중 대시가 늘어남|`--profile`(대시 두 개)로 직접 입력|
|3|`session has expired` / `ExpiredToken`|로그인 만료|3단계 ① 다시|
|3|`AccessDenied` ... `ssm:StartSession`|IAM 그룹에서 빠짐|성아에게 그룹 확인 요청|
|3|`TargetNotConnected`|admin-jump가 꺼져 있음|성아에게 요청|
|3|`-File` 인수 없음|`connect.ps1`이 현재 폴더에 없음|파일이 있는 폴더로 `cd`, 또는 ①\~③를 직접 실행|
|4|`Access denied for user`|DB 비밀번호 오타 또는 **SSL 꺼짐**|SSL 켜기, 비밀번호 확인|
|4|`Public Key Retrieval is not allowed`|DBeaver 드라이버 설정|`allowPublicKeyRetrieval=true`|
|4|`10061` / Connection refused|터널 창을 닫았거나 터널이 안 열림|3단계 ③ 다시, 창 유지|

**3단계 `aws login`에서 브라우저 로그인 후 권한 거부로 막힘**: IAM 그룹에 `SignInLocalDevelopmentAccess` 정책이 없는 경우입니다. 성아에게 요청하고, 정책이 붙은 뒤에는 `aws login`을 **처음부터 다시** 실행해 새 링크를 받습니다. (`orbit-admins`는 관리자 권한에 이미 포함, orbit-developers에는 2026-12-10에 반영 완료)

**그 밖의 에러**

|단계|에러|원인|해결|
|-|-|-|-|
|2|`지정된 파일을 찾을 수 없습니다` (SSM 플러그인)|다운로드 경로가 깨짐|2단계의 다운로드 폴더 방식 또는 브라우저로 받기|
|3|`updated profile ... to use ...user/<다른 사람>`|브라우저에 다른 AWS 계정이 로그인돼 있음|`aws logout --profile <이름>` → 게스트 창에서 다시|
|3|`No region is set for profile`|프로필에 리전 없음|`aws configure set region ap-northeast-2 --profile <이름>`|
|3|`config profile (<이름>) could not be found` / `Unable to locate credentials`|그 이름으로 로그인 안 함, 또는 `--profile` 빠뜨림|3단계 ①부터, 모든 명령에 `--profile <이름>`|
|3|`the following arguments are required: --target`|긴 명령이 잘림|3단계 ③의 변수 방식으로|
|3|`lookup ... on 10.20.0.2:53: no such host`|RDS 주소 오타 (예: `ap-northeast2`)|`params.json` 다시 만들고 `True` 두 개 확인|
|3|`Connection to destination port failed`|`params.json`의 host·port가 틀림|위와 같음 (`nslookup`의 DNS 서버 IP를 넣으면 안 됨)|
|4|`SSL connection is required`|SSL을 안 켬|DB 클라이언트에서 SSL 켜기|
|4|`certificate verify failed` (HeidiSQL)|HeidiSQL이 `127.0.0.1`에서 인증서 이름을 검증|DBeaver 사용 (4단계)|

Tailscale이 켜져 있어도 보통 상관없지만, 연결이 이상하면 잠깐 끄고 다시 해 보세요.

**터널이 `Starting session`에서 멈추고 `Port 13306 opened`가 안 뜰 때**: 예전에 띄운 터널이 남아 포트를 잡고 있는 경우가 많습니다. 터널 창에서 `Ctrl + C` 후, 새 PowerShell 창에서 **한 줄씩** 실행합니다.

```powershell
Stop-Process -Name session-manager-plugin -Force
```

```powershell
Get-NetTCPConnection -LocalPort 13306
```

두 번째 명령이 "찾을 수 없음"이면 포트가 비어 있는 것입니다. 그다음 3단계 ③ 블록을 새 창에 통째로 다시 붙여넣습니다. 그래도 멈추면 학교·회사 네트워크가 막는 것일 수 있으니 휴대폰 핫스팟으로 바꿔 시도하세요.

## 막혔을 때 먼저 확인할 것

대부분은 AWS 설정 문제가 아니라 **붙여넣기**와 **PC에 남아 있는 것** 때문에 막힙니다. 에러 표를 보기 전에 아래부터 확인하세요.

1. **명령은 손으로 고치지 말고 문서에서 통째로 복사합니다.** 긴 명령이 잘리거나 주소에 오타가 나는 게 가장 흔한 원인입니다. `<이름>`만 바꾸세요.
2. **여러 줄 명령이 이상하게 실패하면 한 줄씩** 붙여넣고 Enter를 누릅니다. 단, 3단계 ③ 블록은 통째로 붙여넣는 용도입니다.
3. **단계마다 확인 출력을 봅니다.**

   * ② 확인: ARN 끝이 **본인 이름**
   * ③ 터널: `True` 두 개 → `Port 13306 opened` → `Waiting for connections...`
   * 4단계: `SELECT CURRENT_USER(), @@hostname;` → `vehicle_app@%`, `ip-10-20-...`
4. **남의 PC나 공용 PC라면** 다른 AWS 계정 세션, 패스키, 원래 깔린 MySQL, 이전에 띄운 터널이 남아 있을 수 있습니다. 크롬 **게스트 창**을 쓰고, Windows PIN 창은 취소하고, DB 접속 확인 쿼리로 PC 이름이 안 나오는지 꼭 봅니다.
5. **Tailscale이나 학교 네트워크는 상관없습니다.** 이 경로는 인터넷(443)만 되면 됩니다.
6. 그래도 안 되면 **단계 번호 + 에러 화면 캡처**를 성아에게 보내 주세요.

## 지켜야 할 규칙

* **비밀번호는 노션·단톡방에 올리지 않기.** IAM 비밀번호는 DM으로만 받고, DB 비밀번호는 팀 Vault에서만 확인합니다.
* **`vehicle_app`은 마스터 계정이자 서버가 쓰는 계정입니다.** DB 전체 권한이 있으니 테이블 삭제·구조 변경·운영 데이터 수정 전에는 반드시 팀에 공유합니다. 비밀번호를 바꾸면 서버가 멈추니 **절대 변경하지 않습니다.**
* **액세스 키를 Git에 올리지 않기.** CLI용 액세스 키를 만들었다면 `.env`, `credentials`, `*.tfvars`를 `.gitignore`에 넣습니다. 노출되면 즉시 보안 자격 증명에서 비활성화하고 성아에게 알립니다.
* **root 계정으로 로그인하지 않기.** 모든 작업은 본인 IAM 계정으로 합니다.
* **터널은 쓰는 동안만 열기.** 작업이 끝나면 `Ctrl + C`로 닫습니다.
