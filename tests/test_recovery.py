import json
import pathlib
import unittest
from reference.arrival import State, step, classify

ROOT = pathlib.Path(__file__).resolve().parents[1]
class Contract(unittest.TestCase):
    def begin(self, geo=False):
        s=State()
        if geo:
            s,_=step(s,"GEO_ENTER",0)
        s,_=step(s,"DISCONNECT",1)
        s,e=step(s,"TIMER",4,sid=s.sid)
        self.assertEqual(e,("LOCATION_REQUEST",))
        return s
    def arm(self, **fix):
        s=self.begin()
        return step(s,"FIX",5,sid=s.sid,**fix)
    def test_boundaries(self):
        for args,expected in [((490,10,60),"NEARBY"),((510,10,0),"UNCERTAIN"),((511,10,0),"OUTSIDE"),((1,1,61),"UNKNOWN"),((None,1,0),"UNKNOWN"),((1,-1,0),"UNKNOWN"),((float("nan"),1,0),"UNKNOWN")]:
            self.assertEqual(classify(*args),expected)
    def test_event_orders(self):
        a=self.begin(True)
        b=self.begin(False)
        b,_=step(b,"GEO_ENTER",5)
        self.assertEqual(a.geo,b.geo)
        self.assertEqual(a.deadline,b.deadline)
        for s in (a,b):
            s,e=step(s,"FIX",6,sid=s.sid,distance=100,accuracy=20,age=0)
            self.assertIn("SCAN_ARM_REQUEST",e)
            self.assertEqual(s.due,901)
    def test_outside_and_late_geo(self):
        s,e=self.arm(distance=700,accuracy=20,age=0)
        self.assertEqual(s.phase,"CONSUMED")
        s,e=step(s,"GEO_ENTER",10)
        self.assertNotIn("SCAN_ARM_REQUEST",e)
    def test_timeout_and_fallback(self):
        s=self.begin()
        s,e=step(s,"TIMER",34,sid=s.sid)
        self.assertEqual(s.due,334)
        s,e=step(s,"BEACON_IN",334,sid=s.sid)
        self.assertIn("SCAN_STOP_REQUEST",e)
        self.assertNotIn("NOTIFICATION_REQUEST",e)
    def test_once_and_manual(self):
        s,_=self.arm(distance=100,accuracy=20,age=0)
        old=s
        s,e=step(s,"MANUAL",6)
        self.assertEqual(s.phase,old.phase)
        self.assertEqual(e,("APP_LAUNCH_REQUEST",))
        s,e=step(s,"BEACON_IN",7,sid=s.sid)
        self.assertEqual(e,("SCAN_STOP_REQUEST","NOTIFICATION_REQUEST"))
        s,e=step(s,"BEACON_IN",8,sid=s.sid)
        self.assertEqual(e,("IGNORED",))
        s,e=step(s,"TAP",9,sid=s.sid)
        self.assertEqual(e,("NOTIFICATION_REMOVE","APP_LAUNCH_REQUEST"))
        s,e=step(s,"TAP",10,sid=s.sid)
        self.assertNotIn("APP_LAUNCH_REQUEST",e)
    def test_reconnect_and_stale(self):
        s=self.begin()
        old=s.sid
        s,_=step(s,"CONNECT",5)
        s,_=step(s,"DISCONNECT",6)
        s,e=step(s,"FIX",7,sid=old,distance=10,accuracy=1,age=0)
        self.assertEqual(e,("STALE",))
        self.assertEqual(s.phase,"DEBOUNCE")
        s,e=step(s,"DISCONNECT",8)
        self.assertEqual(e,("DUPLICATE",))
    def test_reset_and_expiry(self):
        for event in ("CONNECT","RESET","BT_OFF"):
            s,_=self.arm(distance=100,accuracy=20,age=0)
            s,e=step(s,event,6)
            self.assertIn("SCAN_STOP_REQUEST",e)
            self.assertEqual(s.phase,"IDLE")
        s,_=self.arm(distance=100,accuracy=20,age=0)
        s,e=step(s,"BEACON_IN",901,sid=s.sid)
        self.assertNotIn("NOTIFICATION_REQUEST",e)
        self.assertIn("SCAN_STOP_REQUEST",e)
    def test_notification_cancel(self):
        s,_=self.arm(distance=100,accuracy=20,age=0)
        s,_=step(s,"BEACON_IN",6,sid=s.sid)
        s,e=step(s,"CONNECT",7)
        self.assertIn("NOTIFICATION_REMOVE",e)
        s,e=step(s,"TAP",8,sid=s.sid)
        self.assertNotIn("APP_LAUNCH_REQUEST",e)
    def test_native_subset(self):
        p=ROOT/"artifacts/Butterfly-App-Launch-v1.0.macro"
        obj=json.loads(p.read_text())
        self.assertEqual(obj["globalVariables"],[])
        m=obj["macro"]
        self.assertFalse(m["m_enabled"])
        self.assertEqual(m["localVariables"],[])
        self.assertEqual(m["m_constraintList"],[])
        self.assertEqual([t["m_classType"] for t in m["m_triggerList"]],["ShortcutTrigger"])
        self.assertEqual([a["m_classType"] for a in m["m_actionList"]],["LogAction","LaunchActivityAction","PauseAction","LogAction","LogAction"])
        self.assertEqual(m["m_actionList"][1]["m_packageToLaunch"],"com.butterflymx.butterflymx")
        self.assertEqual(m["m_actionList"][2]["m_delayInSeconds"],3)
        self.assertEqual(m["m_actionList"][3]["m_constraintList"][0]["m_classType"],"ActiveApplicationConstraint")
        def walk(x):
            if isinstance(x,dict):
                if "m_SIGUID" in x:
                    yield x["m_SIGUID"]
                for v in x.values():
                    yield from walk(v)
            elif isinstance(x,list):
                for v in x:
                    yield from walk(v)
        ids=list(walk(m))
        self.assertEqual(len(ids),len(set(ids)))
        self.assertNotIn(m["m_GUID"],ids)
    def test_privacy_shape(self):
        # Public candidate contains no per-device configuration or raw exports.
        files=list((ROOT/"artifacts").glob("*.macro"))
        self.assertEqual(len(files),1)
        raw=files[0].read_text()
        for key in ("selectedBeacons","m_deviceAddress","latitude","longitude","location_data","unitNumber"):
            self.assertNotIn(key,raw)

if __name__ == "__main__":
    unittest.main()
