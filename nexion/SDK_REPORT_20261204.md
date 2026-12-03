# 2026-12-04 SDK — 피지컬 AI 인증 순서 저장 및 프로세스 간 복구

기준 SDK: 1338d88b7ce5f3319a240c424e6a73871be8510c. SDK 브랜치 검색 결과 v0.1.0 및 v0.2.0 확인. ENGINE 최신 기준 4dbf4473c0fb97bd3eaf75fb241e8edb92a1b897 (변경 없음; 기존 안전성 결함이 있는 실행 모듈 채택 보류). 직접 git ls-remote DNS 실패. 연결 도구에서 확보한 physical_io.py, 기존 테스트 2개, __init__.py, pyproject.toml의 로컬 git hash-object가 원격 blob과 모두 일치.

## 구현 및 범위
기존 SimulationGate에서 새 인스턴스에 순서값을 주입하지 않으면 같은 sequence=7 요청을 두 번 PROPOSED로 반환하는 현상을 실제 재현. 이는 기존 모듈의 문서화된 영속 저장 한계다. 신규 physical_checkpoint.py의 PersistentSimulationGate는 기존 게이트를 합성하고, 적응형 체크포인트와 독립된 HMAC 도메인 및 파일 형식을 선택했다. 32바이트 이상 외부 키, 앱/장비/속도/시간 정책 바인딩, 16KiB 파일 읽기 한도, 중복 JSON 멤버 거부. 명시적 최초 생성만 허용하고 기존 파일을 덮어쓰지 않는다. 소비 순서(거부된 명령 포함)를 임시 파일에 기록하고 fsync, 원자적 교체, POSIX 디렉터리 fsync까지 완료한 후 모의 행동 제안을 반환한다. 저장 오류 시 제안을 반환하지 않고 정지 및 재가동 금지 상태로 잠근다. 신규 프로세스에서 인증된 상태를 읽더라도 기본 정지이며 명시적 검토가 필요하다.
외부 신뢰 가능한 min_sequence의 제공과 유지가 필수이며 라이브러리가 외부 기준값을 갱신하지 않는다. 호스트는 제안 전달 전 신뢰 기준값을 갱신해야 한다. HMAC은 암호화나 자체 롤백 방지 수단이 아니다. 단일 호출자/단일 기록자, 안전한 키·경로 관리 전제. 센서 epoch 재설정, 저장소 동시 접근, 강제 종료/정전 및 Windows 파일 내구성, 인증된 운영자 승인, ROS 2와 장비 연동은 미검증. 기존 적응형 상태 파일과 별도이며 통합 원자적 저장 미구현.

## 실제 검증
Linux Python 3.13.5. 신규 테스트 7개 + 원격 blob 일치하는 기존 회귀 테스트 12개.
python -m unittest discover -s tests -v
Ran 19 tests in 0.744s
OK
python -m compileall -q nexion tests: 성공.
신규 테스트: 명시적 초기화/기존 파일 보존, 별도 Python 프로세스의 순서 7 복구·재입력 차단·순서 8 제안·이전 UUID 피드백 거부, 키/범위/정책 불일치 및 위변조·외부 floor 기준 롤백 거부, 거부 명령 순서 저장, 교체 전 실패(기존 파일 보존/제안 미반환/잠금), 교체 후 디렉터리 동기화 실패(제안 미반환/잠금/재조회), 잘못된 키·floor·파일 거부. 프로세스 재시험은 부모에서 생성 후 자식 프로세스에서 순차 접근이며 실제 강제 종료 시험 아님.

SOURCE_DATE_EPOCH=1767225600 PYTHONHASHSEED=0 PIP_NO_INDEX=1 python -m pip wheel --no-index --no-build-isolation --no-deps -w wheel1 .
build/egg-info 삭제 후 wheel2로 재빌드, cmp 일치.
Wheel: nexion_core_sdk-0.2.0-py3-none-any.whl, 5581 bytes, SHA-256 ed2af121ff95dcc95943f824f8afed727e9860d8ac3648df73eb7b4d008ec487.
python -m pip install --no-index --no-deps --target installed wheel1/*.whl
소스 외부 /tmp에서 설치 경로 import 확인, PYTHONPATH=설치경로 python -m unittest discover -s 테스트경로 -v
Ran 19 tests in 0.840s
OK
부분 패키지(physical_io.py, physical_checkpoint.py, __init__.py)이며 전체 SDK 또는 제품 성능 벤치마크 아님. 외부 다운로드 없음.
코드 SHA-256 31dcdb59be7dd8473c2b2aeb7e4f25290fa4f3867e37a08e26df1429ff9c40da
테스트 SHA-256 0d5b3760dddb7d1eaf122cb6a93dde773fad3849cef23e81d8fb1d85db024580
코드 커밋 https://github.com/3DPDKR/AI_OS/commit/4788055420960d16c387816ab16cd6b268703cd2
테스트 커밋 https://github.com/3DPDKR/AI_OS/commit/ecf60a2544c4c42481c2c86f1a39946703441ca8
원격 blob c43448dd0942af7b1e9e7f47374672204944976b 및 ba2ccfe2198fb5b8b57806e1b29aeb43253f37fb 일치. 비교 API 신규 2파일 301줄 추가 0줄 삭제. 테스트 커밋 combined status 없음. main/ENGINE 변경 없음.
Drive 공통 규칙 668문단, 백업 659문단 선두 전체 일치, 31번 규칙 유지, sdk 폴더 메타데이터 확인. 정식 배포 등록 보류. 기존 문서/서명키/앱 데이터 수정 없음.

## 다음 작업
외부 신뢰 순서 기준 갱신 계약 및 sensor epoch 정의, 강제 종료/동시 기록 실패 시험, ROS 2 모의 어댑터 및 ENGINE 안전성 통합 검증, 전체 SDK 패키징/회귀, 성능·메모리 실측. 실제 장비 연결·구동·구매·정식 배포 없음.
