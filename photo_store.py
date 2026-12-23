"""Photo persistence, listing and scoped cleanup."""
import heapq
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from flask import abort, jsonify, request, send_from_directory

NAME = re.compile(r"(?:auto_)?[0-9]{8}_[0-9]{6}_[0-9]{6}\.jpg")
PAGE_SIZE = 12


def sort_key(name):
    return name.removeprefix("auto_"), name


class PhotoStore:
    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    def save_auto(self, frame):
        return self.save(frame, "auto_")

    def save(self, frame, prefix=""):
        with self.lock:
            name = prefix + datetime.now().strftime("%Y%m%d_%H%M%S_%f.jpg")
            tmp = NamedTemporaryFile(dir=self.folder, suffix=".tmp", delete=False)
            try:
                with tmp:
                    tmp.write(frame)
                os.replace(tmp.name, self.folder / name)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return name

    def entries(self):
        with os.scandir(self.folder) as entries:
            for entry in entries:
                if NAME.fullmatch(entry.name) and entry.is_file(follow_symlinks=False):
                    yield entry

    def valid(self, name):
        if not isinstance(name, str) or not NAME.fullmatch(name):
            return False
        path = self.folder / name
        return not path.is_symlink() and path.is_file()

    def register(self, app):
        @app.get("/photos")
        def photos():
            cursor = request.args.get("before")
            if cursor and not NAME.fullmatch(cursor):
                abort(400)
            with self.lock:
                names = (e.name for e in self.entries())
                if "before" not in request.args:  # Legacy clients
                    return jsonify(sorted(names, key=sort_key, reverse=True))
                limit = sort_key(cursor) if cursor else None
                eligible = (n for n in names if not limit or sort_key(n) < limit)
                page = heapq.nlargest(PAGE_SIZE + 1, eligible, key=sort_key)
            return jsonify(names=page[:PAGE_SIZE], more=len(page) > PAGE_SIZE)

        @app.get("/photos/<name>")
        def photo(name):
            if not self.valid(name):
                abort(404)
            return send_from_directory(str(self.folder), name)

        @app.get("/photo-storage")
        def storage():
            summary = request.args.get("summary") == "1"
            size = count = 0
            names = []
            with self.lock:
                for entry in self.entries():
                    size += entry.stat(follow_symlinks=False).st_size
                    count += 1
                    if not summary:
                        names.append(entry.name)
            info = dict(path=str(self.folder), count=count, size=size)
            if not summary:
                names.sort(key=sort_key)
                info["names"] = names
            return jsonify(info)

        @app.post("/photo-storage/delete")
        def delete():
            if not request.is_json or request.headers.get("X-Photo-Action") != "delete":
                abort(403)
            data = request.get_json()
            names = data.get("names") if isinstance(data, dict) else None
            if not isinstance(names, list) or not names:
                abort(400)
            with self.lock:
                if not all(map(self.valid, names)) or len(set(names)) != len(names):
                    abort(409)
                for name in names:
                    (self.folder / name).unlink()
            return jsonify(deleted=len(names))
