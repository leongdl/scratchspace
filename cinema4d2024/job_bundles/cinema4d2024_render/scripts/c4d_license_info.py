"""Prints what Cinema 4D's licensing answered, from c4dpy:

    c4dpy c4d_license_info.py

The version, the product the session runs as, and c4d.ExportLicenses()
(the licenses this session holds, as JSON). Lines go to file descriptor 1,
since c4dpy does not show print() output.
"""
import json
import os

import c4d


def say(text):
    os.write(1, (text + "\n").encode("utf-8"))


say("[license] version {0}".format(c4d.GetC4DVersion()))
try:
    say("[license] version type {0}".format(c4d.GeGetVersionType()))
except Exception as e:  # noqa: BLE001 - diagnostic only
    say("[license] version type unavailable: {0}".format(e))
try:
    raw = c4d.ExportLicenses()
    try:
        say("[license] ExportLicenses: " + json.dumps(json.loads(raw), sort_keys=True)[:4000])
    except ValueError:
        say("[license] ExportLicenses: " + str(raw)[:4000])
except Exception as e:  # noqa: BLE001 - diagnostic only
    say("[license] ExportLicenses unavailable: {0}".format(e))
