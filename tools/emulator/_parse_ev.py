import os
import re

p = os.path.join(os.environ["TEMP"], "tg_ev.txt")
txt = open(p, encoding="utf-8", errors="replace").read()
blocks = re.split(r"(?=add device \d+:)", txt)
for b in blocks:
    if "ABS_MT_POSITION_X" in b:
        print("\n".join(b.split("\n")[:3]))
        print("  BTN_TOUCH:", "BTN_TOUCH" in b,
              "X:", re.findall(r"ABS_MT_POSITION_X.*max (\d+)", b),
              "Y:", re.findall(r"ABS_MT_POSITION_Y.*max (\d+)", b),
              "slot:", "ABS_MT_SLOT" in b)
