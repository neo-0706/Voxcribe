import os

# Qt tests run without a display and never need a real window.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
