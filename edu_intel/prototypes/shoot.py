"""Screenshots of a prototype at given times with headless Edge: python shoot.py <spec> <t> [<t> ...] [--theme paper]."""
import subprocess
import sys
from pathlib import Path

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
here = Path(__file__).resolve().parent
out = here / "shots"
out.mkdir(exist_ok=True)


def shoot(spec: str, t: float, theme: str = "board", level: str = "") -> Path:
    target = out / f"{spec}_{t:g}{'_' + theme if theme != 'board' else ''}{'_' + level if level else ''}.png"
    url = (here / "view.html").as_uri() + f"?spec={spec}&shot=1&t={t}&theme={theme}" + (f"&level={level}" if level else "")
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
                    "--window-size=1600,900", f"--screenshot={target}", "--virtual-time-budget=3000", url],
                   check=True, capture_output=True, timeout=60)
    return target


if __name__ == "__main__":
    args = sys.argv[1:]
    theme = "board"
    if "--theme" in args:
        i = args.index("--theme"); theme = args[i + 1]; del args[i:i + 2]
    for t in args[1:]:
        print(shoot(args[0], float(t), theme))
