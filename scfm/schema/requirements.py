"""Fields phase A reads: the gear rule plus the Combat and Hauling pages
(design doc §6). Preflight verifies each one at launch (§10.4).

Placeholder for the design's end state, where each LED rule declares its own
fields and this list is collected from them. Until the policy layer exists,
this is the list. Weapons and countermeasure fields join when the Combat
page's G3/B1/B2 rules are written.
"""
from scfm.schema.verify import FieldReq, RpcReq

P = "sc.game.telemetry.v1."
_DEP = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_"
_ANN = "ANNUNCIATOR_STATE_"


def _msg(message, field, type_name):
    return FieldReq(P + message, field, "message", presence=True, type_name=P + type_name)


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


PHASE_A = (
    RpcReq(P + "GameTelemetryService", "TelemetryStream",
           P + "TelemetryStreamRequest", P + "TelemetryStreamResponse", server_streaming=True),
    # the path down to the fields
    _msg("TelemetryStreamResponse", "vehicle", "VehicleFrame"),
    _msg("VehicleFrame", "state", "VehicleState"),
    _msg("VehicleState", "flight", "VehicleFlight"),
    _msg("VehicleState", "power", "VehiclePowerState"),
    _msg("VehicleState", "annunciators", "VehicleAnnunciator"),
    _msg("VehicleState", "doors", "VehicleDoorState"),
    _msg("VehicleFlight", "state", "VehicleFlightState"),
    _msg("VehicleFlight", "instruments", "VehicleFlightInstruments"),
    # gear rule (G1, every page) and the Hauling spindle (G2)
    FieldReq(P + "VehicleFlightState", "is_landed", "bool"),
    _deploy("gear"),
    _deploy("transformation"),
    # implicit presence: 0.0 means "no reading" as much as "zero" (§2.6)
    FieldReq(P + "VehicleFlightInstruments", "radar_altitude", "float"),
    FieldReq(P + "VehicleFlightInstruments", "hydrogen_fuel", "float"),
    FieldReq(P + "VehicleFlightInstruments", "quantum_fuel", "float"),
    FieldReq(P + "VehiclePowerState", "engines", "bool"),
    FieldReq(P + "VehiclePowerState", "shield_emitters", "bool"),
    *(_annunciator(f) for f in ("shld", "wpn", "qdrv", "prox", "misl", "hit")),
    FieldReq(P + "VehicleDoorState", "open_state", "enum",
             type_name=P + "VehicleDoorState.DoorOpenState",
             enum_values=("DOOR_OPEN_STATE_OPENED", "DOOR_OPEN_STATE_CLOSED")),
)
