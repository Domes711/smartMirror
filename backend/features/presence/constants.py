"""MQTT topics owned by the presence feature."""

# in: each sensor's own verdict ("present"/"absent") — see
# features/radar/mqtt.py's PRESENCE and features/distance/constants.py's
# PRESENCE.
RADAR_PRESENCE = "smartmirror/radar/presence"
DISTANCE_PRESENCE = "smartmirror/distance/presence"

# out: "present" only once BOTH sensors above last reported "present";
# "absent" as soon as either one reports "absent". Retained so a listener
# that starts after this daemon (camera, display, the core) gets the
# current verdict immediately instead of waiting for the next sensor event.
GLOBAL_PRESENCE = "smartmirror/global/presence"
