"""Which clips Corn Feed manages, per project and sequence (so trims can re-bake them)."""

import json
import os
import threading

from . import paths


class Store:
    def __init__(self, path=None):
        self.path = path or os.path.join(paths.cornfeed_home(), "clips.json")
        self.lock = threading.Lock()
        self.data = {}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and d.get("format") == "cornfeed.clips/1":
                self.data = d.get("docs") or {}
        except (OSError, ValueError):
            pass

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"format": "cornfeed.clips/1", "docs": self.data}, f)
        os.replace(tmp, self.path)

    def get(self, doc, clip):
        with self.lock:
            v = (self.data.get(doc) or {}).get(str(clip))
            return json.loads(json.dumps(v)) if v else None

    def put(self, doc, clip, st):
        with self.lock:
            self.data.setdefault(doc, {})[str(clip)] = st
            self._save()

    def drop(self, doc, clip):
        with self.lock:
            if str(clip) in (self.data.get(doc) or {}):
                del self.data[doc][str(clip)]
                if not self.data[doc]:
                    del self.data[doc]
                self._save()

    def rename(self, old, new):
        with self.lock:
            if old in self.data and new not in self.data:
                self.data[new] = self.data.pop(old)
                self._save()

    def all(self, doc):
        with self.lock:
            return json.loads(json.dumps(self.data.get(doc) or {}))
