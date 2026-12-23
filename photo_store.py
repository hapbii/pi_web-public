import os
import re
from flask import abort, jsonify, request

pattern = re.compile(r'(?:auto_)?[0-9]{8}_[0-9]{6}_[0-9]{6}\.jpg')

def register(app, folder, lock):
    def files():
        with os.scandir(folder) as entries:
            return {e.name:e.stat(follow_symlinks=False).st_size for e in entries
                    if pattern.fullmatch(e.name) and e.is_file(follow_symlinks=False)}

    @app.get('/photo-storage')
    def storage():
        with lock:
            items = files()
        names = sorted(items, key=lambda n:n.removeprefix('auto_'))
        return jsonify(path=folder, names=names, size=sum(items.values()))

    @app.post('/photo-storage/delete')
    def delete():
        if not request.is_json or request.headers.get('X-Photo-Action') != 'delete':
            abort(403)
        data = request.get_json()
        names = data.get('names') if isinstance(data, dict) else None
        if not isinstance(names,list) or not names or not all(isinstance(n,str) for n in names):
            abort(400)
        with lock:
            items = files()
            if len(set(names)) != len(names) or not set(names) <= items.keys():
                abort(409)
            for name in names:
                os.unlink(os.path.join(folder,name))
        return jsonify(deleted=len(names))
