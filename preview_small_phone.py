"""Shows the app at the size of a small 3.5-inch phone (about 320 x 403 dp)."""
import os
import runpy

os.environ["PREVIEW_SIZE"] = "320x403"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"), run_name="__main__")
