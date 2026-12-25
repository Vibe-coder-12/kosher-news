# Settings for Buildozer, which makes the APK. All the possible settings are explained in
# https://github.com/kivy/buildozer/blob/master/buildozer/default.spec

[app]
# (str) Title of your application
title = Kosher Jewish News

# (str) Package name
package.name = koshernews

# (str) Package domain (needed for android/ios packaging)
package.domain = org.koshernews

# (str) Source code where the main.py live
source.dir = .

# (list) Source files to include (let empty to include all the files)
source.include_exts = py,png,ttf,txt

# (list) List of directory to exclude (let empty to not exclude anything)
source.exclude_dirs = tests, bin, java, .buildozer, .github, __pycache__

# (list) List of exclusions using pattern matching
# Do not prefix with './'
source.exclude_patterns = preview_*.py, icon_world.png

# (str) Application versioning (method 1)
version = 1.0

# (list) Application requirements
# comma separated e.g. requirements = sqlite3,kivy
requirements = python3,kivy==2.3.1,pyjnius,requests==2.32.3,urllib3==2.2.3,certifi,idna,charset_normalizer==3.4.9

# (str) Presplash of the application
presplash.filename = %(source.dir)s/icon.png

# (str) Icon of the application
icon.filename = %(source.dir)s/icon.png

# (list) Supported orientations
# Valid options are: landscape, portrait, portrait-reverse or landscape-reverse
orientation = portrait

# (bool) Indicate if the application should be fullscreen or not
fullscreen = 0

# (string) Presplash background color (for android toolchain)
# Supported formats are: #RRGGBB #AARRGGBB or one of the following names:
# red, blue, green, black, white, gray, cyan, magenta, yellow, lightgray,
# darkgray, grey, lightgrey, darkgrey, aqua, fuchsia, lime, maroon, navy,
# olive, purple, silver, teal.
android.presplash_color = #121A26

# (list) Permissions
# (See https://python-for-android.readthedocs.io/en/latest/buildoptions/#build-options-1 for all the supported syntaxes and properties)
android.permissions = android.permission.INTERNET, android.permission.ACCESS_NETWORK_STATE

# (int) Target Android API, should be as high as possible.
android.api = 34

# (int) Minimum API your APK / AAB will support.
android.minapi = 24

# (bool) If True, then automatically accept SDK license
# agreements. This is intended for automation only. If set to False,
# the default, you will be shown the license when first running
# buildozer.
android.accept_sdk_license = True

# (str) Android entry point, default is ok for Kivy-based app
android.entrypoint = org.koshernews.NewsActivity

# (str) Full name including package path of the Java class that implements Android Activity
# use that parameter together with android.entrypoint to set custom Java class instead of PythonActivity
# Kivy's screen, with the phone's keys passed to the app (java/org/koshernews/NewsActivity.java)
android.activity_class_name = org.koshernews.NewsActivity

# (list) List of Java files to add to the android project (can be java or a
# directory containing the files)
android.add_src = java

# (list) The processors the APK works on: 64-bit phones, and older or simpler 32-bit ones (such as
# flip phones), which refuse a 64-bit-only APK with INSTALL_FAILED_NO_MATCHING_ABIS
android.archs = arm64-v8a, armeabi-v7a

# (bool) enables Android auto backup feature (Android API >=23)
android.allow_backup = True

# (str) The format used to package the app for release mode (aab or apk or aar).
android.release_artifact = apk

[buildozer]
# (int) Log level (0 = error only, 1 = info, 2 = debug (with command output))
log_level = 2

# (int) Display warning if buildozer is run as root (0 = False, 1 = True)
warn_on_root = 1
