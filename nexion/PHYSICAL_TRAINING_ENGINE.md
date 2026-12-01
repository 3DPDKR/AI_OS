# NEXION Physical AI Training Engine v0.3.0 experimental

This branch adds both a training/evaluation path and a bounded autonomy runtime.
The training path reads recorded telemetry, blocks stale or replayed evidence,
and evaluates policies on held-out scenarios. `BoundedAutonomyEngine` performs a
real sense-decide-act step through a host-supplied actuator only when armed, a
time-limited authority lease is valid, the action and target are allow-listed,
telemetry is fresh, and speed/command-age limits pass. Any violation activates
E-stop and fails closed.

## Run

```sh
cd nexion
python -m unittest tests.test_physical_training -v
python -m unittest tests.test_physical_runtime -v
python -m unittest discover -s tests -p 'test_physical_training.py' -v
```

## Integration boundary

Digital twins and robot middleware should export timestamped, monotonic telemetry.
An actuator adapter can execute bounded commands in HIL or a supervised field
session. This branch includes only `InMemoryActuator`; a hardware-specific adapter
must be independently implemented and reviewed. Field use still requires device
authentication, a physical E-stop, collision protection and independent safety
validation.
