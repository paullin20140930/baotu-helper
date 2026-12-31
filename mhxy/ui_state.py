"""Persist explicitly registered UI preferences, never runtime handles."""
import json
import logging
import os
from pathlib import Path
import tempfile

PAGE_IDS = {'首页':'home','打图':'treasure','摆摊':'market','仓库':'warehouse',
            '装备':'gear','天地':'sky','梦魇夜叉':'yacha','快捷键':'hotkeys'}
SPAWN_IDS = {'天罡':'sky','地煞':'disha','星宿':'star','妖王':'king'}

class UIState:
    def __init__(self, path=None):
        self.path = Path(path or Path(os.environ.get('APPDATA') or Path.home()) / 'MHXY' / 'ui_state.json')
        self.log = logging.getLogger('mhxy.ui_state')
        self.data = {}
        self.fields = {}
        self.last = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.log.handlers:
                handler = logging.FileHandler(str(self.path.with_name('ui_state.log')), encoding='utf-8')
                handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
                self.log.addHandler(handler)
                self.log.setLevel(logging.INFO)
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(raw, dict) and raw.get('schema_version') == 1 and isinstance(raw.get('values'), dict):
                self.data = raw['values']
        except FileNotFoundError:
            pass
        except Exception:
            self.log.exception('Cannot load UI state; using defaults')

    def register(self, key, getter, setter, valid):
        self.fields[key] = (getter, valid)
        if key in self.data:
            try:
                if valid(self.data[key]):
                    setter(self.data[key])
                    self.log.info('Restored %s', key)
                else:
                    self.log.info('Skipped invalid %s', key)
            except Exception:
                self.log.exception('Skipped %s', key)

    def variable(self, key, var, kind):
        self.register(key, var.get, var.set, lambda v: type(v) is kind)

    def combo(self, key, widget):
        self.register(key, widget.get, widget.set,
                      lambda v: isinstance(v, str) and v in widget['values'])

    def save(self):
        # Keep unopened pages' preferences; removed fields are never applied.
        for key, (get, valid) in self.fields.items():
            try:
                value = get()
                if valid(value):
                    self.data[key] = value
                else:
                    self.data.pop(key, None)
            except Exception:
                self.log.exception('Cannot capture %s', key)
        payload = json.dumps({'schema_version':1,'values':self.data}, ensure_ascii=False, sort_keys=True)
        if payload == self.last:
            return
        tmp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=str(self.path.parent), delete=False) as f:
                tmp = f.name
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, str(self.path))
            self.last = payload
        except Exception:
            self.log.exception('Cannot save UI state')
        finally:
            if tmp and os.path.exists(tmp):
                try: os.unlink(tmp)
                except OSError: pass
