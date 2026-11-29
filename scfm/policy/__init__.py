"""LED policy: ShipState + page -> eight LEDs -> VKB configs. Design doc §6 and
the phase-A plan, which supersedes the §6.4 table."""
from scfm.policy.evaluate import evaluate
from scfm.policy.led import POSITIONS, Led
from scfm.policy.output import to_configs

__all__ = ["Led", "POSITIONS", "evaluate", "to_configs"]
