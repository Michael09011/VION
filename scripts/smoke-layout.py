"""Render the desktop and programme timeline with local synthetic content."""
import argparse
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
from xml.etree import ElementTree

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from vion.desktop import Desktop
from vion.library import Channel, Library
from vion.timeline import Timeline

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("video", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--language", choices=("en", "ko", "ja"), default="en")
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)

temporary = tempfile.TemporaryDirectory()
root = Path(temporary.name)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(root))
surface = QSurfaceFormat()
surface.setVersion(3, 2)
surface.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
QSurfaceFormat.setDefaultFormat(surface)
app = QApplication([sys.argv[0]])
app.setOrganizationName("VIONLayoutSmoke")
app.setApplicationName("VIONLayoutSmoke")
QSettings().setValue("language", args.language)
library = Library(root / "library.sqlite3")
names = (
    ("Studio One", "Documentary", ("Into the Blue", "Coastal Lab", "Nature After Dark")),
    ("Metro News", "News", ("The Morning Report", "City Roundup", "The World Today")),
    ("Cinema Replay", "Movies", ("Behind the Frame", "Feature Presentation", "Director's Notes")),
    ("Field Sports", "Sports", ("Match Centre", "Full Time", "Weekend Highlights")),
    ("Night Radio", "Music", ("Late Night Sessions", "In the Studio", "Sound Check")),
)
channels = [
    Channel(str(index), name, args.video.resolve().as_posix(), category=category, epg_id=str(index), live=False)
    for index, (name, category, _) in enumerate(names)
]
library.save("Layout fixtures", "local", str(root), channels)
window = Desktop([], argparse.Namespace(decoder=None, probe=False), library)
window.inspect()
now = datetime.now().astimezone()
stamp = now.replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(minutes=-35)
tree = ElementTree.Element("tv")
for index, (name, _, titles) in enumerate(names):
    station = ElementTree.SubElement(tree, "channel", id=str(index))
    ElementTree.SubElement(station, "display-name").text = name
    for slot in range(33):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=(slot - 1) * 48 + (index % 3) * 8)
        end = start + timedelta(minutes=48)
        row = ElementTree.SubElement(tree, "programme", {
            "channel": str(index), "start": start.strftime("%Y%m%d%H%M%S %z"),
            "stop": end.strftime("%Y%m%d%H%M%S %z"),
        })
        ElementTree.SubElement(row, "title").text = titles[slot % len(titles)]
        ElementTree.SubElement(row, "desc").text = "Synthetic programme used to test the VION layout."
guide_file = root / "fixture.xml"
ElementTree.ElementTree(tree).write(guide_file, encoding="utf-8")
window.guide.save("Fixture schedules", str(guide_file), False, 10)
window.show()
window.resize(1260, 760)


def screenshot(widget, name):
    assert widget.grab().save(str(args.output / f"VION-0.2-{args.language}-{name}.png"))


def play():
    screenshot(window, "empty")
    index = next(row.id for row in window.entries if row.channel.name == "Studio One")
    window.activate(index)
    window.refresh_programme_labels()
    QTimer.singleShot(1500, lambda: checked(wide))


def verify_video():
    assert window.video.isVisible()
    assert window.state.get("hwdec") == "videotoolbox-copy", window.state
    frame = window.video.grabFramebuffer()
    assert len({frame.pixel(x, frame.height() // 2) for x in range(10, frame.width(), 20)}) > 1


def wide():
    verify_video()
    assert 170 <= window.navigation.width() <= 280
    assert window.browser.isVisible()
    screenshot(window, "wide")
    window.resize(790, 500)
    QTimer.singleShot(500, lambda: checked(compact))


def compact():
    verify_video()
    assert window.navigation.width() == 58
    screenshot(window, "compact")
    window.toggle_browser()
    window.resize(600, 385)
    QTimer.singleShot(450, lambda: checked(focus))


def focus():
    verify_video()
    assert not window.browser.isVisible()
    screenshot(window, "focus")
    window.resize(1260, 760)
    QTimer.singleShot(400, lambda: checked(guide))


def guide():
    def capture():
        dialog = app.activeModalWidget()
        assert dialog is not None
        timeline = dialog.findChild(Timeline)
        assert timeline and len(timeline.rows) == len(names)
        assert any(len(row[1]) >= 3 for row in timeline.rows)
        timeline.horizontalScrollBar().setValue(timeline.position(int(stamp.timestamp())) - 60)
        app.processEvents()
        assert timeline.hit_boxes
        _, row, column = timeline.hit_boxes[0]
        timeline.choose(row, column)
        app.processEvents()
        screenshot(dialog, "epg")
        dialog.accept()

    QTimer.singleShot(850, lambda: checked(capture))
    window.open_guide()
    window.close()
    print(f"{args.language}: empty, wide, compact, channels-hidden and multi-channel EPG screenshots captured")


def checked(action):
    try:
        action()
    except Exception as error:
        print(repr(error), file=sys.stderr)
        if dialog := app.activeModalWidget():
            dialog.reject()
        window.close()
        app.exit(1)


QTimer.singleShot(450, lambda: checked(play))
status = app.exec()
temporary.cleanup()
sys.exit(status)
