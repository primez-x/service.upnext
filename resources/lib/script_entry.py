# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)
"""This is the Up Next script entry point"""

from __future__ import absolute_import, division, unicode_literals
from sys import argv

if len(argv) == 3 and argv[1] == 'test_window':
    from script import run
    run(argv)
else:
    from xbmcaddon import Addon
    Addon().openSettings()
