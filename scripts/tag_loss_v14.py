"""Isolated sensor fault. Interrupt the transmitter after 1 mm of motion."""

from scripts.transmitter_v14 import Transmitter


class BrokenTransmitter(Transmitter):
    def silent(self, travel):
        return travel >= 0.001


def get_system():
    return BrokenTransmitter()
