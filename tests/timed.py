"""Use --cloud to run the *actual* timed controller with synthetic data only."""

import controller, library, tempfile
from pathlib import Path
import sys, time, queue, json
from controller import Controller

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        controller.DATA = library.DATA = Path(tmp)
        t = time.monotonic()
        last = []

        def log(d):
            if "state" not in d:
                return
            s = d["state"]
            k = [
                s["idx"],
                s["busy"],
                s["problem"],
                [(q["key"], q["state"], q["source"]) for q in s["issues"]],
            ]
            if last != k:
                print(json.dumps([round(time.monotonic() - t, 2), k], ensure_ascii=False), flush=True)
                last[:] = k

        c = Controller(log)
        c.start(dict(source="timed", cloud="--cloud" in sys.argv, reviewed=True))
        try:
            while time.monotonic() - t < 225:
                try:
                    c.handle(c.q.get(timeout=0.1))
                except queue.Empty:
                    pass
                c.tick()
                if c.idx == 7 and not c.busy:
                    break
            c.finish()
            print(c.stats)
            print(c.reports[0])
        finally:
            c.cancel()
