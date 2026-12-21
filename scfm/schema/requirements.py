"""Fields phase A reads: the gear rule plus the Combat and Hauling pages
(design doc §6). Preflight verifies each one at launch (§10.4).

Every (message, field) that `scfm.state.translate` reads must be listed here;
`tests/test_state_requirements.py` enforces it. Placeholder for the design's
end state, where each LED rule declares its own fields and this list is
collected from them.
"""
from scfm.schema.verify import FieldReq, RpcReq

P = "sc.game.telemetry.v1."
_DEP = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_"
_ANN = "ANNUNCIATOR_STATE_"


def _msg(message, field, type_name):
    return FieldReq(P + message, field, "message", presence=True, type_name=P + type_name)


def _repeated(message, field, type_name):
    return FieldReq(P + message, field, "message", type_name=P + type_name, repeated=True)


def _deploy(field):
    return FieldReq(P + "VehicleFlightState", field, "enum", presence=True,
                    type_name=P + "VehicleComponentDeploymentState",
                    enum_values=tuple(_DEP + v for v in
                                      ("RETRACTED", "DEPLOYING", "DEPLOYED", "RETRACTING")))


def _annunciator(field):
    return FieldReq(P + "VehicleAnnunciator", field, "enum",
                    type_name=P + "VehicleAnnunciator.AnnunciatorState",
                    enum_values=tuple(_ANN + v for v in ("NOMINAL", "OFF", "MINOR_FLASHING",
                                                         "MINOR_ON", "MAJOR_FLASHING", "MAJOR_ON")))


FRAME_SEQUENCE = (
    _msg("TelemetryStreamResponse", "header", "FrameHeader"),
    FieldReq(P + "FrameHeader", "sequence", "uint64"),
)


PHASE_A = (
    RpcReq(P + "GameTelemetryService", "TelemetryStream",
           P + "TelemetryStreamRequest", P + "TelemetryStreamResponse", server_streaming=True),
    *FRAME_SEQUENCE,
    # the path down to the fields
    _msg("TelemetryStreamResponse", "vehicle", "VehicleFrame"),
    _msg("VehicleFrame", "state", "VehicleState"),
    _msg("VehicleState", "flight", "VehicleFlight"),
    _msg("VehicleState", "power", "VehiclePowerState"),
    _msg("VehicleState", "annunciators", "VehicleAnnunciator"),
    _msg("VehicleState", "doors", "VehicleDoorState"),
    _msg("VehicleFlight", "state", "VehicleFlightState"),
    _msg("VehicleFlight", "instruments", "VehicleFlightInstruments"),
    _msg("TelemetryStreamResponse", "weapons", "WeaponsFrame"),
    # gear rule (G1, every page) and the Hauling spindle (G2)
    FieldReq(P + "VehicleFlightState", "is_landed", "bool"),
    _deploy("gear"),
    _deploy("transformation"),
    # implicit presence: 0.0 means "no reading" as much as "zero" (§2.6)
    FieldReq(P + "VehicleFlightInstruments", "radar_altitude", "float"),
    FieldReq(P + "VehicleFlightInstruments", "hydrogen_fuel", "float"),
    FieldReq(P + "VehicleFlightInstruments", "quantum_fuel", "float", presence=True),
    # Official 5.0 PU quantum travel contract (optional values must keep presence).
    _msg("VehicleState", "quantum_travel", "VehicleQuantumTravel"),
    FieldReq(P + "VehicleQuantumTravel", "state", "enum",
             type_name=P + "QuantumTravelState",
             enum_values=tuple("QUANTUM_TRAVEL_STATE_" + v for v in
                               ("OFF", "IDLE", "ALIGNING", "TRAVELING", "COOLDOWN"))),
    FieldReq(P + "VehicleQuantumTravel", "spool_ratio", "float"),
    FieldReq(P + "VehicleQuantumTravel", "calibration_ratio", "float"),
    _msg("VehicleQuantumTravel", "destination", "LocationName"),
    FieldReq(P + "LocationName", "display_name", "string"),
    FieldReq(P + "LocationName", "id", "string"),
    FieldReq(P + "VehicleQuantumTravel", "eta_seconds", "float", presence=True),
    FieldReq(P + "VehicleQuantumTravel", "remaining_distance_m", "double", presence=True),
    FieldReq(P + "VehiclePowerState", "engines", "bool"),
    FieldReq(P + "VehiclePowerState", "shield_emitters", "bool"),
    FieldReq(P + "VehiclePowerState", "weapons", "bool"),
    *(_annunciator(f) for f in ("shld", "wpn", "qdrv", "prox", "misl", "hit")),
    FieldReq(P + "VehicleDoorState", "open_state", "enum",
             type_name=P + "VehicleDoorState.DoorOpenState",
             enum_values=("DOOR_OPEN_STATE_OPENED", "DOOR_OPEN_STATE_CLOSED")),
    FieldReq(P + "VehicleDoorState", "lock_state", "enum",
             type_name=P + "VehicleDoorState.DoorLockState",
             enum_values=("DOOR_LOCK_STATE_LOCKED", "DOOR_LOCK_STATE_UNLOCKED")),
    # weapons frame: G3 ready-to-fire, B1/B2 countermeasure stock
    _repeated("WeaponsFrame", "weapons", "WeaponState"),
    FieldReq(P + "WeaponState", "ready_to_fire", "bool"),
    _repeated("WeaponsFrame", "countermeasures", "Countermeasures"),
    FieldReq(P + "Countermeasures", "type", "enum",
             type_name=P + "Countermeasures.CountermeasureType",
             enum_values=("COUNTERMEASURE_TYPE_DECOY", "COUNTERMEASURE_TYPE_NOISE")),
    FieldReq(P + "Countermeasures", "amount", "uint32"),
)
