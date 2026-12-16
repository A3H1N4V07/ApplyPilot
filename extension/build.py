"""Package the extension for one exact ApplyPilot website origin."""

import argparse
import json
import zipfile
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", required=True, help="Exact hosted HTTPS origin, e.g. https://applypilot.example.com")
    parser.add_argument("--output", type=Path, default=ROOT / "applypilot-extension.zip")
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.password or origin.path or origin.query or origin.fragment or origin.port not in (None, 443):
        parser.error("--origin must be one exact HTTPS origin without a path or trailing slash")
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    manifest["externally_connectable"]["matches"].append(args.origin + "/*")
    next(c for c in manifest["content_scripts"] if "bridge.js" in c["js"])["matches"].append(args.origin + "/*")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        for name in ("background.js", "content.js", "jobs.js", "bridge.js", "picker.js"):
            archive.write(ROOT / name, name)
    print(args.output)


if __name__ == "__main__":
    main()
