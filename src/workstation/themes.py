from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    bg: str
    panel: str
    border: str
    text: str
    dim: str
    green: str
    amber: str
    blue: str
    lilac: str
    heat: tuple[str, ...]

    @property
    def accents(self):
        return (self.green, self.amber, self.blue, self.lilac)


THEMES = {
    "dark": Theme(
        "#0D1110",
        "#141B17",
        "#303D35",
        "#C4D0C7",
        "#91A196",
        "#8EB59A",
        "#BAA16F",
        "#829FAE",
        "#AC9BB0",
        ("#252E29", "#3D5749", "#567D66", "#7CA78A", "#B5D1BA"),
    ),
    "light": Theme(
        "#EEF0E8",
        "#F7F8F2",
        "#B3BDB1",
        "#23362C",
        "#4E6356",
        "#38674A",
        "#775520",
        "#325D71",
        "#695171",
        ("#E1E8DE", "#BBD1BE", "#8DB093", "#588567", "#30543F"),
    ),
}
