"""Forward Android picker results through Qt's Activity implementation."""
from pathlib import Path
import sys


activity = (
    Path(sys.argv[1])
    / "pythonforandroid/bootstraps/qt/build/src/main/java/org/kivy/android/PythonActivity.java"
)
source = activity.read_text()
before = """    protected void onActivityResult(int requestCode, int resultCode, Intent intent) {
        if (this.activityResultListeners == null) return;
        this.onResume();"""
after = """    protected void onActivityResult(int requestCode, int resultCode, Intent intent) {
        super.onActivityResult(requestCode, resultCode, intent);
        if (this.activityResultListeners == null) return;"""
if after not in source:
    if source.count(before) != 1:
        raise SystemExit("The Qt bootstrap changed. Check its onActivityResult forwarding.")
    activity.write_text(source.replace(before, after, 1))
