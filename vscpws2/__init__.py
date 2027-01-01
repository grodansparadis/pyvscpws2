# -*- coding: utf-8 -*-
# FILE: __init__.py
#
# This file is part of the VSCP (https://www.vscp.org)
#
# The MIT License (MIT)
#
# Copyright (c) 2000-2027 Ake Hedman, Grodans Paradis AB <info@grodansparadis.com>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""VSCP websocket ws2 client for Python.

Connect to a VSCP websocket server (vscpl2drv-websocksrv or a device that
exports the interface) with the ws2 JSON protocol: authenticate, send events and
receive events, with the event format of the current VSCP library
(nanosecond Unix timestamps).
"""

from ._common import format_guid, make_filter, new_event, parse_guid, event_timestamp_ns
from ._wsbase import WsError, encrypt_credentials
from .ws2 import Ws2Client
from . import ws2

__all__ = ["Ws2Client", "WsError", "ws2", "new_event", "make_filter", "parse_guid",
           "format_guid", "event_timestamp_ns", "encrypt_credentials"]

__author__ = 'Ake Hedman'
__email__ = 'akhe@grodansparadis.com'
__version__ = '1.0.0'
