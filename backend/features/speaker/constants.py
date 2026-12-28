"""Fixed values of the `speaker` feature. No logic. Topics are in
shared/topics.py."""

# The playback volume is called differently on every card, the first one that
# exists is used.
VOLUME_CONTROLS = ("Speaker", "PCM", "Master", "Headphone")

# Until the first settings arrive, the same as in features/data/defaults.py.
DEFAULTS = {"device": "default", "volume": 60}
