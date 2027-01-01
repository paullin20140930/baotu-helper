from io import BytesIO
import os
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

from mhxy.warehouse.desktop import Warehouse
from mhxy.warehouse.store import Store
from mhxy.warehouse.suggestions import suggestions, ask_item


def populate(store):
    icon = BytesIO()
    Image.new("RGB", (40, 40), "gold").save(icon, "PNG")
    with store.db:
        store.db.executemany("INSERT INTO kinds VALUES (?,?,?)",
                             [(i, name, icon.getvalue()) for i, name in enumerate(
                                 ("金香玉", "九转回魂丹", "未知物品"), 1)])
        store.db.executemany("INSERT INTO pages VALUES (?,?,?)",
                             [("角色甲", 1, "2026-01"), ("角色乙", 2, "2026-02")])
        store.db.executemany("INSERT INTO slots VALUES (?,?,?,?)",
                             [("角色甲", 1, 0, 1), ("角色乙", 2, 6, 1),
                              ("角色乙", 2, 8, 2), ("角色甲", 1, 3, 3)])


class WarehouseTests(unittest.TestCase):
    def test_rank(self):
        values = ["大金", "金香玉", "金香玉", "黄金", "ABC"]
        self.assertEqual(suggestions(values, " 金 ", 2), ["金香玉", "大金"])
        self.assertEqual(suggestions(values, "bc"), ["ABC"])

    def test_batch_rollback_on_missing_image(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        populate(store)
        store.db.execute("INSERT INTO slot_images SELECT '角色甲',1,0,icon FROM kinds WHERE id=1")
        store.db.commit()
        with self.assertRaises(ValueError):
            store.assign({2}, [("角色甲", 1, 0), ("角色乙", 2, 6)], "花豆")
        self.assertEqual(store.names(), ["金香玉", "九转回魂丹"])
        self.assertEqual(list(store.db.execute("SELECT kind FROM slots ORDER BY rowid")),
                         [(1,), (1,), (2,), (3,)])
        self.assertFalse(list(store.db.execute("SELECT * FROM confirmed")))

    def test_inventory(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        populate(store)
        self.assertEqual(store.roles(), ["角色乙", "角色甲"])
        self.assertEqual(store.names(), ["金香玉", "九转回魂丹"])
        self.assertEqual([r[3:] for r in store.inventory("乙 金")], [("角色乙", 2, 6)])
        self.assertEqual([r[1] for r in store.inventory("甲", True)], ["未知物品"])
        self.assertEqual(list(store.inventory("%")), [])


@unittest.skipUnless(os.environ.get("WAREHOUSE_UI_TEST") == "1", "需要 Tk 图形环境")
class WarehouseUI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = self.root = tk.Tk()
        root.geometry("820x510")
        root.attributes("-alpha", 0)
        self.addCleanup(root.destroy)
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)
        with patch.dict(os.environ, APPDATA=tmp.name):
            self.page = Warehouse(frame)
        self.addCleanup(self.page.store.db.close)
        populate(self.page.store)
        self.page.refresh()
        root.update_idletasks()
        root.after(80, root.quit)
        root.mainloop()

    def test_cancel_before_auto_capture(self):
        p = self.page
        self.assertFalse(p.record_panel.winfo_ismapped())
        p.record_button.invoke()
        self.root.update_idletasks()
        self.assertTrue(p.record_panel.winfo_ismapped())
        p.role.set("角色甲")
        p.auto_button.invoke()
        self.assertTrue(p.running)
        self.assertTrue(p.record_button.instate(["disabled"]))
        self.assertIsNotNone(p.job)
        p.stop_button.invoke()
        self.assertFalse(p.running)
        self.assertIsNone(p.job)
        self.assertFalse(p.auto_button.instate(["disabled"]))
        p.record_button.invoke()
        self.assertFalse(p.record_open)

    def test_role_and_search(self):
        p = self.page
        p.record_button.invoke()
        self.root.update_idletasks()
        p.entry.move(1)
        self.root.update_idletasks()
        self.assertTrue(p.entry.menu.winfo_ismapped())
        p.entry.accept(None)
        self.assertEqual(p.role.get(), "角色乙")
        p.query.set("乙 金")
        p.show_results()
        self.assertEqual(len(p.locations), 1)
        p.tree.selection_set("kind:1")
        with patch.object(p.frame, "clipboard_clear"), patch.object(p.frame, "clipboard_append") as copy:
            p.copy_locations(None)
            copy.assert_called_once_with("金香玉 · 角色乙 · 仓库2 · 2行2列")
        p.clear_search()
        self.assertEqual(len(p.locations), 4)
        p.leave()

    def test_pinyin(self):
        for term in ("hua", "HuaDou", "hd", "dou", "花"):
            self.assertEqual(suggestions(["酒", "花豆"], term), ["花豆"])
        self.page.query.set("jinxiang")
        self.page.show_results()
        self.assertEqual(len(self.page.locations), 2)

    def test_correction_suggestion_requires_confirmation(self):
        from mhxy.warehouse.suggestions import SuggestEntry
        p = self.page
        p.tree.selection_set("slot:3:1:3:角色甲")
        states = []

        def click_choice(button):
            dialog = next(w for w in p.frame.winfo_children() if isinstance(w, tk.Toplevel))
            try:
                body = dialog.winfo_children()[0]
                entry = next(w for w in body.winfo_children() if isinstance(w, SuggestEntry))
                entry.insert(0, "z")
                self.root.update_idletasks()
                index = entry.menu.get(0, "end").index("装备")
                x, y, width, height = entry.menu.bbox(index)
                entry.menu.event_generate("<ButtonPress-1>", x=x+5, y=y+height//2)
                entry.menu.event_generate("<ButtonRelease-1>", x=x+5, y=y+height//2)
                self.root.update_idletasks()
                selected = entry.menu.curselection()
                states.append((entry.get(), entry.menu.get(selected[0]),
                               entry.menu.cget("selectbackground"), p.item_name(3)))
                if button == "改选":
                    idx = entry.menu.get(0, "end").index("装备指南书")
                    x, y, width, height = entry.menu.bbox(idx)
                    entry.menu.event_generate("<ButtonPress-1>", x=x+5, y=y+height//2)
                    states.append(entry.get())
                elif button == "再次点击":
                    x, y, width, height = entry.menu.bbox(selected[0])
                    entry.menu.event_generate("<ButtonPress-1>", x=x+5, y=y+height//2)
                else:
                    next(w for w in body.winfo_children()
                         if w.winfo_class() == "TButton" and w.cget("text") == button).invoke()
            finally:
                if dialog.winfo_exists():
                    dialog.destroy()

        with patch.object(p.store, "correct", return_value=3) as correct:
            self.root.after(100, click_choice, "取消")
            p.correct()
            correct.assert_not_called()
            with patch.object(p, "naming_choices", return_value=["装备", "装备指南书"]):
                self.root.after(100, click_choice, "改选")
                p.correct()
            correct.assert_not_called()
            self.assertEqual(states.pop(), "装备指南书")
            self.root.after(100, click_choice, "确认")
            p.correct()
            correct.assert_called_once_with("角色甲", 1, 3, "装备")
            correct.reset_mock()
            self.root.after(100, click_choice, "再次点击")
            p.correct()
            correct.assert_called_once_with("角色甲", 1, 3, "装备")
        self.assertEqual(states, [("装备", "装备", "#1769c2", "未知物品")] * 4)

    def test_dialog_can_cancel(self):
        def cancel():
            for win in self.page.frame.winfo_children():
                if isinstance(win, tk.Toplevel):
                    from tkinter import ttk
                    for control in win.winfo_children()[0].winfo_children():
                        if isinstance(control, ttk.Button) and control.cget("text") == "确认":
                            control.invoke()
                    win.destroy()
        self.root.after(80, cancel)
        self.assertIsNone(ask_item(self.page.frame, "纠错", "输入物品名称", self.page.store.names))

    def test_merge_cancel_and_correct(self):
        p = self.page
        p.tree.selection_set("kind:2")
        with patch("mhxy.warehouse.desktop.ask_item", return_value="金香玉"), \
                patch("mhxy.warehouse.desktop.messagebox.askyesno", return_value=False) as confirm:
            p.rename()
            confirm.assert_called_once()
        self.assertEqual(p.item_name(2), "九转回魂丹")
        p.tree.selection_set(next(i for i, loc in p.locations.items() if loc[-1] == 3))
        with patch("mhxy.warehouse.desktop.ask_item", return_value="金香玉"), \
                patch.object(p.store, "correct") as correct:
            p.correct()
            correct.assert_called_once_with("角色甲", 1, 3, "金香玉")

    def test_full_inventory_search_and_local_rename(self):
        from tests.test_warehouse_scale import populate as fill
        p = self.page
        p.store.db.close()
        p.store = Store(":memory:")
        self.addCleanup(p.store.db.close)
        fill(p.store)
        p.refresh(force=True)
        self.assertEqual(len(p.locations), 2400)
        self.root.update_idletasks()
        p.tree.yview_moveto(0.4)
        self.root.update_idletasks()
        p.tree.selection_set("kind:1")
        before = p.tree.get_children(), p.tree.yview()
        with patch("mhxy.warehouse.desktop.ask_item", return_value="超级月饼"), \
                patch.object(p.tree, "delete", side_effect=AssertionError), \
                patch.object(p.tree, "insert", side_effect=AssertionError):
            p.rename()
        self.assertEqual((p.tree.get_children(), p.tree.yview()), before)
        sql = []
        p.store.db.set_trace_callback(sql.append)
        with patch("mhxy.warehouse.desktop.Image.open", side_effect=AssertionError):
            p.query.set("角色0 月")
            self.root.after(250, self.root.quit)
            self.root.mainloop()
            self.assertEqual(len(p.locations), 17)
            self.assertTrue(p.tree.item("kind:1", "open"))
            self.assertEqual(int(p.tree.set("kind:1", "count")), 17)
            p.escape_search(None)
            self.assertEqual(len(p.locations), 2400)
        self.assertEqual(sql, [])

    def test_real_slot_photos_and_missing_legacy_image(self):
        p = self.page
        with p.store.db:
            for role, page, slot, color in [("角色甲", 1, 0, "red"), ("角色乙", 2, 6, "blue")]:
                buf = BytesIO()
                Image.new("RGB", (44, 44), color).save(buf, "PNG")
                p.store.db.execute("INSERT INTO slot_images VALUES (?,?,?,?)",
                                   (role, page, slot, buf.getvalue()))
        p.refresh()
        first, second = p.tree.get_children("kind:1")
        self.assertNotEqual(p.tree.item(first, "image"), p.tree.item(second, "image"))
        self.assertEqual(p.tree.item("slot:2:2:8:角色乙", "text"), "缺少原图")
        p.tree.selection_set(first)
        with patch("mhxy.warehouse.desktop.ask_item", return_value="红宝石"):
            p.correct()
        self.assertEqual(len(p.locations), 4)
        self.assertFalse(p.tree.exists(first))

    def test_shift_includes_collapsed_children_for_batch_rename(self):
        p = self.page
        tree = p.tree
        first, middle, last = tree.get_children()
        self.assertFalse(any(tree.item(i, "open") for i in (first, middle, last)))

        def click(iid, modifier=""):
            x, y, width, height = tree.bbox(iid)
            tree.event_generate(f"<{modifier}ButtonPress-1>", x=x+80, y=y+height//2)
            tree.event_generate("<ButtonRelease-1>", x=x+80, y=y+height//2)

        click(first)
        click(last, "Control-")
        self.assertEqual(set(tree.selection()), {first, last})
        click(first)
        click(last, "Shift-")
        self.assertEqual(tree.selection(), (first, *tree.get_children(first), middle,
                                           *tree.get_children(middle), last))
        with patch("mhxy.warehouse.desktop.ask_item", return_value=None) as ask:
            tree.event_generate("<<WarehouseRename>>")
            ask.assert_called_once()

    def test_ctrl_deselect_group_and_focus(self):
        p = self.page
        tree = p.tree
        first, middle, last = tree.get_children()
        tree.item(first, open=True)
        self.root.update_idletasks()
        p.search.focus_force()
        tree.focus(tree.get_children(first)[0])
        tree.selection_set(first, *tree.get_children(first), middle)
        x, y, width, height = tree.bbox(first)
        tree.event_generate("<Control-ButtonPress-1>", x=x+80, y=y+height//2)
        self.assertEqual(tree.selection(), (middle,))
        self.assertIs(self.root.focus_get(), tree)
        self.assertEqual(tree.focus(), first)
        with patch("mhxy.warehouse.desktop.ask_item", return_value=None) as ask:
            tree.event_generate("<<WarehouseRename>>")
            ask.assert_called_once()

    def test_expand_all(self):
        p = self.page
        tree = p.tree
        first, middle, last = tree.get_children()
        p.expand_button.invoke()
        self.assertTrue(all(tree.item(i, "open") for i in tree.get_children()))
        tree.selection_set(middle)
        tree.selection_add(*tree.get_children(first))
        p.collapse_button.invoke()
        self.assertEqual(tree.selection(), (middle,))
        self.assertFalse(any(tree.item(i, "open") for i in tree.get_children()))
        p.query.set("金")
        p.show_results()
        p.collapse_button.invoke()
        self.assertFalse(tree.item("kind:1", "open"))
        p.expand_button.invoke()
        self.assertTrue(tree.item("kind:1", "open"))
        p.view_button.invoke()
        self.assertTrue(p.expand_button.instate(["disabled"]))

    def test_shift_slots_across_groups(self):
        p = self.page
        tree = p.tree
        first, middle, last = tree.get_children()
        tree.item(first, open=True)
        tree.item(middle, open=True)
        start = tree.get_children(first)[0]
        end = tree.get_children(middle)[0]
        tree.focus(start)
        tree.selection_set(start)
        tree.see(end)
        self.root.update_idletasks()
        x, y, width, height = tree.bbox(end)
        tree.event_generate("<Shift-ButtonPress-1>", x=x+90, y=y+height//2)
        self.assertEqual(tree.selection(), (start, end))

    def test_dismiss_suggestions_on_blank_click(self):
        p = self.page
        p.record_button.invoke()
        self.root.update_idletasks()
        for entry in (p.search, p.entry):
            entry.show()
            self.assertTrue(entry.menu.winfo_manager())
            p.frame.event_generate("<ButtonPress-1>", x=1, y=1)
            self.assertFalse(entry.menu.winfo_manager())
            entry.show()
            self.root.update_idletasks()
            x, y, width, height = entry.menu.bbox(0)
            entry.menu.event_generate("<ButtonPress-1>", x=x+2, y=y+height//2)
            self.assertTrue(entry.get())

    def test_f2_moves_only_selected_slot(self):
        p = self.page
        db = p.store.db
        db.execute("INSERT INTO slot_images SELECT '角色甲',1,0,icon FROM kinds WHERE id=1")
        p.refresh()
        p.tree.item("kind:1", open=True)
        p.tree.selection_set("slot:1:1:0:角色甲")
        p.tree.focus_force()
        self.root.after(60, self.root.quit)
        self.root.mainloop()
        with patch("mhxy.warehouse.desktop.ask_item", return_value="九转回魂丹"), \
                patch("mhxy.warehouse.desktop.messagebox.askyesno", return_value=False):
            self.assertIs(self.root.focus_get(), p.tree)
            self.assertIn("<Key-F2>", p.tree.event_info("<<WarehouseRename>>"))
            p.tree.event_generate("<<WarehouseRename>>")
        self.assertIn("slot:2:1:0:角色甲", p.locations)
        self.assertIn("slot:1:2:6:角色乙", p.locations)
        self.assertEqual(len(p.locations), 4)
        self.assertEqual(len(p.index.groups), 3)
    def test_f2_multiple_slots_and_mixed_selection(self):
        p = self.page
        db = p.store.db
        db.execute("INSERT INTO slot_images SELECT role,page,slot,icon FROM slots "
                   "JOIN kinds ON kind=id")
        p.refresh()
        tree = p.tree
        tree.item("kind:1", open=True)
        tree.see("slot:1:1:0:角色甲")
        self.root.update_idletasks()
        first, second = tree.get_children("kind:1")
        for modifier in ("Shift-", "Control-"):
            tree.selection_set(first)
            tree.focus(first)
            x, y, width, height = tree.bbox(second)
            # Separate clicks in Tk's event clock to avoid a simulated double-click.
            tree.event_generate(f"<{modifier}ButtonPress-1>", x=x+90, y=y+height//2,
                                time=1000 if modifier == "Shift-" else 3000)
            tree.event_generate("<ButtonRelease-1>", x=x+90, y=y+height//2,
                                time=1010 if modifier == "Shift-" else 3010)
            self.assertEqual(tree.selection(), (first, second))
            with patch("mhxy.warehouse.desktop.ask_item", return_value=None) as ask:
                tree.event_generate("<<WarehouseRename>>")
                ask.assert_called_once()
        p.tree.selection_set("slot:1:1:0:角色甲", "slot:2:2:8:角色乙")
        with patch("mhxy.warehouse.desktop.ask_item", return_value="花豆"):
            p.tree.event_generate("<<WarehouseRename>>")
        self.assertEqual(len(p.tree.get_children("kind:4")), 2)
        self.assertIn("slot:1:2:6:角色乙", p.locations)
        p.tree.selection_set("kind:4", "slot:4:1:0:角色甲", "slot:3:1:3:角色甲")
        with patch("mhxy.warehouse.desktop.ask_item", return_value="金香玉"), \
                patch("mhxy.warehouse.desktop.messagebox.askyesno", return_value=True):
            p.tree.event_generate("<<WarehouseRename>>")
        self.assertEqual(len(p.tree.get_children("kind:1")), 4)

    def test_merge_shows_current_name_before_alias(self):
        p = self.page
        db = p.store.db
        db.execute("INSERT INTO slot_images SELECT '角色甲',1,0,icon FROM kinds WHERE id=1")
        p.store.rename(1, "如意丹")
        p.store.rename(2, "二药")
        p.store.rename(1, "二药")
        p.query.set("如意丹")
        p.show_results()
        self.assertEqual(p.tree.item("slot:2:1:0:角色甲", "text"), "二药（原名如意丹）")
        self.assertEqual(len(p.locations), 1)

    def test_full_inventory_merge_and_original_name_search(self):
        from tests.test_warehouse_scale import populate as fill
        p = self.page
        p.store.db.close()
        p.store = Store(":memory:")
        self.addCleanup(p.store.db.close)
        fill(p.store)
        p.refresh(force=True)
        p.tree.selection_set("kind:1", "kind:2")
        with patch("mhxy.warehouse.desktop.ask_item", return_value="宝石"), \
                patch("mhxy.warehouse.desktop.messagebox.askyesno", return_value=True):
            p.rename()
        p.query.set("角色0 宝石")
        p.show_results()
        self.assertEqual(len(p.locations), 34)
        p.query.set("角色0 类别2 宝石")
        p.show_results()
        self.assertEqual(len(p.locations), 17)
        p.clear_search()
        self.assertEqual(len(p.locations), 2400)

    def test_batch_dialog_live_suggestions(self):
        from mhxy.warehouse.suggestions import SuggestEntry
        p = self.page
        p.tree.selection_set("kind:1", "kind:2")
        states = []
        layout = []
        chosen = []
        def type_names():
            dialog = next(w for w in p.frame.winfo_children() if isinstance(w, tk.Toplevel))
            try:
                body = dialog.winfo_children()[0]
                entry = next(w for w in body.winfo_children() if isinstance(w, SuggestEntry))
                entry.focus_force()
                self.root.update_idletasks()
                buttons = {w.cget("text"): w.winfo_x() for w in body.winfo_children()
                           if w.winfo_class() == "TButton"}
                entry.menu.yview_moveto(1)
                layout.append((buttons["确认"] < buttons["取消"], entry.menu.yview()[0] > 0))
                for text in ("金", "香", "无", None, ""):
                    if text is None:
                        entry.delete(entry.index("end")-1, "end")
                    elif text:
                        entry.insert("end", text)
                    else:
                        entry.delete(0, "end")
                    states.append(entry.menu.get(0, "end"))
                entry.variable.set("金")
                self.root.update_idletasks()
                idx = entry.menu.get(0, "end").index("金香玉")
                x, y, width, height = entry.menu.bbox(idx)
                entry.menu.event_generate("<ButtonPress-1>", x=x+4, y=y+height//2)
                chosen.append((entry.get(), entry.menu.curselection(), entry.menu.cget("selectbackground")))
                entry.insert("end", "无")
                chosen.append(entry.menu.curselection())
            finally:
                dialog.destroy()
        self.root.after(150, type_names)
        p.rename()
        self.assertIn("金香玉", states[0])
        self.assertIn("金创药", states[0])
        self.assertEqual(states[1], ("金香玉",))
        self.assertEqual(layout, [(True, True)])
        self.assertEqual(states[2], ())
        self.assertEqual(states[3], states[1])
        self.assertIn("九转回魂丹", states[4])
        self.assertEqual(chosen, [("金香玉", (0,), "#1769c2"), ()])

    def test_role_overview_and_detail(self):
        p = self.page
        p.view_button.invoke()
        self.assertTrue(p.overview)
        self.assertEqual(set(p.roles), {"角色甲", "角色乙"})
        self.assertEqual(p.tree.get_children("kind:1"), ())
        self.assertEqual(p.tree.set("kind:1", "count"), "待核")
        p.query.set("金 乙")
        p.show_results()
        for i, role in enumerate(p.roles):
            self.assertEqual(str(p.tree.set("kind:1", f"owner{i}")), "待核" if role == "角色乙" else "—")
        p.open_selection(None)
        self.assertFalse(p.overview)
        self.assertEqual(p.tree.get_children("kind:1"), ("slot:1:2:6:角色乙",))
        self.assertTrue(p.tree.item("kind:1", "open"))
        p.clear_search()
        self.assertEqual(len(p.locations), 4)

    def test_five_roles_overview_uses_cached_inventory(self):
        p = self.page
        with p.store.db:
            p.store.db.executemany("INSERT INTO slots VALUES (?,?,?,?)",
                                   [(role, 1, 0, 1) for role in ("角色丙", "角色丁", "角色戊")])
            p.store.db.execute("""INSERT INTO slot_images
                SELECT role,page,slot,icon FROM slots JOIN kinds ON kind=id""")
        p.refresh()
        sql = []
        p.store.db.set_trace_callback(sql.append)
        p.view_button.invoke()
        p.query.set("金香玉")
        p.show_results()
        self.assertEqual(len(p.roles), 5)
        self.assertEqual(int(p.tree.set("kind:1", "count")), 5)
        self.assertEqual([int(p.tree.set("kind:1", f"owner{i}")) for i in range(5)], [1]*5)
        p.open_selection(None)
        self.assertEqual(len(p.tree.get_children("kind:1")), 5)
        self.assertEqual(sql, [])

    def test_page_entry_selects_previous_query(self):
        p = self.page
        p.query.set("月饼")
        p.tree.focus_force()
        p.enter()
        self.root.update_idletasks()
        self.assertIs(self.root.focus_get(), p.search)
        self.assertTrue(p.search.selection_present())
        p.search.delete("sel.first", "sel.last")
        p.search.insert(0, "金香玉")
        self.assertEqual(p.query.get(), "金香玉")

    def test_owner_dropdown_is_exact_and_independent_of_recording(self):
        p = self.page
        p.role.set("角色乙")
        p.store.db.execute("INSERT INTO slots VALUES ('角色甲2',1,1,1)")
        p.refresh()
        p.owner_box.current(p.roles.index("角色甲")+1)
        p.owner_box.event_generate("<<ComboboxSelected>>")
        p.query.set("金")
        p.show_results()
        self.assertEqual(len(p.locations), 1)
        self.assertEqual(p.role.get(), "角色乙")
        p.view_button.invoke()
        self.assertEqual(p.visible_roles, ("角色甲",))
        p.clear_search()
        self.assertEqual(len(p.locations), 5)
        self.assertEqual(p.owner_box.get(), "全部角色")

    def test_stack_totals_with_filter_and_missing_photo(self):
        from tests.test_warehouse_quantity import badges, png
        p = self.page
        images = badges()
        with p.store.db:
            p.store.db.execute("INSERT INTO slot_images VALUES ('角色甲',1,0,?)", (png(images[0]),))
        p.query.set("金香玉")
        p.refresh()
        self.assertEqual(p.tree.set("kind:1", "count"), "998+?")
        with p.store.db:
            p.store.db.execute("INSERT INTO slot_images VALUES ('角色乙',2,6,?)", (png(images[1]),))
        p.refresh()
        self.assertEqual(int(p.tree.set("kind:1", "count")), 1992)
        self.assertEqual(int(p.tree.set("slot:1:2:6:角色乙", "count")), 994)
        self.assertIn("2 格 · 1992 件", p.summary.get())
        with patch("mhxy.warehouse.search.quantity", side_effect=AssertionError):
            p.view_button.invoke()
            p.owner_box.current(p.roles.index("角色乙")+1)
            p.select_owner(None)
            self.assertEqual(int(p.tree.set("kind:1", "owner0")), 994)
            self.assertEqual(int(p.tree.set("kind:1", "count")), 994)
