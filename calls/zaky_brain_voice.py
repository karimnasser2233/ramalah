"""Adapter so voice/voice_loop.py can use the real brain.

voice_loop calls RAMALAH_BRAIN_MODULE's respond(text, lang); zaky_brain.respond
needs respond(text, state_dict) with a dict that keeps conversation history.
This adapter keeps one conversation state and translates the call.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

from zaky_brain import respond as _brain_respond  # noqa: E402

_STATE = {}


def respond(text, lang="en"):
    return _brain_respond(text, _STATE)
