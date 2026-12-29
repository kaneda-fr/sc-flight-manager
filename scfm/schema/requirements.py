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


# ---- 5.0 cockpit state (WP1). Kept apart from PHASE_A: a field failing here makes only
# the cockpit value Unsupported (verify gates per (message, field) pair); the stream RPC and
# every phase-A field are unaffected. The app verifies PHASE_A + COCKPIT.

def _scalar(message, field, kind, **kw):
    return FieldReq(P + message, field, kind, **kw)


def _enum_field(message, field, type_name, presence=False):
    return FieldReq(P + message, field, "enum", presence=presence, type_name=P + type_name)


_AVAILABILITY = ("ifcs_coupled", "ifcs_cruise_mode", "ifcs_speed_limiter", "ifcs_esp",
                 "ifcs_g_safe", "ifcs_proximity_assist")

COCKPIT = (
    # vehicle identity and status
    _scalar("VehicleState", "name", "string"),
    _scalar("VehicleState", "class_name", "string"),
    _scalar("VehicleState", "manufacturer", "string"),
    _enum_field("VehicleState", "type", "VehicleType"),
    _scalar("VehicleState", "lights_enabled", "bool"),
    _msg("VehicleState", "shields", "VehicleShields"),
    _scalar("VehicleShields", "level", "float"),
    _scalar("VehicleShields", "faces", "float", repeated=True),
    _scalar("VehicleState", "health", "float", presence=True),
    _msg("VehicleState", "master_mode", "VehicleMasterModeState"),
    _enum_field("VehicleMasterModeState", "mode", "VehicleMasterMode"),
    _scalar("VehicleMasterModeState", "spooled", "bool"),
    # flight state, settings, instruments
    _deploy("vtol"),
    _msg("VehicleFlight", "settings", "VehicleFlightSettings"),
    *(_msg("VehicleFlightSettings", f, "Availability") for f in _AVAILABILITY),
    _scalar("Availability", "enabled", "bool"),
    _scalar("Availability", "active", "bool"),
    _scalar("VehicleFlightInstruments", "speed", "float"),
    _scalar("VehicleFlightInstruments", "altitude", "float", presence=True),
    _scalar("VehicleFlightInstruments", "vertical_speed_indicator", "float"),
    _scalar("VehicleFlightInstruments", "atmospheric_density", "float"),
    _scalar("VehicleFlightInstruments", "heading", "float"),
    _msg("VehicleFlightInstruments", "g_meter", "Gauge"),
    _scalar("Gauge", "current", "float"),
    _scalar("Gauge", "max", "float"),
    _msg("VehicleFlightInstruments", "boost", "VehicleThrusterBoost"),
    _scalar("VehicleThrusterBoost", "engaged", "bool"),
    _scalar("VehicleThrusterBoost", "reserves", "float"),
    _scalar("VehicleThrusterBoost", "critical", "bool"),
    # power: every system group
    *(_scalar("VehiclePowerState", f, "bool") for f in
      ("powerplants", "engines", "weapons", "coolers", "life_support", "gravity_generators",
       "sensors", "shield_generators", "shield_emitters")),
    # the four annunciators phase A does not read
    *(_annunciator(f) for f in ("pwr", "thr", "cool", "radr")),
    # actor
    _msg("TelemetryStreamResponse", "actor", "ActorFrame"),
    _msg("ActorFrame", "state", "ActorState"),
    _scalar("ActorState", "player_name", "string"),
    _scalar("ActorState", "crime_stat", "uint32"),
    _enum_field("ActorState", "operator_mode", "ActorOperatorMode", presence=True),
    _msg("ActorState", "location", "ActorLocation"),
    _repeated("ActorLocation", "hierarchy", "LocationName"),
    _scalar("ActorLocation", "armistice_zone", "bool"),
    _msg("ActorLocation", "jurisdiction", "LocationName"),
    _msg("ActorState", "tracked_contract", "ActorContract"),
    _scalar("ActorContract", "revision", "uint32"),
    _msg("ActorContract", "details", "ContractDetails"),
    _scalar("ContractDetails", "contract_id", "string"),
    _scalar("ContractDetails", "title", "string"),
    _scalar("ContractDetails", "giver_name", "string"),
    _scalar("ContractDetails", "ends_at_unix_ms", "int64", presence=True),
    _msg("ContractDetails", "current_objective", "ContractObjective"),
    _scalar("ContractDetails", "objectives_completed", "uint32"),
    _scalar("ContractDetails", "objectives_total", "uint32"),
    _scalar("ContractObjective", "text", "string"),
)


# ---- 5.0 on-foot state (WP5). Separate group: a field failing here makes only that actor
# value Unsupported. The app verifies PHASE_A + COCKPIT + ACTOR + ACTIONS.
ACTOR = (
    _enum_field("ActorState", "locomotion", "ActorLocomotionState"),
    _enum_field("ActorState", "crew_role", "ActorCrewRole"),
    _scalar("ActorState", "seat_name", "string"),
    _scalar("ActorState", "uec_balance", "int64"),
    _msg("ActorFrame", "vitals", "ActorVitals"),
    *(_msg("ActorVitals", f, "Gauge") for f in
      ("health", "oxygen", "hunger", "thirst", "body_temperature")),
    _scalar("ActorVitals", "heart_rate", "float"),
    _scalar("ActorVitals", "gravity", "float"),
    _scalar("ActorVitals", "pressure", "float"),
    _scalar("ActorVitals", "intoxication_level", "int32"),
    _msg("ActorFrame", "environment", "ActorEnvironment"),
    _scalar("ActorEnvironment", "external_temperature", "float"),
    _scalar("ActorEnvironment", "ambient_radiation_rate", "float"),
    _scalar("ActorEnvironment", "breathable_atmosphere", "bool"),
)


# ---- the game's own performance figures, shown in dev mode (design doc §11.4). Separate
# group: a field failing here only leaves that figure out.
PERF = (
    _msg("TelemetryStreamResponse", "game", "GameFrame"),
    _msg("GameFrame", "debug", "GameDebugInfo"),
    *(_scalar("GameDebugInfo", f, "float") for f in
      ("fps", "frame_time_ms", "main_thread_ms", "render_thread_ms")),
    _scalar("GameDebugInfo", "gpu_ms", "float", presence=True),
    _msg("GameDebugInfo", "vram", "VideoMemory"),
    _scalar("VideoMemory", "used_mb", "uint32"),
    _scalar("VideoMemory", "budget_mb", "uint32"),
    _msg("GameDebugInfo", "network", "NetworkStats"),
    _scalar("NetworkStats", "ping_ms", "float"),
    _scalar("NetworkStats", "packet_loss_percent", "float"),
    _msg("GameDebugInfo", "server", "ServerPerformance"),
    _scalar("ServerPerformance", "fps", "float"),
)


# ---- what happened since the last frame: the deaths of the session (WP48). Separate group: a field
# failing here only leaves them uncounted.
EVENTS = (
    _msg("TelemetryStreamResponse", "events", "EventsFrame"),
    _repeated("EventsFrame", "events", "GameEvent"),
    FieldReq(P + "GameEvent", "type", "enum", type_name=P + "GameEvent.GameEventType",
             enum_values=("GAME_EVENT_TYPE_ACTOR_DEAD",)),
)


# ---- 5.0 game actions (WP2). Separate group: if these RPCs vanish, actions become
# Unsupported and telemetry (PHASE_A's stream RPC) is unaffected.
ACTIONS = (
    RpcReq(P + "GameTelemetryService", "TriggerGameAction",
           P + "TriggerGameActionRequest", P + "TriggerGameActionResponse",
           server_streaming=False),
    RpcReq(P + "GameTelemetryService", "ListTriggerableActions",
           P + "ListTriggerableActionsRequest", P + "ListTriggerableActionsResponse",
           server_streaming=False),
)
