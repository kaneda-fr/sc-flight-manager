"""The hand-built schema of `scfm.mock.schema` for tests, plus a ShipState builder."""
from scfm.mock.schema import (ANN, API, CM, DEP, F, FDP, LOCK, OPEN, PKG, TYPES,  # noqa: F401
                              ann, dep, frame, make_files, vehicle)
from scfm.schema.pool import load_pool


def make_pool():
    """Without the action RPCs, so no test's Core opens a connection to a game."""
    return load_pool(make_files())


def S(**fields):
    """A ShipState from plain values; Known and the markers pass through."""
    from scfm.state.model import ShipState
    from scfm.state.tri import UNKNOWN, UNSUPPORTED, Known

    def wrap(v):
        return v if v is UNKNOWN or v is UNSUPPORTED or isinstance(v, Known) else Known(v)
    return ShipState(**{k: wrap(v) for k, v in fields.items()})
