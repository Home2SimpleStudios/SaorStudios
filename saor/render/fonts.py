"""Bundled fonts: listing and the font-resolution rule shared with the browser (ARCHITECTURE 5.9).

Every .ttf/.otf/.woff2 file in `render/fonts/` is a font. Family and style come
from the file's own name table (read by Pillow), so dropping in another static
font file is all it takes to add one. The browser loads the same files through
/api/fonts + /fonts/<file>, which is what makes text metrics match.
"""

from pathlib import Path

from PIL import ImageFont

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FONT_SUFFIXES = {".ttf": "font/ttf", ".otf": "font/otf", ".woff2": "font/woff2"}
DEFAULT_FAMILY = "Inter"
WEIGHT_NAMES = {
    "thin": 100, "hairline": 100, "extralight": 200, "ultralight": 200, "light": 300,
    "regular": 400, "normal": 400, "book": 400, "": 400, "medium": 500,
    "semibold": 600, "demibold": 600, "bold": 700, "extrabold": 800, "ultrabold": 800,
    "black": 900, "heavy": 900,
}


def _style_of(style_name):
    """('Bold Italic') -> (700, True). Unknown weight words count as regular."""
    words = style_name.lower().replace("-", " ").split()
    italic = "italic" in words or "oblique" in words
    key = "".join(w for w in words if w not in ("italic", "oblique"))
    return WEIGHT_NAMES.get(key, 400), italic


class FontRegistry:
    def __init__(self, directory=FONT_DIR):
        self.directory = Path(directory)
        self.families = {}   # lower-case family -> {"family": name, "styles": [style dicts]}
        for path in sorted(self.directory.iterdir()) if self.directory.is_dir() else []:
            if path.suffix.lower() not in FONT_SUFFIXES:
                continue
            family, style_name = ImageFont.truetype(str(path), 12).getname()
            weight, italic = _style_of(style_name or "")
            entry = self.families.setdefault(family.lower(), {"family": family, "styles": []})
            entry["styles"].append({"weight": weight, "italic": italic, "file": path.name,
                                    "url": f"/fonts/{path.name}"})
        for entry in self.families.values():
            entry["styles"].sort(key=lambda s: (s["weight"], s["italic"]))

    def list(self):
        """The /api/fonts shape: [{family, styles: [{weight, italic, file, url}]}], sorted by family."""
        return [{"family": e["family"], "styles": [dict(s) for s in e["styles"]]}
                for _, e in sorted(self.families.items())]

    def resolve(self, family, weight, italic):
        """Font file for a text style: family case-insensitively (unknown -> Inter), then the
        styles with matching italic if any exist, then the nearest weight (ties -> heavier)."""
        entry = self.families.get(str(family).lower()) or self.families.get(DEFAULT_FAMILY.lower())
        if entry is None:
            raise FileNotFoundError(f"no fonts found in {self.directory}")
        styles = [s for s in entry["styles"] if s["italic"] == bool(italic)] or entry["styles"]
        best = min(styles, key=lambda s: (abs(s["weight"] - weight), -s["weight"]))
        return self.directory / best["file"]

    def path_of(self, file_name):
        """Path of a listed font file (for GET /fonts/<file>), or None."""
        for entry in self.families.values():
            for style in entry["styles"]:
                if style["file"] == file_name:
                    return self.directory / file_name
        return None
