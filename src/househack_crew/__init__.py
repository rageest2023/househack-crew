"""HouseHack Crew: find, check and score 2-4 unit homes for FHA house hacking."""

import os

# CrewAI reads these when it is imported. Nothing is sent to CrewAI unless you opt in.
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

__version__ = "1.0.0"
