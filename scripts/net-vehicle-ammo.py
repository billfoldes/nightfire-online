"""Three Driving.xbe clients: one passenger empties a slot, two seats keep theirs.

Use the driving harness from scripts/smoke.sh and a fresh mission's launch disk:
  NF_LEVEL=9000002 NF_SKIP_TUTORIAL=0 bash scripts/harness.sh 45 scripts/pad/level.txt
  unshare -Urn bash -c 'ip link set lo up && python3 scripts/net-vehicle-ammo.py .local/run/1/hdd'
Use --shared for the original scaled pool. The guest setting deliberately opposes the host's.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hdd", type=Path)
    parser.add_argument("--shared", action="store_true")
    args = parser.parse_args()
    if [name for _, name in socket.if_nameindex()] != ["lo"]:
        parser.error("run in an isolated network namespace with loopback only (see script header)")
    if not (args.hdd / "launch.bin").is_file():
        parser.error("expected a Deep Descent launch disk")
    root = Path(__file__).resolve().parents[1]
    run = Path(tempfile.mkdtemp(dir=root / ".local", prefix="vehicle-ammo-"))
    print(f"Vehicle ammo logs: {run}", flush=True)
    clients = []
    try:
        for i in (1, 2, 3):
            folder = run / str(i)
            folder.mkdir()
            shutil.copytree(args.hdd, folder / ("hdd" if i == 1 else f"hdd{i}"))
            pad = folder / "pad.txt"
            pad.write_text("720 RT 5500\n" if i == 2 else "\n")
            env = dict(os.environ, INSTANCE=str(i), SCRIPT=str(pad), NF_AMMO_TRACE="1",
                       NF_NET="host" if i == 1 else "join,127.0.0.1", NF_NET_PORT="26595",
                       NF_NET_PLAYERS="3", NF_NET_WAIT="30", NF_NET_DELAY="3",
                       NF_NET_VEHICLE_AMMO=str(int(args.shared if i == 1 else not args.shared)))
            with (folder / "run.out").open("w") as out:
                clients.append(subprocess.Popen([root / ".local/harness_next/driving", root / "assets"],
                                                 env=env, cwd=folder, stdout=out, stderr=subprocess.STDOUT))
        for _ in range(150):
            time.sleep(1)
            if any(p.poll() is not None for p in clients):
                raise SystemExit("a client stopped early")
            logs = ["".join(p.read_text(errors="replace") for p in (run / str(i) / "logs").glob("*.log"))
                    for i in (1, 2, 3)]
            if any("the games differ" in log or "guest trap" in log for log in logs):
                raise SystemExit("simulation mismatch or trap")
            if args.shared:
                if all("weapon 21 given 30 rounds: 90 for 3 players" in log for log in logs):
                    print("Shared: 90 rounds on all three clients")
                    return
            else:
                # Join order can swap the two passengers. The last client to start need not be player 3.
                counts = [re.findall(r"vehicle HUD: tick \d+ player \d+ weapon 21 rounds (\d+)", log) for log in logs]
                if all(counts) and "0" in counts[1]:
                    if counts[1][0] != "30" or counts[0] != ["30"] or counts[2] != ["30"]:
                        raise SystemExit(f"unexpected per-seat HUD counts: {counts}")
                    print("Separate: passenger reached zero; driver and idle passenger kept 30 each")
                    return
        raise SystemExit("timed out waiting for Deep Descent ammo counters")
    finally:
        for client in clients:
            client.kill()
            client.wait()


if __name__ == "__main__":
    main()
