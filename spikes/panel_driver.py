"""Drive the real Push/Pull task panel from a GUI test script.

Sets the distance through the panel's own spin box (so the live-preview
signal path runs) and presses OK or Cancel through the task view's real
button box, not by calling accept()/reject() directly.
"""
import FreeCADGui as Gui
from PySide import QtGui

from freehand.taskpanel import active_panel

# Under QT_QPA_PLATFORM=offscreen, FreeCAD 1.1.4 can deadlock in a GUI test
# (measured with gdb, about 1 run in 10, more under load): a recompute
# error (e.g. the panel previewing an invalid distance) queues a pop-up
# notification; NotificationArea::showInNotificationArea() shows it while
# holding its mutex; QWidget::raise() makes the offscreen plugin emit the
# uncategorized Qt warning "This plugin does not support raise()"; FreeCAD's
# Qt message handler sends that to the console, whose NotificationArea
# observer calls pushNotification(), which waits on the same mutex.
# Turning the pop-ups off via the NonIntrusiveNotificationsEnabled
# preference at runtime did not help (measured), so filter the warning out
# before it reaches FreeCAD's handler. Only uncategorized ("default")
# warnings are dropped. See CLAUDE.md "Task panel".
from PySide import QtCore as _QtCore  # noqa: E402

_QtCore.QLoggingCategory.setFilterRules("default.warning=false")



def panel():
    p = active_panel()
    assert p is not None, "no Push/Pull task panel is open"
    return p


def type_distance(value):
    """Set the distance in the panel's spin box, as typing would."""
    panel().distance.setProperty("rawValue", float(value))


def _qtest():
    try:  # FreeCAD's PySide shim has no QtTest; use the real binding
        from PySide6.QtTest import QTest
    except ImportError:
        from PySide2.QtTest import QTest
    return QTest


def press_key(key):
    """Press a key in the distance box (e.g. QtCore.Qt.Key_Up)."""
    sb = panel().distance
    sb.setFocus()
    _qtest().keyClick(sb, key)
    QtGui.QApplication.processEvents()


def wheel(notches):
    """Turn the mouse wheel over the distance box (positive is up)."""
    from PySide import QtCore
    sb = panel().distance
    sb.setFocus()
    pos = QtCore.QPointF(sb.width() / 2, sb.height() / 2)
    ev = QtGui.QWheelEvent(pos, sb.mapToGlobal(pos), QtCore.QPoint(0, 0),
                           QtCore.QPoint(0, 120 * notches), QtCore.Qt.NoButton,
                           QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False)
    QtGui.QApplication.sendEvent(sb, ev)
    QtGui.QApplication.processEvents()


def click_up_arrow():
    """Click the distance box's own up arrow with the mouse."""
    from PySide import QtCore
    sb = panel().distance
    opt = QtGui.QStyleOptionSpinBox()
    opt.initFrom(sb)
    opt.subControls = QtGui.QStyle.SC_SpinBoxUp | QtGui.QStyle.SC_SpinBoxDown
    opt.stepEnabled = sb.stepEnabled()
    rect = sb.style().subControlRect(QtGui.QStyle.CC_SpinBox, opt,
                                     QtGui.QStyle.SC_SpinBoxUp, sb)
    _qtest().mouseClick(sb, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, rect.center())
    QtGui.QApplication.processEvents()


def type_text(text):
    """Type text into the spin box's line edit, keystroke by keystroke, as
    a user would (units and arithmetic are parsed by Gui::QuantitySpinBox)."""
    from PySide import QtCore
    QTest = _qtest()
    sb = panel().distance
    sb.setFocus()
    sb.selectAll()
    QTest.keyClick(sb, QtCore.Qt.Key_Delete)
    QTest.keyClicks(sb, text)
    QtGui.QApplication.processEvents()


def pick(doc_name, obj_name, sub):
    """Click a sub-element in the 3D view while the panel is open. Pass the
    path a real click produces: the top-level object and the full sub-path,
    e.g. ("Body", "PushPull.Face6") for a feature inside a Body."""
    Gui.Selection.addSelection(doc_name, obj_name, sub)
    for _ in range(5):  # the panel handles picks on the next event-loop turn
        QtGui.QApplication.processEvents()


def _button(which):
    # The task view's own OK/Cancel live in a Gui::TaskView::TaskEditControl.
    # Not filtered on visibility: a GUI-mode script runs before the main
    # window is first shown, so nothing counts as visible yet.
    for box in Gui.getMainWindow().findChildren(QtGui.QDialogButtonBox):
        if box.parent().metaObject().className() != "Gui::TaskView::TaskEditControl":
            continue
        b = box.button(which)
        if b is not None and b.isEnabled():
            return b
    raise AssertionError(f"no visible task dialog button {which}")


def press_ok():
    _button(QtGui.QDialogButtonBox.Ok).click()
    QtGui.QApplication.processEvents()


def press_cancel():
    _button(QtGui.QDialogButtonBox.Cancel).click()
    QtGui.QApplication.processEvents()


def push_pull(doc_name, obj_name, sub, value):
    """Select a face, run the command, enter a distance, press OK."""
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc_name, obj_name, sub)
    Gui.runCommand("Freehand_PushPull")
    type_distance(value)
    press_ok()
    assert active_panel() is None, "OK did not close the panel: " + repr(
        Gui.Control.activeDialog())


def as_shape(obj):
    """Replace a recomputed Part::Box / Part::Cylinder with a plain
    Part::Feature of the same name and shape (placement included). A
    push/pull on a plain primitive edits the primitive itself
    (freehand/primitive.py); tests of the Body path use this to push a
    solid that isn't one."""
    doc = obj.Document
    name = obj.Name
    shape = obj.Shape.copy()
    doc.removeObject(name)
    new = doc.addObject("Part::Feature", name)
    new.Shape = shape
    doc.recompute()
    return new
