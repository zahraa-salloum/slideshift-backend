"""Bundle specs/*.json into specs_bundle.js, so view.html opens straight from disk (no server)."""
import json
from pathlib import Path

here = Path(__file__).parent
specs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((here / "specs").glob("*.json"))}
(here / "specs_bundle.js").write_text("window.SPECS = " + json.dumps(specs, ensure_ascii=False) + ";\n", encoding="utf-8")
print(len(specs), "specs bundled")
