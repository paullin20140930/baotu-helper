"""Small four-function desk calculator for the floating toolbar."""
from decimal import Decimal, DecimalException
import operator
import tkinter as tk

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}


class Calculator:
    def __init__(self):
        self.value = None
        self.op = ""
        self.entry = ""

    def press(self, key):
        if key == "C":
            self.__init__()
        elif key == "⌫":
            self.entry = self.entry[:-1]
        elif key in "0123456789.":
            if not self.op:
                self.value = None
            if key == ".":
                if "." not in self.entry:
                    self.entry = (self.entry or "0") + "."
            elif len(self.entry.replace(".", "")) < 10:
                self.entry = ("" if self.entry == "0" else self.entry) + key
        elif key in OPS or key == "=":
            if self.entry:
                number = Decimal(self.entry)
                if self.op == "/" and not number:
                    self.__init__()
                    return "不能除以零"
                try:
                    self.value = OPS[self.op](self.value, number) if self.op else number
                except DecimalException:
                    self.__init__()
                    return "超出范围"
                self.entry = ""
            if self.value is None:
                self.value = Decimal(0)
            self.op = "" if key == "=" else key
        return self.entry or format(self.value or Decimal(0), ".10g")


def calculator_position(anchor_x, anchor_y, anchor_width, width, height):
    """Right-align a calculator directly above the floating status window."""
    return max(0, anchor_x + anchor_width - width), max(0, anchor_y - height)


def open_calculator(root, anchor):
    win = tk.Toplevel(root)
    win.withdraw()
    win.title("梦幻助手 · 计算器")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    win.configure(bg="#142a39", padx=6, pady=6)
    calc = Calculator()
    display = tk.Label(win, text="0", anchor="e", bg="#142a39", fg="white",
                       font=("Consolas", 16), padx=6, pady=8)
    display.grid(row=0, column=0, columnspan=4, sticky="ew")

    def press(key):
        result = calc.press(key)
        display.configure(text=result + (" " + calc.op if calc.op and not calc.entry else ""))

    for row, keys in enumerate(("C⌫÷×", "789−", "456+", "123=", "0."), 1):
        for col, symbol in enumerate(keys):
            key = {"÷": "/", "×": "*", "−": "-"}.get(symbol, symbol)
            color = "#08766e" if key == "=" else "#29495a" if key in OPS else "#203949"
            button = tk.Button(win, text=symbol, width=5, pady=5, relief="flat", bg=color,
                               fg="white", activebackground="#386578", activeforeground="white",
                               font=("Microsoft YaHei UI", 11), takefocus=False,
                               command=lambda k=key: press(k))
            button.grid(row=row, column=col*2 if row == 5 else col, sticky="nsew",
                        rowspan=2 if key == "=" else 1, columnspan=2 if key == "0" else 1,
                        padx=1, pady=1)

    def keyboard(event):
        if event.keysym == "Escape":
            win.destroy()
            return "break"
        key = {"Return": "=", "KP_Enter": "=", "BackSpace": "⌫",
               "Delete": "C", "c": "C"}.get(event.keysym, event.char)
        if key and key in "0123456789.+-*/=C⌫":
            press(key)
            return "break"

    win.bind("<KeyPress>", keyboard)
    win.update_idletasks()
    x, y = calculator_position(anchor.winfo_rootx(), anchor.winfo_rooty(), anchor.winfo_width(),
                               win.winfo_reqwidth(), win.winfo_reqheight())
    win.geometry(f"+{x}+{y}")
    win.deiconify()
    win.focus_force()
    return win
