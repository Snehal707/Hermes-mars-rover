"""Isolated simulator control. The original v13 drive plus passive veto."""

import os
from bridge.echo_v15 import EchoVeto
from bridge.server_v13 import PredictiveDrive


class ComparisonDrive(EchoVeto, PredictiveDrive):
    pass


def get_system():
    if os.getenv("GZ_IP") != "127.0.0.1" or not os.getenv(
        "GZ_PARTITION", ""
    ).startswith("verified_"):
        raise RuntimeError("private simulation only")
    return ComparisonDrive()
