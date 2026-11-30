# Sourced by the check scripts (from the repository root, after their cd):
# the one source of their parallelism. JOBS is how many compiles, models or
# checks run at once; the default is the project's -j4, not the machine's core
# count, since the laptop overheats (W418). JOBS=N tools/x.sh overrides it.
JOBS=${JOBS:-4}
# Seconds a model gets after its timeout's TERM before timeout KILLs it
# (timeout -k). TERM does not always end a process (a native Windows exe under
# MSYS2), and timeout without -k waits for such a process forever (W948).
KILL_GRACE_S=10
