# 2026-12-02 SDK — Physical AI simulation boundary

Base SDK: 559f9c883e1c59c7c81d8f39a9f9ec02a1e157f9.
ENGINE reference: 4dbf4473c0fb97bd3eaf75fb241e8edb92a1b897.
This is an experimental simulation-only I/O contract, not a robot controller.

## Actual verification
Linux, Python 3.13.5, setuptools 82.0.1, pip 25.1.1.
Direct git ls-remote failed DNS; source files retrieved via authenticated GitHub connector and the copied ENGINE source Git blob hashes matched:
physical_training.py 6c0d85ae30e910262284d78b788d1aad8f080b1d;
physical_runtime.py cac22e7694b8ca1b0a5977b9a67455f4a080dd54.
The ENGINE in-memory actuator accepted a future telemetry timestamp, failed health, and a NaN speed limit (three separate reproductions, one recorded memory command each). No hardware actions. Do not import its runtime as a safety gate yet.
New SDK gate is independent, accepts ENGINE-shaped plain dictionaries. Actual integration smoke: ENGINE TelemetryFrame + PhysicalTrainingEngine.evaluate proposal + ActionCommand converted with dataclasses.asdict -> SDK PROPOSED -> ACKNOWLEDGED; zero physical commands. One synthetic scenario, not an independent model performance evaluation.

New test module failed import before implementation. After implementation:
python -m unittest discover -s tests -v
Ran 8 tests in 0.001s
OK
python -m compileall -q nexion tests: success.
Test scope: only new test module in extracted subset; not whole SDK.
Subset wheel (only physical_io.py and original __init__.py with original pyproject.toml): SOURCE_DATE_EPOCH=1796083200 python -m pip wheel --no-index --no-build-isolation --no-deps -w wheel1 .
Repeat into wheel2 and cmp: identical, 3092 bytes.
SHA-256 f612b1f92bd23dd38c95a5696acacb1ecca28092006bc71621fbf907d923b753
Offline installation with python -m pip install --no-index --no-deps --target installed wheel1/*.whl; outside source directory, installed package 8/8 tests passed (0.001s).
Source SHA-256 707923771694948d16d2b8e0cfe02a0638f2afa89fe962189366506fa7d3a5d5
Test SHA-256 467df3c699981534d76f63f6f63340e34ba7a157a9b584012936ea6ba1e206da

## Limits / next
Single unit, single caller; simulated MOVE only; caller assertions not authenticated approval. Session-local sequence and request ID, host polling required. No independent watchdog, hardware E-stop, ROS 2 adapter, multi-unit integration, persistent replay prevention, or real equipment support. No performance benchmark or whole SDK CI. Partial wheel must not be deployed or registered as a production release. Next: reproduce entire SDK tests, integrate checkpoint-backed recovery/session identity and mock ROS 2 adapter with deterministic tests; separately fix ENGINE findings in its own research track.
