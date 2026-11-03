# PeekMemo

화면 가장자리에 접어 두고 필요할 때 빠르게 꺼내 쓰는 오프라인 메모·체크리스트 앱입니다. 검색, 메모 색상, 테마와 JSON 백업·복원을 지원합니다. 로그인이나 동기화 서버 없이 사용하며 Windows·Linux 설치 방법은 아래를 참고하세요. 전역 단축키와 도킹 동작은 데스크톱 환경에 따라 달라질 수 있습니다.

## 주요 기능

- 기본 300×420px 패널, 좌우 도킹, 호버/클릭/`Ctrl+Alt+M`으로 펼치기
- 700ms 자동 숨김, 핀 고정, `Esc`/`Ctrl+W` 즉시 접기
- 일반 메모와 체크리스트를 각각 보존하는 형식 전환
- 제목·본문 즉시 검색, 세 가지 정렬, 고정 메모 우선 표시
- 체크 항목 추가·수정·완료·삭제·드래그 정렬
- 라이트·다크·시스템 테마, 여섯 메모 색상, 투명도와 크기 설정
- UUID 기반 JSON 내보내기, 덮어쓰기 복원, 병합 복원
- SQLite WAL, 순차 마이그레이션, 손상 DB 보존 복구, 회전 로그
- 트레이가 없는 환경에서도 설정 화면의 **앱 종료**로 명시적 종료

## Windows에서 개발 및 실행

PowerShell에서 다음 명령을 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

개발 의존성과 테스트는 다음과 같습니다.

```powershell
python -m pip install -r requirements-dev.txt
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest -q
```

## Debian / ChromeOS Linux 설치

ChromeOS에서는 설정의 **개발자 → Linux 개발 환경**을 먼저 활성화합니다. 이 기능은 기기 모델이나 학교·조직 관리자 정책에 따라 제공되지 않을 수 있습니다. Linux 터미널에서 다음을 실행합니다. `requirements.txt`와 `app.py`는 PeekMemo 프로젝트 폴더에 있으므로, 저장소를 받은 뒤 반드시 해당 폴더로 이동해야 합니다.

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip fonts-noto-cjk libegl1 libgl1 libxkbcommon0 \
  libxcb-cursor0 libxcb-xinerama0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-render-util0
git clone https://github.com/baecha-samcha/peek-memo.git
cd peek-memo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

이미 소스 코드를 내려받았다면 `git clone`은 다시 실행하지 말고, `cd`로 `requirements.txt`와 `app.py`가 있는 기존 프로젝트 폴더에 들어간 뒤 `python3 -m venv .venv`부터 실행합니다. 현재 위치는 `pwd`, 파일 존재 여부는 `ls`로 확인할 수 있습니다.

`sudo apt update` 중 서드파티 저장소(예: Brave)의 공개키 오류나 ChromeOS 저장소의 일시적인 TLS 경고가 표시되더라도, 위 필수 패키지가 정상 설치되었다면 PeekMemo의 Python 파일을 찾지 못하는 오류와는 별개입니다. 해당 경고가 계속되면 문제가 난 저장소의 키 또는 네트워크 설정을 별도로 복구해야 합니다.

Wayland 세션에서 Qt가 시작되지 않으면 XWayland 경로를 시도할 수 있습니다.

```bash
QT_QPA_PLATFORM=xcb python app.py
```

## Linux 실행 파일 빌드

PyInstaller는 대상 운영체제 안에서 빌드해야 합니다. Windows에서 Linux 실행 파일을 교차 빌드할 수 없으므로 Debian/ChromeOS Linux 터미널에서 빌드합니다.

```bash
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m PyInstaller --clean --noconfirm peekmemo.spec
./dist/peekmemo
```

배포 대상과 동일하거나 더 오래된 Debian 환경에서 빌드하는 편이 라이브러리 호환성에 유리합니다.

Windows 실행 파일은 Windows PowerShell에서 같은 spec으로 빌드합니다.

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --clean --noconfirm peekmemo.spec
Start-Process .\dist\peekmemo.exe
```

## 사용법

앱은 처음 실행하면 주 모니터의 오른쪽에 접힌 상태로 시작합니다. 얇은 탭 위에 포인터를 올리거나 전역 단축키 `Ctrl+Alt+M`을 누르면 열립니다. 헤더의 빈 영역을 세로로 드래그한 뒤 놓으면 포인터에 가까운 모니터의 왼쪽 또는 오른쪽에 다시 도킹됩니다.

메모 형식을 전환할 때 다음 중 하나를 선택합니다.

- **내용 유지**: 일반 본문과 체크리스트를 각각 그대로 둔 채 표시 형식만 변경합니다.
- **현재 내용을 변환**: 일반 본문의 비어 있지 않은 각 줄을 체크 항목으로 만들거나, 체크 항목을 순서대로 본문 줄로 만듭니다. 대상 형식의 기존 내용은 교체됩니다.
- **취소**: 전환하지 않습니다.

입력은 300ms 뒤 자동 저장됩니다. 메모 이동, 형식 전환, `Ctrl+S`, 앱 종료 시에는 대기 중인 입력을 즉시 저장합니다. 목록 자체에 키보드 포커스가 있을 때만 `Delete`가 메모 삭제로 동작하며 텍스트 입력 중에는 일반 편집 키로 유지됩니다.

## 백업과 복원

설정에서 JSON 백업을 내보낼 수 있습니다. 백업에는 형식 버전, 생성 시각, 설정, UUID를 포함한 메모와 체크 항목이 들어갑니다.

- **백업 복원**: 현재 메모와 설정을 백업 상태로 교체합니다.
- **백업 병합**: UUID가 같은 메모는 백업 내용으로 교체하고 새 UUID는 추가합니다. 현재에만 있는 메모와 현재 설정은 유지합니다.

복원 직전에 현재 DB의 타임스탬프 사본을 자동 생성하며, 복원 작업 전체는 하나의 트랜잭션으로 처리됩니다.
입력 JSON은 UUID, 시간대가 포함된 ISO 시각, boolean 타입, 허용된 모드·색상, 0부터 연속된 체크 항목 순서를 엄격하게 검사합니다. 일부만 올바른 파일도 DB에는 전혀 적용되지 않습니다.

## 데이터 위치

Linux에서는 XDG 환경 변수를 우선합니다.

- DB: `$XDG_DATA_HOME/peekmemo/peekmemo.db` (기본 `~/.local/share/peekmemo/peekmemo.db`)
- 로그: `$XDG_STATE_HOME/peekmemo/peekmemo.log` (기본 `~/.local/state/peekmemo/peekmemo.log`)
- 자동 실행: `$XDG_CONFIG_HOME/autostart/peekmemo.desktop` (기본 `~/.config/autostart/peekmemo.desktop`)

Windows에서는 `platformdirs`가 정한 로컬 사용자 데이터·상태 폴더를 사용합니다.

## 자동 실행

Linux 설정 화면에서 자동 실행을 켜면 현재 실행 명령을 반영한 `peekmemo.desktop`을 원자적으로 생성합니다. 패키지 위치를 옮겼다면 옵션을 껐다가 다시 켜십시오. 자동 실행 파일 생성 실패는 앱 실행을 막지 않습니다. Windows에서는 보안을 위해 자동 등록을 수정하지 않으며, 필요하면 Windows의 시작프로그램 폴더에 직접 바로가기를 추가합니다.

## 알려진 환경 제한과 문제 해결

- 전역 단축키는 `pynput`을 사용합니다. Wayland, XWayland, 데스크톱 권한 정책에 따라 등록이 차단될 수 있으며 이때 설정 화면에 이유가 표시됩니다. 패널과 트레이 메뉴는 계속 사용할 수 있습니다.
- 시스템 트레이가 없는 Linux 데스크톱에서는 트레이 아이콘을 만들지 않습니다. 설정의 **앱 종료**를 사용하십시오.
- 일부 Wayland 창 관리자는 화면 밖 창 위치를 보정합니다. 기본 **자동** 도킹은 이를 감지하면 위치 이동 대신 창 크기 변경 방식으로 전환합니다. 설정에서 방식을 강제로 선택할 수도 있습니다.
- 모니터가 제거되거나 해상도가 바뀌면 저장된 y 위치를 사용 가능한 화면 안으로 보정합니다. 저장된 모니터가 없으면 현재/주 모니터로 이동합니다.
- DB 무결성 검사에 실패하면 원본을 덮어쓰지 않고 손상 사본을 만든 후 새 DB를 만들거나 종료할 수 있습니다.
- 로그는 `peekmemo.log`와 최대 3개의 회전 파일에 기록됩니다.

데이터 복구가 필요할 때는 먼저 앱을 완전히 종료하고 데이터 폴더의 `peekmemo.db`, `peekmemo.db-wal`, `peekmemo.db-shm`을 함께 별도 폴더에 복사하십시오. 복원 직전 자동 사본은 같은 폴더의 `peekmemo.pre-restore-날짜.db` 형식으로 남습니다. 자동 복구가 만든 `peekmemo.corrupt-날짜.db`는 원본 보존본이므로 삭제하지 말고, 정상 JSON 백업이 있다면 새 DB를 만든 뒤 설정의 **백업 복원**을 사용하십시오.

실제 Chromebook에서는 다음을 마지막으로 확인합니다. 이 동작들은 ChromeOS 버전과 관리자 정책의 영향을 받습니다.

- Linux 컨테이너를 시작한 직후와 절전 복귀 후 패널 도킹·호버가 동작하는지
- 내부 화면과 외부 모니터 사이 이동, 외부 모니터 분리, 해상도 변경 후 패널이 화면 안에 남는지
- 트레이 아이콘 제공 여부와 트레이가 없을 때 창 닫기/설정의 **앱 종료**가 정상 종료하는지
- `Ctrl+Alt+M` 상태가 설정에 정확히 표시되는지
- 로그인 자동 실행과 실행 파일을 옮긴 뒤 자동 실행 재등록이 동작하는지
- Wayland 기본 실행 및 `QT_QPA_PLATFORM=xcb` fallback이 각각 동작하는지

## 프로젝트 구조

```text
app.py                     앱 생성, 로깅, 서비스 연결
peekmemo/
  backup.py                JSON 검증·백업·트랜잭션 복원
  database.py              SQLite 연결·마이그레이션·무결성
  docking.py               좌표 순수 함수·도킹 상태 머신
  hotkey.py                선택적 전역 단축키
  models.py                공개 타입·설정 검증
  paths.py                 XDG/platformdirs 경로
  platform.py              Linux 자동 실행
  repositories.py          메모·설정 저장소, 검색·정렬
  theme.py                 테마와 색상 토큰
  ui_common.py             헤더·공용 버튼
  ui_list.py               목록·선택·카드 UI
  ui_editor.py             편집·색상·체크리스트 UI
  ui_settings.py           설정·백업 UI
  widgets.py               메인 창과 기존 공개 UI 진입점
tests/                     단위·UI·저장·복원 테스트
peekmemo.spec              Linux/Windows PyInstaller 설정
```
