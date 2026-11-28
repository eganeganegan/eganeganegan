from xml.etree.ElementTree import Element, SubElement, indent, tostring

WIDTH = 760
FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"


def attributes(values):
    return {
        key.replace("_", "-"): (f"{value:.2f}" if isinstance(value, float) else str(value))
        for key, value in values.items()
    }


class Panel:
    def __init__(self, theme, title, detail, height, width=WIDTH, right=None):
        self.theme, self.width, self.height = theme, width, height
        self.root = Element(
            "svg",
            attributes(
                dict(
                    xmlns="http://www.w3.org/2000/svg",
                    width=width,
                    height=height,
                    viewBox=f"0 0 {width} {height}",
                    role="img",
                    aria_label=title,
                    font_family=FONT,
                )
            ),
        )
        self.add("title").text = title
        self.add("desc").text = detail
        self.rect(0.5, 0.5, width - 1, height - 1, theme.panel, stroke=theme.border)
        self.rect(1, 1, width - 2, 30, theme.bg)
        self.line(0, 31, width, 31, theme.border)
        self.text(14, 20, title, fill=theme.green, size=12)
        if right:
            self.text(width - 14, 20, right, fill=theme.dim, anchor="end", size=10)

    def add(self, tag, **props):
        return SubElement(self.root, tag, attributes(props))

    def rect(self, x, y, width, height, fill, **props):
        return self.add("rect", x=x, y=y, width=width, height=height, fill=fill, **props)

    def line(self, x1, y1, x2, y2, color, **props):
        return self.add("line", x1=x1, y1=y1, x2=x2, y2=y2, stroke=color, **props)

    def circle(self, x, y, radius, fill, **props):
        return self.add("circle", cx=x, cy=y, r=radius, fill=fill, **props)

    def text(self, x, y, text, *, fill=None, size=12, anchor="start", **props):
        item = self.add(
            "text",
            x=x,
            y=y,
            fill=fill or self.theme.text,
            font_size=size,
            text_anchor=anchor,
            **props,
        )
        item.text = str(text)
        return item

    def bytes(self):
        indent(self.root)
        return tostring(self.root, encoding="utf-8", xml_declaration=True) + b"\n"


def shorten(text, width):
    text = str(text)
    return text if len(text) <= width else text[: width - 1] + "…"


def blend(base, accent, amount):
    channels = [
        round(int(base[i : i + 2], 16) * (1 - amount) + int(accent[i : i + 2], 16) * amount)
        for i in (1, 3, 5)
    ]
    return "#" + "".join(f"{channel:02x}" for channel in channels)
