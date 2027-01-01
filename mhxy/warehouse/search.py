"""In-memory inventory. Only a data change reloads slot images or suggestions."""
from dataclasses import dataclass, field
import re

from ..text_search import rank
from .catalog import suggest_name
from .quantity import quantity


def order(text):
    return tuple((1, int(part)) if part.isdecimal() else (0, part.casefold())
                 for part in re.split(r"(\d+)", text))


@dataclass
class Group:
    name: str
    icon: bytes
    hint: str
    rows: dict = field(default_factory=dict)


class Inventory:
    def __init__(self):
        self.groups = {}
        self.revision = -1
        self.choices = []

    def load(self, db, changed=None):
        positions = {kind: i for i, kind in enumerate(self.groups)} if changed else {}
        if not changed or len(changed) > 900:
            changed = None
            self.groups.clear()
        else:
            for kind in changed:
                self.groups.pop(kind, None)
        condition = ""
        args = ()
        if changed:
            condition = " WHERE k.id IN (" + ",".join("?" for _ in changed) + ")"
            args = tuple(changed)
        for kind, name, icon in db.execute(
                "SELECT k.id,k.name,k.icon FROM kinds k" + condition, args):
            self.groups[kind] = Group(name, icon, "")
        rows = db.execute("""SELECT k.id,s.role,s.page,s.slot,i.icon,n.name
            FROM slots s JOIN kinds k ON k.id=s.kind
            LEFT JOIN slot_images i USING(role,page,slot)
            LEFT JOIN item_names n ON n.kind=s.kind AND n.icon=i.icon""" + condition, args)
        for kind, role, page, slot, icon, item in rows:
            group = self.groups[kind]
            if not group.rows and group.name == "未知物品":
                group.hint = suggest_name(group.icon)
            iid = f"slot:{kind}:{page}:{slot}:{role}"
            key = "\n".join([group.name, group.hint, item or "", role]).casefold()
            group.rows[iid] = (role, page, slot, icon, item, quantity(icon), key)
        for kind, group in self.groups.items():
            if changed is None or kind in changed:
                group.rows = dict(sorted(group.rows.items(),
                                  key=lambda pair: (order(pair[1][0]), pair[1][1:3])))
        self.groups = dict(sorted(self.groups.items(), key=lambda pair: (
            positions.get(pair[0], len(positions)), order(pair[1].name), pair[0])))
        self.choices = list(dict.fromkeys(
            [g.name for g in self.groups.values() if g.rows and g.name != "未知物品"] +
            [value for g in self.groups.values() for row in g.rows.values()
             for value in (row[4], g.hint, row[0]) if value]))
        self.revision = db.total_changes

    def find(self, query, unknown=False, owner=None):
        terms = query.casefold().split()
        for kind, group in self.groups.items():
            if unknown and group.name != "未知物品":
                continue
            ids = tuple(i for i, row in group.rows.items()
                        if (owner is None or owner == row[0]) and all(rank(row[-1], t) < 2 for t in terms))
            if ids:
                yield kind, ids
