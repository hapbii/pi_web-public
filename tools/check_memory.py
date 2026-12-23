"""Observe a running Pi dashboard through read-only localhost requests."""
import argparse
import time
from pathlib import Path
from urllib.request import urlopen


def sample(process, requests):
    status = {}
    for line in (process / "status").read_text().splitlines():
        key, _, value = line.partition(":")
        status[key] = value.strip()
    print(requests, status["VmRSS"].split()[0], len(list((process / "fd").iterdir())),
          status["Threads"], sep="\t", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int, help="PID of the running app.py")
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    process = Path("/proc") / str(args.pid)
    if not (process / "status").exists() or args.rounds < 1:
        parser.error("Check the server PID and number of rounds.")
    print("requests\tRSS_KiB\tFD\tthreads")
    sample(process, 0)
    for iteration in range(args.rounds):
        for _ in range(20):
            for endpoint in ("video", "status", "photo-storage"):
                with urlopen("http://127.0.0.1:5000/" + endpoint, timeout=4) as response:
                    if not response.read(512):
                        raise RuntimeError(f"Empty response from {endpoint}")
        time.sleep(1)
        sample(process, (iteration + 1) * 60)


if __name__ == "__main__":
    main()
