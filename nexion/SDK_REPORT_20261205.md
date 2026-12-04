# 2026-12-05 SDK — 외부 신뢰 순서 기준 갱신 및 불일치 차단

## 기준 및 범위
SDK 최신 기준 bc629d4f7a8ae7d308cc48cd0e553ef265da03d2 (v0.2.0). 브랜치 검색에서 v0.1.0/v0.2.0 확인. ENGINE 최신 기준 4dbf4473c0fb97bd3eaf75fb241e8edb92a1b897, main 58a0b65dc979c36471b02a50c619e6870ac79809, 변경 전후 동일. ENGINE의 기존 미검증 실행 모듈은 채택하지 않았다. git ls-remote는 DNS 실패; 전일 wheel SHA-256 ed2af121ff95dcc95943f824f8afed727e9860d8ac3648df73eb7b4d008ec487 확인 후 추출한 physical_io.py, physical_checkpoint.py, __init__.py의 git hash-object를 원격 blob과 대조했다. 기존 테스트 3개와 pyproject.toml도 원격 조회하여 로컬 blob 일치를 확인했다.

## 실제 구현
신규 TrustedFloorSimulationGate(physical_floor.py). 기존 API를 변경하지 않고 합성 래퍼를 추가하는 방식을 선택했다. 호스트가 같은 장비/범위/정책에 바인딩된 독립적인 read_floor() 및 durable atomic compare-and-set advance_floor(expected,new)를 제공한다. 로컬 HMAC 인증 파일의 순서와 외부 순서가 정확히 일치해야 시작/arm/행동 요청/폴링/피드백을 허용한다. 로컬 저장 후 외부 CAS 성공 및 readback 확인 전에는 모의 행동 제안을 반환하지 않는다. 거부된 명령의 소비 순서도 갱신한다. 저장 실패, CAS 거부, 예외, 거짓 성공 응답, 순서 불일치 시 정지하고 인스턴스 재가동을 잠근다. 명시적 stop은 외부 저장소에 의존하지 않는다. 복구 시 불일치를 자동 수정하지 않는다. 두 저장소를 하나의 트랜잭션으로 취급하지 않는다.

## 실제 실행
Linux / Python 3.13.5 / setuptools 82.0.1.
신규 테스트를 추가하고 구현 전에 실행: ModuleNotFoundError (새 모듈 미구현; 기존 로직 결함 재현으로 간주하지 않음).
python -m unittest discover -s tests -v
신규 7개: Ran 7 tests in 0.029s / OK.
기존 19개 포함: Ran 26 tests in 0.711s / OK.
python -m compileall -q nexion tests: 성공.
신규 테스트: 성공 및 재생 차단, 거부 명령 순서 갱신, CAS 거부/쓰기 실패/거짓 성공/커밋 후 예외, 읽기 실패/외부 값 변경/잘못된 타입, 로컬 교체 전 실패, 교체 후 fsync 실패, 과거 파일 재사용 및 피드백 처리 중 순서 불일치. 외부 기준은 메모리 테스트 더블이며 실제 신뢰 저장소가 아니다. 기존 19개에는 별도 Python 프로세스 로컬 체크포인트 복구 시험 포함.

## 오프라인 패키징
SOURCE_DATE_EPOCH=1767225600 PYTHONHASHSEED=0 PIP_NO_INDEX=1 python -m pip wheel --no-index --no-build-isolation --no-deps -w wheel1 .
build 및 egg-info 삭제 후 wheel2 재빌드, cmp 일치, SHA-256 동일.
nexion_core_sdk-0.2.0-py3-none-any.whl, 6939 bytes
SHA-256 c9f7d5d8f2d65c2f652c1bebbbbbb750ede70dbfc134c9fc3e02b7eea06154df
python -m pip install --no-index --no-deps --target installed wheel1/*.whl
소스 외부 /tmp에서 설치된 physical_floor.py import 확인. PYTHONPATH=설치경로 python -m unittest discover -s 테스트경로 -v: Ran 26 tests in 0.708s / OK. python -m zipfile -t wheel: 성공.
4개 Python 모듈(__init__, physical_io, physical_checkpoint, physical_floor)만 포함한 시험 패키지. 외부 다운로드 및 신규 의존성 없음. 전체 SDK 빌드/성능 벤치마크/제품 배포 검증 아님.

## GitHub 및 무결성
코드 https://github.com/3DPDKR/AI_OS/commit/0a482cdd6d15dcb95284238d3848bf465ab29b17
테스트 https://github.com/3DPDKR/AI_OS/commit/cd5b0d70d9699b7d47e9d0a32bee16ac1ebad465
두 파일 원격 재조회 내용 및 Git blob 일치: 384a005ccdcd28327a93163b21fbf8ecb89c7674, f65c00860e2853a1c55a00d2dc00cea685a5a7f8. 비교 API 신규 파일 2개(225줄 추가, 삭제 0). 테스트 커밋 combined status 등록 없음.
코드 SHA-256 ae48252e6f81c45ce81dc62a841978f9db03b6169e1c0951eabd1edc1c6514b0
테스트 SHA-256 e478f1fd4baad1a761454cf027b70f25ec9b578c4c5383126819f287a01c093d
Drive 공통 규칙 668문단, 백업 659문단 선두 일치, 31번 규칙 유지. sdk 폴더 메타데이터 확인. 미검증 부분 패키지이므로 공용 SDK 배포 등록 보류. 기존 앱, 서명키, 앱 데이터 변경 없음.

## 제한 및 다음
외부 저장소 자체의 실제 내구성, 독립 인증, 롤백 내성, 동시 기록자, 재진입/타임아웃, 호출자 시계 지연, 강제 종료/정전 미검증. 외부 CAS와 로컬 파일 사이의 충돌은 안전 중단/수동 조정 대상으로 처리한다. 단일 기록자·직렬 호출·신뢰 저장소 계약이 전제이고 모의 검토는 실제 운영자 인증이 아니다. 센서 epoch 변경 프로토콜, ROS 2 모의 어댑터, ENGINE 통합 검증, 전체 SDK 빌드/회귀, 독립 모델 평가, 실제 성능/메모리, C/C++·Flutter·Kotlin 및 MCU 이식은 미완료. 다음은 모의 센서 epoch 계약 및 ROS 2 모의 어댑터, 신뢰 저장소와 강제 종료 검증. 실제 장비 연결·구동·구매·정식 배포 없음.
