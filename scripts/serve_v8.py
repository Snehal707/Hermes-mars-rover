"""Start the loopback-only v8 bridge and isolated world together for manual trials."""
import argparse
from contextlib import ExitStack
import getpass
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", action="store_true")
    args = parser.parse_args()
    import uvicorn
    from bridge import sensor_bridge as bridge
    from bridge.guard_v7 import Link
    from scripts.world_v7 import build
    from validate_gazebo_safety import process
    if (ROOT/".env").exists():
        raise SystemExit("Use a clean copy with no credential file.")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_IP="127.0.0.1", GZ_PARTITION="manual_"+secrets.token_hex(16))
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        world = build(folder, 900 if args.home else 708)
        if args.home:
            from scripts.home_v7 import apartment
            apartment(folder, world)
        from bridge.operator_v8 import DisplayGate, prepare
        prepare(folder)
        os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
        sim = stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering", str(world),
                                          stdout=subprocess.DEVNULL))
        link = Link()
        stack.callback(link.close)
        bridge._supervisor = DisplayGate(stack, bridge, link)
        # Spawn both children before prompting, keeping operator authority local to this bridge.
        token = getpass.getpass("Disposable operator token (at least 24 ASCII characters) ")
        if len(token) < 24 or not token.isascii() or not token.isprintable() or token.strip() != token:
            raise SystemExit("Invalid temporary credential")
        os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
        stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
        time.sleep(1)
        if sim.poll() is not None or not link.worker.is_alive():
            raise SystemExit("Simulation or monitor did not start")
        uvicorn.run(bridge.app, host="127.0.0.1", port=8765, access_log=False)


if __name__ == "__main__":
    main()
