"""Portable event contract; not a MacroDroid runtime adapter."""
from dataclasses import dataclass, replace
from math import isfinite

RADIUS = 500
WINDOW = 900
FALLBACK = 300
DEBOUNCE = 3
FIX_TIMEOUT = 30

@dataclass(frozen=True)
class State:
    sid: int = 0
    phase: str = "IDLE"
    connected: bool | None = None
    geo: str = "UNKNOWN"
    geo_at_disconnect: str = "UNKNOWN"
    deadline: int = 0
    due: int = 0
    last: int = 0

def classify(distance, accuracy, age):
    values = (distance, accuracy, age)
    if any(type(v) not in (int, float) or not isfinite(v) or v < 0 for v in values):
        return "UNKNOWN"
    if age > 60:
        return "UNKNOWN"
    if distance + accuracy <= RADIUS:
        return "NEARBY"
    if distance - accuracy > RADIUS:
        return "OUTSIDE"
    return "UNCERTAIN"

def step(s, event, now, *, sid=None, distance=None, accuracy=None, age=None):
    """Return (state, ordered effect requests). Clock is monotonic seconds.
    Native adapter must serialize events and reject stale sensor callbacks.
    A new disconnect after reset is allowed; duplicate disconnect is ignored.
    """
    if type(now) is not int or now < s.last:
        return s, ("REJECT_TIME",)
    s = replace(s, last=now)
    effects = []
    if s.phase in ("DEBOUNCE", "LOCATION", "SCANNING", "NOTIFIED") and now >= s.deadline:
        if s.phase == "SCANNING":
            effects.append("SCAN_STOP_REQUEST")
        if s.phase == "NOTIFIED":
            effects.append("NOTIFICATION_REMOVE")
        s = replace(s, phase="CONSUMED", due=0)
        effects.append("ARRIVAL_EXPIRED")
    def done(new, *extra):
        return new, tuple(effects) + extra
    if event == "MANUAL":
        return done(s, "APP_LAUNCH_REQUEST")
    if event in ("GEO_ENTER", "GEO_EXIT"):
        return done(replace(s, geo="INSIDE" if event=="GEO_ENTER" else "OUTSIDE"), event)
    if event in ("CONNECT", "RESET", "BT_OFF"):
        if s.phase == "SCANNING":
            effects.append("SCAN_STOP_REQUEST")
        if s.phase == "NOTIFIED":
            effects.append("NOTIFICATION_REMOVE")
        return done(replace(s, phase="IDLE", due=0, deadline=0,
                            connected=True if event=="CONNECT" else None,
                            geo=s.geo if event=="CONNECT" else "UNKNOWN"), "RESET")
    if event == "DISCONNECT":
        if s.connected is False:
            return done(s, "DUPLICATE")
        return done(replace(s, sid=s.sid+1, connected=False, phase="DEBOUNCE",
                            geo_at_disconnect=s.geo, deadline=now+WINDOW, due=now+DEBOUNCE),
                    "ARRIVAL_START")
    if sid != s.sid:
        return done(s, "STALE")
    if s.phase == "DEBOUNCE" and event == "TIMER" and now >= s.due:
        return done(replace(s, phase="LOCATION", due=min(s.deadline,now+FIX_TIMEOUT)),
                    "LOCATION_REQUEST")
    if s.phase == "LOCATION" and (event == "FIX" or event == "TIMER" and now >= s.due):
        result=classify(distance,accuracy,age) if event=="FIX" and now < s.due else "UNKNOWN"
        if result == "OUTSIDE":
            return done(replace(s,phase="CONSUMED",due=0), result)
        due=s.deadline if result=="NEARBY" else min(s.deadline,now+FALLBACK)
        return done(replace(s,phase="SCANNING",due=due),result,"SCAN_ARM_REQUEST")
    if s.phase == "SCANNING":
        if now >= s.due:
            return done(replace(s,phase="CONSUMED",due=0),"SCAN_STOP_REQUEST","SCAN_EXPIRED")
        if event == "BEACON_IN":
            return done(replace(s,phase="NOTIFIED",due=s.deadline),"SCAN_STOP_REQUEST","NOTIFICATION_REQUEST")
    if s.phase == "NOTIFIED" and event in ("TAP","DISMISS"):
        return done(replace(s,phase="CONSUMED",due=0),"NOTIFICATION_REMOVE",
                    "APP_LAUNCH_REQUEST" if event=="TAP" else "DISMISSED")
    return done(s,"IGNORED")
